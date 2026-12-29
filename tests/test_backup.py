"""Backups and restores. The copying tests run the real rsync on small temporary folders."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import ROOT_MOUNT, FakeHost, mount_table
from orangenas import backup
from orangenas.backup import BackupError, run_backup, run_restore, verify_copy
from orangenas.cli import main
from orangenas.config import BackupJob, BackupSettings, Config, StorageSettings
from orangenas.host import CommandResult, Host

needs_rsync = pytest.mark.skipif(
    os.name != "posix" or Host().which("rsync") is None, reason="needs Linux and rsync"
)


class Drives:
    """A source folder and a backup folder that look like two separate drives."""

    def __init__(self, host: FakeHost, base: Path) -> None:
        self.host = host
        self.source = base / "data" / "photos"
        self.backup = base / "backup"
        self.source.mkdir(parents=True)
        self.backup.mkdir()
        self.settings = BackupSettings(
            destination=str(self.backup),
            allow_same_filesystem=True,  # both folders are really on one drive in the tests
            jobs={"photos": BackupJob(str(self.source))},
        )
        self.mount()

    def mount(self, *, source=True, kind="ext4", device="8:17", options="rw", backup=True) -> None:
        table = [ROOT_MOUNT]
        if source:
            table.append((str(self.source.parent), "ext4", "8:1", "rw"))
        if backup:
            table.append((str(self.backup), kind, device, options))
        self.host.write("/proc/self/mountinfo", mount_table(*table))

    def config(self, **changes) -> Config:
        return Config(backup=BackupSettings(**{**vars(self.settings), **changes}))

    def run(self, **changes) -> backup.Result:
        self.host.time += 60
        return run_backup(self.host, self.config(**changes), "photos")

    def copies(self) -> list[backup.Copy]:
        return backup.list_copies(self.backup, "photos")

    def restore(self, **options) -> backup.Result:
        return run_restore(self.host, self.config(), "photos", **options)


@pytest.fixture
def drives(nas, tmp_path) -> Drives:
    return Drives(nas, tmp_path.resolve())


@pytest.fixture
def real(drives) -> Drives:
    """The same drives, with rsync really running."""
    drives.host.commands["rsync"] = lambda args: Host().run(args, timeout=60)
    (drives.source / "2024").mkdir()
    (drives.source / "a.txt").write_text("first")
    (drives.source / "2024" / "b.txt").write_text("second")
    # rsync compares whole seconds, so a folder made in this very second would look unchanged.
    for path in [*drives.source.rglob("*"), drives.source]:
        os.utime(path, (1_700_000_000, 1_700_000_000))
    return drives


def tree(folder: Path) -> dict[str, tuple]:
    """Names, content and times of everything in a folder."""
    found = {}
    for path in sorted(folder.rglob("*")):
        info = path.lstat()
        content = path.read_bytes() if path.is_file() and not path.is_symlink() else None
        found[str(path.relative_to(folder))] = (info.st_mode, info.st_mtime_ns, content)
    return found


def check_with_sha256sum(copy: backup.Copy) -> int:
    """Check a copy with the standard tool, and return how many files are intact."""
    # Ubuntu 26.04 replaced sha256sum with a version that cannot read the lines it writes for
    # names with a backslash or a line break. The original is still there under another name.
    tool = shutil.which("gnusha256sum") or "sha256sum"
    checked = subprocess.run(
        [tool, "--check", "--strict", "checksums.sha256"],
        cwd=copy.path,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "LC_ALL": "C"},
    )
    assert checked.returncode == 0, checked.stderr
    return checked.stdout.count(": OK")


def refusal(action, *args, **kwargs) -> str:
    with pytest.raises(BackupError) as caught:
        action(*args, **kwargs)
    return caught.value.message


# --- Refusals. None of these may start a copy. ------------------------------------------------


@pytest.mark.parametrize(
    ("mount", "message"),
    [
        ({"backup": False}, "on the system card"),
        ({"device": "179:1"}, "on the system card"),
        ({"kind": "exfat"}, "cannot keep Linux owners"),
        ({"kind": "tmpfs"}, "cannot keep Linux owners"),
        ({"options": "ro"}, "read-only"),
    ],
)
def test_unsuitable_destinations_are_refused(drives, mount, message):
    (drives.source / "a.txt").write_text("x")
    drives.mount(**mount)
    assert message in refusal(drives.run)
    assert list(drives.backup.iterdir()) == []
    assert not any(call[0] == "rsync" for call in drives.host.calls)


def test_missing_destination_is_never_created(drives):
    drives.backup.rmdir()
    assert "does not exist" in refusal(drives.run)
    assert not drives.backup.exists()


def test_empty_source_is_refused(drives):
    assert "is empty" in refusal(drives.run)


def test_missing_source_is_refused(drives):
    drives.source.rmdir()
    assert "does not exist" in refusal(drives.run)


def test_unmounted_expected_drive_is_refused(drives):
    (drives.source / "written-to-the-card.txt").write_text("x")
    drives.mount(source=False)
    config = Config(
        storage=StorageSettings(expected_mounts=[str(drives.source.parent)]),
        backup=drives.settings,
    )
    assert "is not mounted" in refusal(run_backup, drives.host, config, "photos")


def test_nested_folders_are_refused(drives):
    (drives.source / "a.txt").write_text("x")
    inside = drives.source / "backup"
    inside.mkdir()
    drives.host.write(
        "/proc/self/mountinfo", mount_table(ROOT_MOUNT, (str(inside), "ext4", "8:17", "rw"))
    )
    assert "inside each other" in refusal(drives.run, destination=str(inside))
    jobs = {"photos": BackupJob(str(drives.backup))}
    drives.mount()
    assert "inside each other" in refusal(drives.run, jobs=jobs)


def test_same_drive_needs_permission(drives):
    (drives.source / "a.txt").write_text("x")
    assert "same drive" in refusal(drives.run, allow_same_filesystem=False)


def test_unknown_job(drives):
    assert "no backup job called" in refusal(run_backup, drives.host, drives.config(), "music")


def test_missing_rsync_is_explained(drives):
    (drives.source / "a.txt").write_text("x")
    del drives.host.commands["rsync"]
    with pytest.raises(BackupError) as caught:
        drives.run()
    assert "apt install rsync" in caught.value.advice


def test_full_drive_is_refused_before_copying(drives):
    (drives.source / "a.txt").write_text("x")
    plan = f"\nNumber of files: 2 (reg: 1, dir: 1)\nTotal transferred file size: {10**18} bytes\n"
    drives.host.commands["rsync"] = CommandResult(0, plan)
    assert "not enough space" in refusal(drives.run)
    assert list(drives.backup.iterdir()) == []


# --- Real copies ------------------------------------------------------------------------------


@needs_rsync
def test_first_copy_is_complete_and_can_be_checked_without_this_tool(real):
    before = tree(real.source)
    result = real.run()
    assert (result.files, result.copied_files, result.copied_bytes) == (2, 2, 11)
    (copy,) = real.copies()
    assert tree(copy.data) == before == tree(real.source)
    assert copy.source_mount == str(real.source.parent)

    assert check_with_sha256sum(copy) == 2


@needs_rsync
def test_later_copies_share_unchanged_files_and_keep_history(real):
    real.run()
    (real.source / "a.txt").write_text("changed")
    (real.source / "2024" / "new.txt").write_text("new")
    result = real.run()
    assert result.copied_files == 2
    first, second = real.copies()
    unchanged = Path("2024") / "b.txt"
    assert (first.data / unchanged).stat().st_ino == (second.data / unchanged).stat().st_ino
    assert (first.data / "a.txt").read_text() == "first"
    assert (second.data / "a.txt").read_text() == "changed"
    assert verify_copy(first).ok
    assert verify_copy(second).ok

    (real.source / "a.txt").unlink()
    real.run()
    assert not (real.copies()[-1].data / "a.txt").exists()
    assert (second.data / "a.txt").read_text() == "changed"


@needs_rsync
def test_dry_run_writes_nothing(real):
    result = run_backup(real.host, real.config(), "photos", dry_run=True)
    assert sorted(result.preview) == ["2024/b.txt", "a.txt"]
    assert result.copied_bytes == 11
    assert list(real.backup.iterdir()) == []


@needs_rsync
def test_every_copy_is_kept_unless_a_limit_is_set(real):
    for _ in range(3):
        real.run()
    assert len(real.copies()) == 3

    other = real.backup / "orangenas" / "photos" / "2020-01-01T000000Z"
    other.mkdir()
    (other / "mine.txt").write_text("not made by this tool")
    manifest = json.loads((real.copies()[0].path / "manifest.json").read_text())
    (other / "manifest.json").write_text(json.dumps({**manifest, "tool": "another"}))
    names = [copy.name for copy in real.copies()]
    result = real.run(keep=2)
    assert result.removed_copies == names[:2]
    assert real.copies()[0].name == names[2]
    assert (other / "mine.txt").exists()
    assert all(verify_copy(copy).ok for copy in real.copies())


@needs_rsync
def test_wrong_clock_cannot_push_out_a_good_copy(real):
    real.run(keep=1)
    before = tree(real.copies()[0].path)
    real.host.time -= 5 * 365 * 86400
    assert "the clock says" in refusal(real.run, keep=1)
    (copy,) = real.copies()
    assert tree(copy.path) == before


def test_unreadable_copies_are_not_called_missing(drives, monkeypatch):
    def refuse(self):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("pathlib.Path.iterdir", refuse)
    assert "cannot be read" in refusal(backup.list_copies, drives.backup, "photos")


@needs_rsync
def test_interrupted_copy_is_finished_by_the_next_run(real):
    partial = real.backup / "orangenas" / "photos" / ".partial" / "data"
    partial.mkdir(parents=True)
    (partial / "deleted-since.txt").write_text("old")
    assert real.copies() == []
    real.run()
    (copy,) = real.copies()
    assert tree(copy.data) == tree(real.source)
    assert not partial.exists()


@needs_rsync
def test_failed_copy_leaves_the_good_one_alone(real):
    real.run()
    before = tree(real.copies()[0].path)
    working = real.host.commands["rsync"]

    def fails(args):
        return working(args) if "--dry-run" in args else CommandResult(23, "", "a.txt: I/O error")

    real.host.commands["rsync"] = fails
    with pytest.raises(BackupError) as caught:
        real.run(keep=1)
    assert caught.value.message == "some files could not be read"
    assert caught.value.details == ["a.txt: I/O error"]
    (copy,) = real.copies()
    assert tree(copy.path) == before


@needs_rsync
def test_excluded_files_are_left_out(real):
    (real.source / "x.tmp").write_text("junk")
    jobs = {"photos": BackupJob(str(real.source), ["*.tmp", "/2024/"])}
    real.run(jobs=jobs)
    assert sorted(tree(real.copies()[0].data)) == ["a.txt"]


@needs_rsync
def test_unusual_names_and_links_survive(real):
    on_linux = sys.platform.startswith("linux")
    names = ["-rf", " space ", "ছবি.jpg", "a\nb", "star*", "#x", "'quote\""]
    if on_linux:
        names.append("back\\slash")
    for name in names:
        (real.source / name).write_text(name)
    if on_linux:
        (real.source / "link").symlink_to("/etc/hostname")
        os.utime(real.source / "link", (1_700_000_000, 1_700_000_000), follow_symlinks=False)
    os.utime(real.source, (1_700_000_000, 1_700_000_000))
    real.run()
    (copy,) = real.copies()
    assert tree(copy.data) == tree(real.source)
    if on_linux:
        assert (copy.data / "link").readlink() == Path("/etc/hostname")
    checked = verify_copy(copy)
    assert checked.ok
    assert checked.checked == len(names) + 2  # the link itself has no content to check
    assert check_with_sha256sum(copy) == checked.checked


@needs_rsync
def test_damage_is_found(real):
    real.run()
    (copy,) = real.copies()
    (copy.data / "a.txt").chmod(0o600)
    (copy.data / "a.txt").write_text("fjrst")
    (copy.data / "2024" / "b.txt").unlink()
    checked = verify_copy(copy)
    assert (checked.damaged, checked.missing) == (["data/a.txt"], ["data/2024/b.txt"])


@needs_rsync
def test_copy_without_checksums_cannot_be_verified(real):
    real.run(checksums=False)
    assert "has no checksums" in refusal(verify_copy, real.copies()[0])
    real.run()
    assert verify_copy(real.copies()[1]).ok


@needs_rsync
def test_source_on_another_drive_than_last_time_is_refused(real):
    real.run()
    real.mount(source=False)
    assert "no longer on the drive" in refusal(real.run)
    assert len(real.copies()) == 1


@needs_rsync
def test_other_users_cannot_open_the_copies(real, tmp_path):
    probe = tmp_path / "probe"
    probe.mkdir(mode=0o700)
    if probe.stat().st_mode & 0o077:
        pytest.skip("this filesystem does not keep permissions")
    real.run()
    assert (real.backup / "orangenas").stat().st_mode & 0o077 == 0


@needs_rsync
def test_settings_backup(real, monkeypatch):
    saved = real.source / "a.txt"
    monkeypatch.setattr(backup, "SETTINGS_PATHS", (str(saved), "/does/not/exist"))
    config = real.config(save_settings=True, jobs={})
    run_backup(real.host, config, "settings")
    (copy,) = backup.list_copies(real.backup, "settings")
    assert (copy.data / str(saved).lstrip("/")).read_text() == "first"


# --- Restoring --------------------------------------------------------------------------------


@needs_rsync
def test_restore_goes_into_a_new_folder_next_to_the_original(real):
    real.run()
    before = tree(real.source)
    result = real.restore()
    target = Path(result.target)
    assert target.parent == real.source.parent
    assert target.name.startswith("photos-restored-")
    assert tree(target) == before == tree(real.source)


@needs_rsync
def test_restore_never_touches_an_existing_folder(real, tmp_path):
    real.run()
    before = tree(real.source)
    assert "already exists" in refusal(real.restore, to=str(real.source))
    empty = tmp_path / "empty"
    empty.mkdir()
    assert "already exists" in refusal(real.restore, to=str(empty))
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "nowhere")
    assert "already exists" in refusal(real.restore, to=str(link))
    assert tree(real.source) == before


@needs_rsync
def test_restore_one_file_from_an_older_copy(real, tmp_path):
    real.run()
    (real.source / "2024" / "b.txt").write_text("overwritten by mistake")
    real.run()
    target = tmp_path / "old"
    real.restore(copy_name=real.copies()[0].name, path="2024/b.txt", to=str(target))
    assert [path for path in tree(target) if (target / path).is_file()] == [str(Path("2024/b.txt"))]
    assert (target / "2024" / "b.txt").read_text() == "second"


@needs_rsync
def test_restore_dry_run_changes_nothing(real, tmp_path):
    real.run()
    result = real.restore(to=str(tmp_path / "new"), dry_run=True)
    assert result.copied_files == 2
    assert not (tmp_path / "new").exists()


@needs_rsync
def test_restore_refusals(real, tmp_path):
    assert "no finished copies" in refusal(real.restore)
    real.run()
    assert "no copy called" in refusal(real.restore, copy_name="2020-01-01T000000Z")
    assert "is not in the copy" in refusal(real.restore, path="nothing.txt")
    assert "may not contain" in refusal(real.restore, path="../../../etc")
    assert "full path" in refusal(real.restore, to="relative")
    assert "does not exist" in refusal(real.restore, to=str(tmp_path / "no" / "folder"))
    assert "backup folder itself" in refusal(real.restore, to=str(real.backup / "x"))
    real.mount(source=False)
    assert "original drive" in refusal(real.restore)


# --- The commands -----------------------------------------------------------------------------


@pytest.fixture
def configured(real, isolated_config) -> Drives:
    isolated_config.write_text(
        f"[backup]\ndestination = {json.dumps(str(real.backup))}\nallow_same_filesystem = true\n"
        f"[backup.jobs.photos]\nsource = {json.dumps(str(real.source))}\n"
    )
    return real


@needs_rsync
def test_backup_command_from_start_to_finish(configured, capsys, saved, tmp_path):
    host = configured.host
    assert main(["backup", "--dry-run"], host) == 0
    assert "nothing was changed" in capsys.readouterr().out
    assert not saved.directory.exists()

    assert main(["backup"], host) == 0
    assert "photos: copied 2 of 2 files" in capsys.readouterr().out
    assert main(["backup", "--list"], host) == 0
    assert configured.copies()[0].name in capsys.readouterr().out
    assert main(["backup", "--verify"], host) == 0
    assert "2 files checked" in capsys.readouterr().out
    assert main(["status"], host) == 0
    assert "last today" in capsys.readouterr().out

    target = tmp_path / "back"
    assert main(["restore", "photos", "--to", str(target), "--yes"], host) == 0
    assert (target / "a.txt").read_text() == "first"
    capsys.readouterr()
    assert main(["logs"], host) == 0
    log = capsys.readouterr().out
    assert "Backup of photos finished" in log
    assert "Restored photos" in log


@needs_rsync
def test_verify_command_reports_damage(configured, capsys):
    main(["backup"], configured.host)
    (configured.copies()[0].data / "a.txt").write_text("fjrst")
    assert main(["backup", "--verify"], configured.host) == 2
    assert "Damaged: data/a.txt" in capsys.readouterr().out


@needs_rsync
def test_failed_backup_is_remembered(configured, capsys):
    shutil.rmtree(configured.source)
    assert main(["backup"], configured.host) == 2
    assert "does not exist" in capsys.readouterr().err
    assert main(["health"], configured.host) == 2
    assert "The last backup of photos failed" in capsys.readouterr().out


@needs_rsync
def test_restore_asks_first(configured, capsys, monkeypatch, tmp_path):
    main(["backup"], configured.host)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    target = tmp_path / "back"
    monkeypatch.setattr("builtins.input", lambda question: "n")
    assert main(["restore", "photos", "--to", str(target)], configured.host) == 0
    assert "Nothing was changed" in capsys.readouterr().out
    assert not target.exists()
    monkeypatch.setattr("builtins.input", lambda question: "y")
    assert main(["restore", "photos", "--to", str(target)], configured.host) == 0
    assert target.is_dir()


@pytest.mark.skipif(os.name != "posix", reason="file locks need Linux")
def test_two_backups_never_run_at_once(configured, capsys, saved):
    with saved.lock():
        assert main(["backup"], configured.host) == 2
    assert "already running" in capsys.readouterr().err

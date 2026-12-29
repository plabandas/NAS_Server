"""Backups made with rsync, and restores that never overwrite anything.

On the backup drive:

    <destination>/orangenas/<job>/<date>/data/              the files
    <destination>/orangenas/<job>/<date>/checksums.sha256   check with: sha256sum -c
    <destination>/orangenas/<job>/<date>/manifest.json      written last, marks a finished copy

Every copy looks like a full copy. Files that did not change are hard links to the previous
copy, so they take no extra space. Source files are only ever read.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from orangenas import __version__
from orangenas.config import SETTINGS_JOB, BackupJob, Config
from orangenas.host import CommandResult, Host
from orangenas.state import BACKUPS, State
from orangenas.storage import Mount, read_mounts

FOLDER = "orangenas"
PARTIAL = ".partial"
MANIFEST = "manifest.json"
CHECKSUMS = "checksums.sha256"
SPACE_RESERVE_BYTES = 64 * 1024 * 1024
PREVIEW_LIMIT = 40

# These keep owners, permissions and hard links, which backups depend on.
LINUX_FILESYSTEMS = {"ext2", "ext3", "ext4", "xfs", "btrfs", "f2fs", "zfs", "nfs", "nfs4"}

SETTINGS_PATHS = (
    "/etc/openmediavault/config.xml",
    "/etc/orangenas",
    "/etc/fstab",
    "/etc/hostname",
    "/etc/hosts",
    "/etc/samba/smb.conf",
)
_COPY_NAME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{6}Z")
_RSYNC_ERRORS = {
    11: "the drive could not be read or written, or it is full",
    12: "the drive could not be read or written, or it is full",
    20: "it was interrupted",
    23: "some files could not be read",
}


class BackupError(Exception):
    """A backup or restore was refused or failed. Nothing existing was changed."""

    def __init__(self, message: str, advice: str = "", details: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.message = message
        self.advice = advice
        self.details = list(details)


@dataclass(frozen=True)
class Copy:
    """One finished copy on the backup drive."""

    job: str
    name: str
    path: Path
    source: str
    source_mount: str
    created: int
    files: int
    has_checksums: bool

    @property
    def data(self) -> Path:
        return self.path / "data"


@dataclass(frozen=True)
class Result:
    """What a backup or restore did or, for a dry run, would do."""

    job: str
    dry_run: bool
    source: str
    target: str
    files: int
    copied_files: int
    copied_bytes: int
    preview: list[str] = field(default_factory=list)
    removed_copies: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Verification:
    job: str
    copy: str
    checked: int
    damaged: list[str]
    missing: list[str]

    @property
    def ok(self) -> bool:
        return not self.damaged and not self.missing


# --- Checks before anything is written ------------------------------------------------------


def mount_for(path: Path, mounts: dict[str, Mount]) -> Mount | None:
    """The filesystem a path really lives on, found from the kernel's mount table."""
    for candidate in (path, *path.parents):
        if mount := mounts.get(str(candidate)):
            return mount
    return None


def _inside(inner: Path, outer: Path) -> bool:
    return inner == outer or outer in inner.parents


def _same_filesystem(first: Path, second: Path) -> bool:
    return first.stat().st_dev == second.stat().st_dev


def check_destination(host: Host, config: Config) -> Path:
    """Return the real path of the backup folder, or explain why it must not be used."""
    configured = config.backup.destination
    if not configured:
        raise BackupError(
            "no backup destination is set",
            "Set destination in the [backup] section of the configuration.",
        )
    folder = Path(configured)
    if not folder.is_dir():
        raise BackupError(
            f"the backup folder {configured} does not exist",
            "Check that the backup drive is connected and mounted. If it is new, create the "
            "folder on it yourself; it is never created for you, because it could end up on the "
            "system card.",
        )
    folder = folder.resolve()
    mounts = read_mounts(host)
    mount, root = mount_for(folder, mounts), mounts.get("/")
    if mount is None or mount.mountpoint == "/" or (root and mount.device == root.device):
        raise BackupError(
            f"{configured} is on the system card, not on a separate drive",
            "The backup drive is probably not mounted. Mount it and try again.",
        )
    if mount.type not in LINUX_FILESYSTEMS:
        raise BackupError(
            f"the backup drive uses {mount.type}, which cannot keep Linux owners and permissions",
            "Use a drive with a Linux filesystem such as EXT4. Formatting erases a drive, so "
            "move any files off it first.",
        )
    if mount.read_only:
        raise BackupError(
            "the backup drive is mounted read-only",
            "This can mean the drive has errors. Check it with: sudo orangenas storage",
        )
    if not os.access(folder, os.W_OK | os.X_OK):
        raise BackupError(f"you may not write to {configured}", "Run the command with sudo.")
    return folder


def _check_source(host: Host, config: Config, name: str, job: BackupJob, folder: Path) -> Path:
    source = Path(job.source)
    if not source.is_dir():
        raise BackupError(
            f"the folder {job.source} does not exist", "Check that its drive is mounted."
        )
    source = source.resolve()
    mounts = read_mounts(host)
    for expected in config.storage.expected_mounts:
        path = expected.rstrip("/") or "/"
        if path not in mounts and _inside(source, Path(path)):
            raise BackupError(
                f"the drive for {job.source} is not mounted", "Check its cable and power."
            )
    if _inside(folder, source) or _inside(source, folder):
        raise BackupError(
            f"the backup folder and {job.source} are inside each other",
            "Choose a destination outside the folder you are backing up.",
        )
    try:
        empty = next(os.scandir(source), None) is None
    except OSError as error:
        raise BackupError(
            f"{job.source} cannot be read: {error.strerror}", "Run the command with sudo."
        ) from error
    if empty:
        raise BackupError(
            f"{job.source} is empty",
            "Check that its drive is mounted. An empty folder is never backed up, so that it "
            "cannot push out a good copy.",
        )
    if _same_filesystem(source, folder) and not config.backup.allow_same_filesystem:
        raise BackupError(
            f"{name} would be copied onto the same drive it is on",
            "That does not protect you if the drive fails. Use another drive. If you only want "
            "protection against deleting files by mistake, set allow_same_filesystem = true.",
        )
    return source


# --- Copies on the backup drive ---------------------------------------------------------------


def _stamp(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H%M%SZ")


def read_copy(path: Path) -> Copy | None:
    """Read one copy. Anything without our own finished manifest is ignored."""
    if not _COPY_NAME.fullmatch(path.name) or path.is_symlink():
        return None
    try:
        data = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
        if data["tool"] != "orangenas" or data["job"] != path.parent.name:
            return None
        return Copy(
            job=data["job"],
            name=path.name,
            path=path,
            source=str(data["source"]),
            source_mount=str(data["source_mount"]),
            created=int(data["created"]),
            files=int(data["files"]),
            has_checksums=(path / CHECKSUMS).is_file(),
        )
    except (OSError, KeyError, TypeError, ValueError):
        return None


def list_copies(folder: Path, job: str) -> list[Copy]:
    """Finished copies, oldest first."""
    try:
        entries = sorted((folder / FOLDER / job).iterdir())
    except FileNotFoundError:
        return []
    except OSError as error:
        # Never call this "no copies": the drive may be failing, or the user may lack rights.
        raise BackupError(
            f"the copies of {job} cannot be read: {error.strerror}", "Run the command with sudo."
        ) from error
    return [copy for entry in entries if (copy := read_copy(entry))]


def find_copy(folder: Path, job: str, name: str | None) -> Copy:
    copies = list_copies(folder, job)
    if not copies:
        raise BackupError(f"there are no finished copies of {job}", "Run: orangenas backup")
    if name is None:
        return copies[-1]
    for copy in copies:
        if copy.name == name:
            return copy
    raise BackupError(
        f"{job} has no copy called {name}", "List the copies with: orangenas backup --list"
    )


def _remove_old_copies(folder: Path, job: str, keep: int) -> tuple[list[str], list[str]]:
    """Delete the oldest copies beyond ``keep``. Zero keeps everything."""
    removed: list[str] = []
    notes: list[str] = []
    if keep < 1:
        return removed, notes
    try:
        copies = list_copies(folder, job)
    except BackupError as error:
        return removed, [f"No old copies were removed: {error.message}"]
    for copy in copies[:-keep]:
        try:
            # Without its manifest, a half-deleted copy can never be mistaken for a good one.
            (copy.path / MANIFEST).unlink()
            shutil.rmtree(copy.path)
            removed.append(copy.name)
        except OSError as error:
            notes.append(f"The old copy {copy.name} could not be removed: {error.strerror}")
    return removed, notes


# --- Running rsync ----------------------------------------------------------------------------


def _statistic(output: str, label: str) -> int:
    match = re.search(rf"^{re.escape(label)}: (\d+)", output, flags=re.MULTILINE)
    return int(match[1]) if match else 0


def _regular_files(output: str) -> int:
    match = re.search(r"^Number of files: \d+ \(reg: (\d+)", output, flags=re.MULTILINE)
    return int(match[1]) if match else 0


def _run_rsync(host: Host, options: Sequence[str], sources: Sequence[str], target: Path) -> str:
    result: CommandResult = host.run(
        [
            "rsync",
            "--archive",
            "--numeric-ids",
            "--one-file-system",
            "--stats",
            "--no-human-readable",
            *options,
            "--",
            *sources,
            f"{target}/",
        ],
        timeout=None,
    )
    if result.failure:
        advice = "Install it with: sudo apt install rsync" if not host.which("rsync") else ""
        raise BackupError(result.failure, advice)
    # 24 means that files disappeared while copying, which is normal on a system in use.
    if result.returncode not in (0, 24):
        reason = _RSYNC_ERRORS.get(result.returncode or 0, f"rsync ended with {result.returncode}")
        advice = "Run the command with sudo." if result.returncode == 23 else ""
        raise BackupError(reason, advice, result.stderr.strip().splitlines())
    return result.stdout


def _preview(output: str) -> list[str]:
    listing = output.split("\nNumber of files:", 1)[0]
    names = [line for line in listing.splitlines() if line and not line.endswith("/")]
    if len(names) > PREVIEW_LIMIT:
        return [*names[:PREVIEW_LIMIT], f"... and {len(names) - PREVIEW_LIMIT} more"]
    return names


def _check_space(needed: int, folder: Path) -> None:
    free = shutil.disk_usage(folder).free
    if needed + SPACE_RESERVE_BYTES > free:
        raise BackupError(
            f"there is not enough space: {needed // 2**20} MiB is needed and "
            f"{free // 2**20} MiB is free",
            "Free some space, use a larger drive, or keep fewer copies.",
        )


# --- Checksums --------------------------------------------------------------------------------


def _files(data: Path) -> Iterator[tuple[str, os.stat_result]]:
    """Every regular file below ``data``, as a path relative to the copy's own folder."""
    for directory, folders, names in os.walk(data):
        folders.sort()
        for name in sorted(names):
            path = os.path.join(directory, name)  # noqa: PTH118 - much faster than Path here
            info = os.lstat(path)
            if stat.S_ISREG(info.st_mode):
                yield os.path.relpath(path, data.parent), info


def _hash(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _checksum_line(digest: str, name: str) -> bytes:
    """Format a line the way sha256sum does, including its escaping of unusual names."""
    escaped = name.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")
    prefix = "\\" if escaped != name else ""
    return os.fsencode(f"{prefix}{digest}  {escaped}\n")


def _read_checksums(copy: Copy) -> dict[str, str]:
    replacements = {"\\\\": "\\", "\\n": "\n", "\\r": "\r"}
    found = {}
    for raw in (copy.path / CHECKSUMS).read_bytes().split(b"\n"):
        line = os.fsdecode(raw)
        escaped = line.startswith("\\")
        digest, separator, name = line.removeprefix("\\").partition("  ")
        if separator:
            if escaped:
                name = re.sub(r"\\[\\nr]", lambda match: replacements[match[0]], name)
            found[name] = digest
    return found


def _write_checksums(partial: Path, previous: Copy | None) -> None:
    """Hash new files. Unchanged ones are the same file on disk, so their value is reused."""
    known = _read_checksums(previous) if previous and previous.has_checksums else {}
    with open(partial / CHECKSUMS, "wb") as handle:
        for name, info in _files(partial / "data"):
            digest = known.get(name)
            if digest and previous:
                try:
                    old = os.lstat(previous.path / name)
                except OSError:
                    digest = None
                else:
                    if (old.st_dev, old.st_ino) != (info.st_dev, info.st_ino):
                        digest = None
            handle.write(_checksum_line(digest or _hash(partial / name), name))


def verify_copy(copy: Copy) -> Verification:
    """Read every file in a copy again and compare it with its recorded checksum."""
    if not copy.has_checksums:
        raise BackupError(
            f"the copy {copy.name} of {copy.job} has no checksums",
            "Set checksums = true in the [backup] section to record them from now on.",
        )
    damaged, missing = [], []
    expected = _read_checksums(copy)
    for name, digest in expected.items():
        try:
            if _hash(copy.path / name) != digest:
                damaged.append(name)
        except FileNotFoundError:
            missing.append(name)
        except OSError:
            damaged.append(name)
    return Verification(copy.job, copy.name, len(expected), damaged, missing)


# --- Backup -----------------------------------------------------------------------------------


def job_names(config: Config) -> list[str]:
    return [*config.backup.jobs, *([SETTINGS_JOB] if config.backup.save_settings else [])]


def _write_manifest(partial: Path, manifest: dict[str, Any]) -> None:
    with open(partial / MANIFEST, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())


def _sources(host: Host, config: Config, name: str, folder: Path) -> tuple[list[str], list[str]]:
    """Return rsync's sources and extra options for one job."""
    if name == SETTINGS_JOB:
        found = [path for path in SETTINGS_PATHS if Path(path).exists()]
        if not found:
            raise BackupError("no settings files were found", "Run this on the NAS itself.")
        return found, ["--relative"]
    job = config.backup.jobs[name]
    source = _check_source(host, config, name, job, folder)
    return [f"{source}/"], [f"--exclude={pattern}" for pattern in job.exclude]


def run_backup(host: Host, config: Config, name: str, *, dry_run: bool = False) -> Result:
    if name not in job_names(config):
        known = ", ".join(job_names(config)) or "none"
        raise BackupError(f"there is no backup job called {name}", f"Configured jobs: {known}.")
    folder = check_destination(host, config)
    sources, options = _sources(host, config, name, folder)
    mounts = read_mounts(host)
    mount = mount_for(Path(sources[0]).resolve(), mounts)
    source_mount = mount.mountpoint if mount else ""

    copies = list_copies(folder, name)
    previous = copies[-1] if copies else None
    if previous and name != SETTINGS_JOB and previous.source_mount not in ("", source_mount):
        raise BackupError(
            f"{sources[0]} is no longer on the drive it was on for the last backup",
            f"It was on {previous.source_mount} and is now on {source_mount or 'an unknown drive'}."
            " If you moved it on purpose, use a new job name.",
        )
    created = int(host.now())
    if previous and created <= previous.created:
        # Small boards have no battery for their clock. A copy with a wrong date would be sorted
        # as the oldest one, and could then be deleted first.
        raise BackupError(
            f"the clock says {_stamp(created)}, but the newest copy of {name} is from "
            f"{_stamp(previous.created)}",
            "Check the date with: timedatectl. If the copy has the wrong date, use a new job name.",
        )
    if previous:
        options.append(f"--link-dest={previous.data}")

    partial = folder / FOLDER / name / PARTIAL
    data = partial / "data"
    # The first pass writes nothing. It gives the preview and the space that will be needed.
    listing = ["--out-format=%n"] if dry_run else []
    plan = _run_rsync(host, ["--dry-run", *listing, *options], sources, data)
    size = _statistic(plan, "Total transferred file size")
    _check_space(size, folder)
    label = config.backup.jobs[name].source if name != SETTINGS_JOB else "system settings"
    if dry_run:
        return Result(
            job=name,
            dry_run=True,
            source=label,
            target=str(folder / FOLDER / name),
            files=_regular_files(plan),
            copied_files=_statistic(plan, "Number of regular files transferred"),
            copied_bytes=size,
            preview=_preview(plan),
        )

    final = partial.with_name(_stamp(created))
    if os.path.lexists(final):
        raise BackupError(f"{final} already exists", "Move it away and try again.")
    try:
        # Copies can contain private files, so other users may not even look inside.
        for directory in (folder / FOLDER, partial.parent):
            directory.mkdir(mode=0o700, exist_ok=True)
            directory.chmod(0o700)
        if partial.is_symlink():
            raise BackupError(f"{partial} is a link, not a folder", "Remove it and try again.")
        partial.mkdir(mode=0o700, exist_ok=True)
        data.mkdir(mode=0o700, exist_ok=True)
        # --delete applies only to our own unfinished copy, left by an interrupted backup.
        output = _run_rsync(host, ["--delete", *options], sources, data)
        if config.backup.checksums:
            _write_checksums(partial, previous)
        else:
            (partial / CHECKSUMS).unlink(missing_ok=True)
        files = _regular_files(output)
        _write_manifest(
            partial,
            {
                "tool": "orangenas",
                "version": __version__,
                "job": name,
                "source": label,
                "source_mount": source_mount,
                "created": created,
                "files": files,
            },
        )
        if hasattr(os, "sync"):
            os.sync()  # the drive may be unplugged soon after
        partial.rename(final)
    except OSError as error:
        raise BackupError(f"the backup drive could not be used: {error.strerror}") from error
    removed, notes = _remove_old_copies(folder, name, config.backup.keep)
    return Result(
        job=name,
        dry_run=False,
        source=label,
        target=str(final),
        files=files,
        copied_files=_statistic(output, "Number of regular files transferred"),
        copied_bytes=_statistic(output, "Total transferred file size"),
        removed_copies=removed,
        notes=notes,
    )


def record_backup(state: State, now: float, job: str, error: BackupError | None) -> None:
    """Remember the outcome for ``status``, ``health`` and ``logs``."""
    backups = state.read(BACKUPS)
    entry = backups.get(job) if isinstance(backups.get(job), dict) else {}
    entry = {**entry, "last_attempt": int(now), "last_result": "failed" if error else "ok"}
    if not error:
        entry["last_success"] = int(now)
    state.write(BACKUPS, {**backups, job: entry})
    if error:
        state.add_event(
            now, "backup", "critical", f"Backup of {job} failed: {error.message}", error.details
        )
    else:
        state.add_event(now, "backup", "ok", f"Backup of {job} finished")


# --- Restore ----------------------------------------------------------------------------------


def _restore_target(copy: Copy, requested: str | None, now: float) -> Path:
    if requested:
        target = Path(requested)
        if not target.is_absolute():
            raise BackupError("the folder given with --to must be a full path")
        return target
    stamp = _stamp(now)
    if copy.job == SETTINGS_JOB:
        return Path.home() / f"orangenas-settings-restored-{stamp}"
    source = PurePosixPath(copy.source)
    return Path(source.parent) / f"{source.name}-restored-{stamp}"


def run_restore(
    host: Host,
    config: Config,
    job: str,
    *,
    copy_name: str | None = None,
    path: str | None = None,
    to: str | None = None,
    dry_run: bool = False,
) -> Result:
    """Copy files back into a new folder. Existing files are never touched."""
    folder = check_destination(host, config)
    copy = find_copy(folder, job, copy_name)
    wanted = PurePosixPath(path.lstrip("/")) if path else PurePosixPath(".")
    if ".." in wanted.parts:
        raise BackupError('the path to restore may not contain ".."')
    if not os.path.lexists(copy.data / wanted):
        raise BackupError(f"{path} is not in the copy {copy.name} of {job}")

    target = _restore_target(copy, to, host.now())
    if os.path.lexists(target):
        raise BackupError(
            f"{target} already exists",
            "Choose a folder that does not exist yet, so that nothing can be overwritten.",
        )
    if not target.parent.is_dir():
        raise BackupError(
            f"{target.parent} does not exist", "Mount its drive, or choose another place with --to."
        )
    parent = target.parent.resolve()
    if _inside(parent, folder):
        raise BackupError("files cannot be restored into the backup folder itself")
    if to is None and job != SETTINGS_JOB:
        mount = mount_for(parent, read_mounts(host))
        if mount is None or mount.mountpoint not in ("", copy.source_mount):
            raise BackupError(
                f"the original drive of {job} is not mounted at {copy.source_mount}",
                "Mount it, or choose another place with --to.",
            )

    # "/./" tells rsync to keep the folder structure that comes after it.
    sources = [f"{copy.data}/./{wanted}" if path else f"{copy.data}/"]
    options = ["--relative"] if path else []
    listing = ["--out-format=%n"] if dry_run else []
    plan = _run_rsync(host, ["--dry-run", *listing, *options], sources, target)
    size = _statistic(plan, "Total transferred file size")
    _check_space(size, parent)
    output = plan
    if not dry_run:
        try:
            target.mkdir(mode=0o700)
        except OSError as error:
            raise BackupError(
                f"{target} could not be created: {error.strerror}", "Run the command with sudo."
            ) from error
        output = _run_rsync(host, ["--ignore-existing", *options], sources, target)
    return Result(
        job=job,
        dry_run=dry_run,
        source=f"copy {copy.name}" + (f", {wanted}" if path else ""),
        target=str(target),
        files=_regular_files(output),
        copied_files=_statistic(output, "Number of regular files transferred"),
        copied_bytes=_statistic(output, "Total transferred file size"),
        preview=_preview(plan) if dry_run else [],
    )

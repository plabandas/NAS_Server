"""The installer and uninstaller, run for real inside a temporary folder."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from orangenas import __version__

ROOT = Path(__file__).parents[1]
UNITS = sorted(path.name for path in (ROOT / "systemd").iterdir())

pytestmark = pytest.mark.skipif(
    os.name != "posix" or not os.access("/usr/bin/python3", os.X_OK),
    reason="needs a Linux shell",
)


class Installation:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.program = root / "usr/local/bin/orangenas"
        self.config = root / "etc/orangenas/config.toml"

    def run(self, script: str, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["/bin/sh", str(ROOT / "scripts" / script), *arguments],
            env={**os.environ, "DESTDIR": str(self.root)},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )

    def files(self) -> set[str]:
        return {
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file()
        }


@pytest.fixture
def target(tmp_path) -> Installation:
    root = tmp_path / "a system"  # the space is deliberate
    root.mkdir()
    return Installation(root)


def test_dry_run_changes_nothing(target):
    done = target.run("install.sh", "--dry-run")
    assert done.returncode == 0, done.stderr
    assert "nothing was changed" in done.stdout
    assert target.files() == set()


def test_nothing_happens_without_confirmation(target):
    done = target.run("install.sh")
    assert done.returncode == 1
    assert "add --yes" in done.stderr
    assert target.files() == set()


def test_install_run_update_and_remove(target):
    done = target.run("install.sh", "--yes")
    assert done.returncode == 0, done.stderr
    installed = {
        "usr/local/bin/orangenas",
        "etc/orangenas/config.toml",
        "etc/orangenas/dashboard-password",
        "var/log/orangenas-install.log",
        *(f"etc/systemd/system/{unit}" for unit in UNITS),
    }
    assert target.files() == installed

    shown = subprocess.run(
        [str(target.program), "--version"], capture_output=True, text=True, check=True
    )
    assert shown.stdout.strip() == f"orangenas {__version__}"

    target.config.write_text("# mine\n")
    again = target.run("install.sh", "--yes")
    assert again.returncode == 0, again.stderr
    assert "Update" in again.stdout
    assert target.config.read_text() == "# mine\n"
    assert target.files() == installed

    removed = target.run("uninstall.sh", "--dry-run")
    assert target.files() == installed
    removed = target.run("uninstall.sh", "--yes")
    assert removed.returncode == 0, removed.stderr
    assert target.files() == {
        "etc/orangenas/config.toml",
        "etc/orangenas/dashboard-password",
        "var/log/orangenas-install.log",
    }


def test_purge_keeps_files_it_does_not_know(target):
    target.run("install.sh", "--yes")
    (target.config.parent / "notes.txt").write_text("mine")
    done = target.run("uninstall.sh", "--yes", "--purge")
    assert done.returncode == 0, done.stderr
    assert "contains other files" in done.stdout
    assert target.files() == {"etc/orangenas/notes.txt"}
    assert "not installed" in target.run("uninstall.sh", "--yes").stdout


def test_another_program_with_the_same_name_is_safe(target):
    target.program.parent.mkdir(parents=True)
    target.program.write_text("#!/bin/sh\necho mine\n")
    assert "another program" in target.run("install.sh", "--yes").stderr
    target.run("uninstall.sh", "--yes")
    assert target.program.read_text() == "#!/bin/sh\necho mine\n"


@pytest.mark.parametrize("script", ["install.sh", "uninstall.sh"])
def test_unknown_options_stop_the_script(target, script):
    assert target.run(script, "--yes", "--now").returncode == 64
    assert target.files() == set()

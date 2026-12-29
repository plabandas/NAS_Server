"""Read-only access to the machine being inspected.

Every fact the toolkit reports comes through :class:`Host`: files under ``/proc``, ``/sys``
and ``/etc``, filesystem usage, and the output of a few standard tools. Keeping that in one
place means the collectors can be tested against a directory of sample files, with no
Orange Pi attached, and means there is a single spot to audit for how commands are run.
"""

from __future__ import annotations

import os
import platform
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

# Debian leaves the sbin directories out of a normal user's PATH, but tools such as smartctl
# live there. A fixed list also means a modified PATH cannot redirect us when run with sudo.
SEARCH_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
COMMAND_TIMEOUT_SECONDS = 10.0
MAX_FILE_BYTES = 1024 * 1024


@dataclass(frozen=True)
class CommandResult:
    """Outcome of running a command. ``failure`` is set when it could not run to completion."""

    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    failure: str | None = None

    @property
    def ok(self) -> bool:
        return self.failure is None and self.returncode == 0


@dataclass(frozen=True)
class FilesystemUsage:
    total_bytes: int
    used_bytes: int
    available_bytes: int

    @property
    def used_percent(self) -> float:
        """Share of the space ordinary users can fill, calculated the way ``df`` does."""
        usable = self.used_bytes + self.available_bytes
        return round(100 * self.used_bytes / usable, 1) if usable else 0.0


class Host:
    """The running system, or a directory laid out like one."""

    def __init__(self, root: str | Path = "/") -> None:
        self.root = Path(root)

    def path(self, absolute: str) -> Path:
        return self.root / absolute.lstrip("/")

    def is_linux(self) -> bool:
        return sys.platform.startswith("linux")

    def machine(self) -> str:
        return platform.machine()

    def python_version(self) -> tuple[int, int, int]:
        return sys.version_info[:3]

    def now(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def read_text(self, absolute: str) -> str | None:
        """Return the file's text, or None if it is missing or unreadable.

        Reading some ``/sys`` files fails with an I/O error when the hardware has no answer
        (the speed of an unplugged network port, for example), so that counts as unreadable.
        """
        try:
            with open(self.path(absolute), "rb") as handle:
                data = handle.read(MAX_FILE_BYTES)
        except OSError:
            return None
        return data.decode("utf-8", errors="replace")

    def list_dir(self, absolute: str) -> list[str]:
        try:
            return sorted(entry.name for entry in self.path(absolute).iterdir())
        except OSError:
            return []

    def exists(self, absolute: str) -> bool:
        try:
            return self.path(absolute).exists()
        except OSError:
            return False

    def file_mode(self, path: Path) -> int | None:
        """Permission bits of one of our own files, given its real path."""
        try:
            return stat.S_IMODE(path.stat().st_mode)
        except OSError:
            return None

    def usage(self, mountpoint: str) -> FilesystemUsage | None:
        try:
            stats = os.statvfs(self.path(mountpoint))
        except OSError:
            return None
        return FilesystemUsage(
            total_bytes=stats.f_blocks * stats.f_frsize,
            used_bytes=(stats.f_blocks - stats.f_bfree) * stats.f_frsize,
            available_bytes=stats.f_bavail * stats.f_frsize,
        )

    def which(self, command: str) -> str | None:
        return shutil.which(command, path=SEARCH_PATH)

    def run(
        self, args: Sequence[str], timeout: float | None = COMMAND_TIMEOUT_SECONDS
    ) -> CommandResult:
        """Run a command from an argument list. No shell is ever involved."""
        executable = self.which(args[0])
        if executable is None:
            return CommandResult(None, failure=f"{args[0]} is not installed")
        try:
            completed = subprocess.run(
                [executable, *args[1:]],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=timeout,
                check=False,
                encoding="utf-8",
                errors="replace",
                env={"PATH": SEARCH_PATH, "LC_ALL": "C"},
            )
        except subprocess.TimeoutExpired:
            return CommandResult(None, failure=f"{args[0]} gave no answer in {timeout:g} seconds")
        except OSError as error:
            return CommandResult(None, failure=f"{args[0]} could not run: {error.strerror}")
        return CommandResult(completed.returncode, completed.stdout, completed.stderr)

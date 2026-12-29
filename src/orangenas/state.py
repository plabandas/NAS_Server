"""Small files that remember backups, alerts and recent events.

Files are written only when something happens, to spare the system card. The event list has a
fixed maximum length, so it can never fill the card.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - only on Windows, where nothing here is used
    fcntl = None  # type: ignore[assignment]

SYSTEM_STATE = Path("/var/lib/orangenas")
SYSTEM_RUNTIME = Path("/run/orangenas")
ENVIRONMENT_VARIABLE = "ORANGENAS_STATE_DIR"
MAX_EVENTS = 500
MAX_DETAILS = 20

BACKUPS = "backups.json"
ALERTS = "alerts.json"
EVENTS = "events.jsonl"
DISK_HEALTH = "disk-health.json"
# The dashboard reads these without being root. The other files can name private files.
_FOR_EVERYONE = {BACKUPS, DISK_HEALTH}


class StateError(Exception):
    """The state folder cannot be written."""


@dataclass(frozen=True)
class Event:
    time: int
    kind: str
    level: str
    message: str
    details: list[str] = field(default_factory=list)


def is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def _user_directory() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "orangenas"


class State:
    """``runtime`` holds data that changes often; on a real system it is kept in memory."""

    def __init__(self, directory: Path, runtime: Path | None = None) -> None:
        self.directory = directory
        self.runtime = runtime or directory

    @classmethod
    def locate(cls) -> State:
        """Use the shared folder for root, and for users who have not made backups of their own."""
        chosen = os.environ.get(ENVIRONMENT_VARIABLE)
        if chosen:
            return cls(Path(chosen))
        own = _user_directory()
        if not is_root() and own.is_dir():
            return cls(own, SYSTEM_RUNTIME)
        if not is_root() and not SYSTEM_STATE.is_dir():
            return cls(own, SYSTEM_RUNTIME)
        return cls(SYSTEM_STATE, SYSTEM_RUNTIME)

    @classmethod
    def for_writing(cls) -> State:
        chosen = os.environ.get(ENVIRONMENT_VARIABLE)
        if chosen or is_root():
            return cls.locate()
        return cls(_user_directory())

    def _path(self, name: str) -> Path:
        return (self.runtime if name == DISK_HEALTH else self.directory) / name

    def read(self, name: str) -> dict[str, Any]:
        try:
            data = json.loads(self._path(name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def write(self, name: str, data: dict[str, Any]) -> None:
        self._replace(self._path(name), json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    def _replace(self, path: Path, text: str) -> None:
        """Write a new file and rename it, so a power cut never leaves half a file."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as stream:
                    stream.write(text)
                Path(temporary).chmod(0o644 if path.name in _FOR_EVERYONE else 0o600)
                Path(temporary).replace(path)
            except OSError:
                Path(temporary).unlink(missing_ok=True)
                raise
        except OSError as error:
            raise StateError(f"{path} cannot be written: {error.strerror}") from error

    def add_event(
        self, now: float, kind: str, level: str, message: str, details: Sequence[str] = ()
    ) -> None:
        event = Event(int(now), kind, level, message, list(details[:MAX_DETAILS]))
        events = [*self.events(), event][-MAX_EVENTS:]
        lines = (json.dumps(asdict(item), ensure_ascii=False) for item in events)
        self._replace(self._path(EVENTS), "\n".join(lines) + "\n")

    def events(self) -> list[Event]:
        """All remembered events, oldest first. Damaged lines are skipped."""
        try:
            lines = self._path(EVENTS).read_text(encoding="utf-8").splitlines()
        except PermissionError as error:
            raise StateError(f"{self._path(EVENTS)} cannot be read; run with sudo") from error
        except (OSError, UnicodeDecodeError):
            return []
        found = []
        for line in lines:
            try:
                found.append(Event(**json.loads(line)))
            except (TypeError, ValueError):
                continue
        return found

    @contextmanager
    def lock(self) -> Iterator[None]:
        """Allow one backup or restore at a time."""
        path = self.directory / "lock"
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            # Private, because any user who can open a lock file can also hold the lock.
            handle = os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "w")
        except OSError as error:
            raise StateError(f"{path} cannot be written: {error.strerror}") from error
        with handle:
            if fcntl is not None:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as error:
                    raise StateError("another backup or restore is already running") from error
            yield

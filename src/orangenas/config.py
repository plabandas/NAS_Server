"""Loading and validating the optional TOML configuration file.

The toolkit works with no configuration at all. When a file is present it is checked in
full, and every problem is reported at once, so a typo never silently disables an alert.
"""

from __future__ import annotations

import difflib
import ipaddress
import math
import os
import re
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path, PurePosixPath
from typing import Any

from orangenas.services import KNOWN_SERVICES

SYSTEM_CONFIG = Path("/etc/orangenas/config.toml")
ENVIRONMENT_VARIABLE = "ORANGENAS_CONFIG"
SMART_DEVICE_TYPES = (
    "auto",
    "sat",
    "scsi",
    "sntasmedia",
    "sntjmicron",
    "sntrealtek",
    "usbjmicron",
    "usbprolific",
    "usbsunplus",
)
SETTINGS_JOB = "settings"
_JOB_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}")
_UNIT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9:_.@\\-]*\.(service|socket|timer|mount)")


class ConfigError(Exception):
    """The configuration cannot be used. ``problems`` lists every reason."""

    def __init__(self, path: Path | None, problems: list[str]) -> None:
        self.path = path
        self.problems = problems
        super().__init__("; ".join(problems))


@dataclass(frozen=True)
class Thresholds:
    cpu_temperature_warning: float = 70.0
    cpu_temperature_critical: float = 85.0
    memory_warning_percent: float = 85.0
    memory_critical_percent: float = 95.0
    swap_warning_percent: float = 50.0
    storage_warning_percent: float = 85.0
    storage_critical_percent: float = 95.0
    load_warning_per_core: float = 2.0


@dataclass(frozen=True)
class StorageSettings:
    expected_mounts: list[str] = field(default_factory=list)
    smart: bool = True
    smart_device_type: str = "auto"


@dataclass(frozen=True)
class ServiceSettings:
    required: list[str] = field(default_factory=list)
    extra_units: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BackupJob:
    source: str
    exclude: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BackupSettings:
    destination: str = ""
    keep: int = 0
    max_age_days: int = 7
    checksums: bool = True
    save_settings: bool = False
    allow_same_filesystem: bool = False
    jobs: dict[str, BackupJob] = field(default_factory=dict)


@dataclass(frozen=True)
class DashboardSettings:
    listen: str = "127.0.0.1"
    port: int = 8480
    refresh_seconds: int = 10


@dataclass(frozen=True)
class NotificationSettings:
    telegram: bool = False
    email: bool = False
    minimum_level: str = "warning"
    cooldown_hours: int = 12
    backup_success: bool = False
    restart: bool = True


@dataclass(frozen=True)
class Config:
    thresholds: Thresholds = field(default_factory=Thresholds)
    storage: StorageSettings = field(default_factory=StorageSettings)
    services: ServiceSettings = field(default_factory=ServiceSettings)
    backup: BackupSettings = field(default_factory=BackupSettings)
    dashboard: DashboardSettings = field(default_factory=DashboardSettings)
    notifications: NotificationSettings = field(default_factory=NotificationSettings)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


Validator = Callable[[Any], str | None]


def _number(low: float, high: float) -> Validator:
    def check(value: Any) -> str | None:
        if isinstance(value, bool) or not isinstance(value, int | float):
            return "must be a number"
        if not math.isfinite(value) or not low <= value <= high:
            return f"must be between {low:g} and {high:g}"
        return None

    return check


def _integer(low: int, high: int) -> Validator:
    def check(value: Any) -> str | None:
        if isinstance(value, bool) or not isinstance(value, int):
            return "must be a whole number"
        return None if low <= value <= high else f"must be between {low} and {high}"

    return check


def _boolean(value: Any) -> str | None:
    return None if isinstance(value, bool) else "must be true or false"


def _strings(check_item: Callable[[str], str | None]) -> Validator:
    def check(value: Any) -> str | None:
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            return "must be a list of strings"
        return next((problem for item in value if (problem := check_item(item))), None)

    return check


def _mountpoint(value: str) -> str | None:
    path = PurePosixPath(value)
    if not path.is_absolute() or ".." in path.parts:
        return f'"{value}" must be a full path such as "/srv/dev-disk-by-uuid-1234"'
    return None


def _optional_path(value: Any) -> str | None:
    if not isinstance(value, str):
        return "must be text"
    return _mountpoint(value) if value else None


def _choice(*choices: str) -> Validator:
    return lambda value: None if value in choices else f"must be one of {', '.join(choices)}"


def _exclude(value: str) -> str | None:
    return None if value.strip() and "\n" not in value else "must not contain empty patterns"


def _jobs(value: Any) -> str | None:
    if not isinstance(value, dict):
        return "must be sections such as [backup.jobs.photos]"
    for name, job in value.items():
        if not _JOB_NAME.fullmatch(name) or name == SETTINGS_JOB:
            return (
                f'"{name}" cannot be used as a name; use small letters, digits, "-" and "_", '
                f'and not "{SETTINGS_JOB}"'
            )
        if not isinstance(job, dict):
            return f"{name} must be a section such as [backup.jobs.{name}]"
        if unknown := [key for key in job if key not in ("source", "exclude")]:
            return f"{name}.{unknown[0]}: {_unknown(unknown[0], ['source', 'exclude'])}"
        source = job.get("source")
        if not isinstance(source, str) or not source:
            return f"{name} needs a source, the full path of the folder to back up"
        problem = _mountpoint(source) or _strings(_exclude)(job.get("exclude", []))
        if problem:
            return f"{name}: {problem}"
        if source.rstrip("/") == "":
            return f"{name}: the whole system cannot be backed up; choose a folder"
    return None


def _listen(value: Any) -> str | None:
    """Accept one address of this machine that cannot be reached from the internet."""
    try:
        address = ipaddress.ip_address(value if isinstance(value, str) else "")
    except ValueError:
        return 'must be an IP address such as "127.0.0.1"'
    if address.is_unspecified:
        return "must be one specific address, so that you choose who can connect"
    tailscale = address.version == 4 and address in ipaddress.ip_network("100.64.0.0/10")
    if address.is_multicast or not (address.is_private or tailscale):
        return "must not be a public address; use Tailscale or an SSH tunnel for remote access"
    return None


def _unit(value: str) -> str | None:
    return None if _UNIT_NAME.fullmatch(value) else f'"{value}" is not a systemd unit name'


def _smart_type(value: Any) -> str | None:
    return (
        None if value in SMART_DEVICE_TYPES else f"must be one of {', '.join(SMART_DEVICE_TYPES)}"
    )


_PERCENT = _number(1, 100)
_TEMPERATURE = _number(1, 150)
_VALIDATORS: dict[str, dict[str, Validator]] = {
    "thresholds": {
        "cpu_temperature_warning": _TEMPERATURE,
        "cpu_temperature_critical": _TEMPERATURE,
        "memory_warning_percent": _PERCENT,
        "memory_critical_percent": _PERCENT,
        "swap_warning_percent": _PERCENT,
        "storage_warning_percent": _PERCENT,
        "storage_critical_percent": _PERCENT,
        "load_warning_per_core": _number(0.1, 100),
    },
    "storage": {
        "expected_mounts": _strings(_mountpoint),
        "smart": _boolean,
        "smart_device_type": _smart_type,
    },
    "services": {
        "required": _strings(lambda value: None),
        "extra_units": _strings(_unit),
    },
    "backup": {
        "destination": _optional_path,
        "keep": _integer(0, 1000),
        "max_age_days": _integer(0, 3650),
        "checksums": _boolean,
        "save_settings": _boolean,
        "allow_same_filesystem": _boolean,
        "jobs": _jobs,
    },
    "dashboard": {
        "listen": _listen,
        "port": _integer(1024, 65535),
        "refresh_seconds": _integer(2, 3600),
    },
    "notifications": {
        "telegram": _boolean,
        "email": _boolean,
        "minimum_level": _choice("warning", "critical"),
        "cooldown_hours": _integer(1, 720),
        "backup_success": _boolean,
        "restart": _boolean,
    },
}
_SECTIONS: dict[str, type] = {
    "thresholds": Thresholds,
    "storage": StorageSettings,
    "services": ServiceSettings,
    "backup": BackupSettings,
    "dashboard": DashboardSettings,
    "notifications": NotificationSettings,
}
_ORDERED_PAIRS = (
    ("cpu_temperature_warning", "cpu_temperature_critical"),
    ("memory_warning_percent", "memory_critical_percent"),
    ("storage_warning_percent", "storage_critical_percent"),
)


def _unknown(name: str, known: list[str]) -> str:
    close = difflib.get_close_matches(name, known, n=1)
    return f"unknown setting; did you mean {close[0]}?" if close else "unknown setting"


def parse_config(data: Mapping[str, Any], path: Path | None = None) -> Config:
    problems: list[str] = []
    sections: dict[str, Any] = {}
    for section, values in data.items():
        if section not in _SECTIONS:
            problems.append(f"[{section}]: {_unknown(section, list(_SECTIONS))}")
        elif not isinstance(values, dict):
            problems.append(f"{section}: must be a section written as [{section}]")
        else:
            accepted = {}
            for key, value in values.items():
                validator = _VALIDATORS[section].get(key)
                problem = (
                    validator(value) if validator else _unknown(key, list(_VALIDATORS[section]))
                )
                if problem:
                    problems.append(f"{section}.{key}: {problem}")
                elif (section, key) == ("backup", "jobs"):
                    accepted[key] = {name: BackupJob(**job) for name, job in value.items()}
                else:
                    accepted[key] = value
            sections[section] = _SECTIONS[section](**accepted)

    config = Config(**sections)
    for warning, critical in _ORDERED_PAIRS:
        if getattr(config.thresholds, warning) >= getattr(config.thresholds, critical):
            problems.append(f"thresholds.{warning}: must be lower than {critical}")
    known = [*KNOWN_SERVICES, *config.services.extra_units]
    for name in config.services.required:
        if name not in known:
            problems.append(
                f'services.required: "{name}" is not known; use {", ".join(KNOWN_SERVICES)}, '
                "or a unit listed in extra_units"
            )
    if (config.backup.jobs or config.backup.save_settings) and not config.backup.destination:
        problems.append("backup.destination: is needed when backups are set up")
    if problems:
        raise ConfigError(path, problems)
    return config


def find_config(explicit: str | None = None) -> Path | None:
    """Pick the file to use: --config, then the environment, then the user's, then /etc."""
    chosen = explicit or os.environ.get(ENVIRONMENT_VARIABLE)
    if chosen:
        return Path(chosen)
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    for candidate in (Path(base) / "orangenas" / "config.toml", SYSTEM_CONFIG):
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def load_config(path: Path | None) -> Config:
    if path is None:
        return Config()
    try:
        with open(path, "rb") as handle:
            data = tomllib.load(handle)
    except OSError as error:
        raise ConfigError(path, [f"cannot be read: {error.strerror}"]) from error
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(path, [f"is not valid TOML: {error}"]) from error
    return parse_config(data, path)


def setting_names() -> list[str]:
    """Every supported setting, used to keep the example file and documentation honest."""
    return [f"{name}.{item.name}" for name, kind in _SECTIONS.items() for item in fields(kind)]

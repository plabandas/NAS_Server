"""Loading and validating the optional TOML configuration file.

The toolkit works with no configuration at all. When a file is present it is checked in
full, and every problem is reported at once, so a typo never silently disables an alert.
"""

from __future__ import annotations

import difflib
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
class Config:
    thresholds: Thresholds = field(default_factory=Thresholds)
    storage: StorageSettings = field(default_factory=StorageSettings)
    services: ServiceSettings = field(default_factory=ServiceSettings)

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
}
_SECTIONS: dict[str, type] = {
    "thresholds": Thresholds,
    "storage": StorageSettings,
    "services": ServiceSettings,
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

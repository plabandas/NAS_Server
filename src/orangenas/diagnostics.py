"""The ``doctor`` and ``report`` commands. They give advice and never change anything."""

from __future__ import annotations

import ipaddress
import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, fields, is_dataclass
from pathlib import Path
from typing import Any

from orangenas.backup import BackupError, check_destination, job_names
from orangenas.config import Config, ConfigError
from orangenas.environment import FAILED, OK, WARNING, Check, EnvironmentReport, check_environment
from orangenas.host import Host
from orangenas.monitoring import CRITICAL, UNKNOWN, HealthReport, Snapshot, assess, take_snapshot
from orangenas.notifications import NotificationError, is_enabled, load_secrets, secrets_path
from orangenas.state import State

_WRITABLE_BY_EVERYONE = 0o002


@dataclass(frozen=True)
class Diagnosis:
    level: str
    checks: list[Check]
    not_checked: list[str]


@dataclass(frozen=True)
class SupportReport:
    environment: EnvironmentReport
    snapshot: Snapshot
    health: HealthReport
    diagnosis: Diagnosis


def _configuration_checks(
    host: Host, path: Path | None, error: ConfigError | None
) -> Iterator[Check]:
    if path is None:
        yield Check("Configuration", OK, "no file, using the built-in defaults")
        return
    if error:
        yield Check(
            "Configuration",
            FAILED,
            f"{path} cannot be used",
            "Fix these settings: " + "; ".join(error.problems),
        )
    else:
        yield Check("Configuration", OK, str(path))
    mode = host.file_mode(path)
    if mode is not None and mode & _WRITABLE_BY_EVERYONE:
        yield Check(
            "Configuration access",
            WARNING,
            "every user can change the configuration file",
            f"Limit it with: sudo chmod o-w {path}",
        )


def _is_system_path(mountpoint: str) -> bool:
    return mountpoint in ("/", "/boot") or mountpoint.startswith("/boot/")


def _watched_drive_checks(snapshot: Snapshot, config: Config) -> Iterator[Check]:
    if config.storage.expected_mounts:
        return
    data = [
        filesystem.mountpoint
        for filesystem in snapshot.storage.filesystems()
        if filesystem.mountpoint and not _is_system_path(filesystem.mountpoint)
    ]
    if data:
        yield Check(
            "Data drive",
            WARNING,
            "you will not be told if your data drive disappears",
            f"Add this to the [storage] section: expected_mounts = {json.dumps(data)}",
        )


def _router_check(host: Host, gateway: str | None) -> Check:
    """Use what the kernel already knows about the router, so that nothing is sent."""
    if gateway is None:
        return Check(
            "Router",
            WARNING,
            "no default route",
            "Check the Ethernet cable and that your router's DHCP server is on.",
        )
    states: set[str] = set()
    try:
        address = str(ipaddress.ip_address(gateway))
        result = host.run(["ip", "-json", "neighbour", "show", "to", address])
        entries = json.loads(result.stdout or "[]") if result.ok else []
        states = {state for entry in entries for state in entry.get("state", [])}
    except (AttributeError, TypeError, ValueError):
        pass
    if states and states <= {"FAILED", "INCOMPLETE"}:
        return Check(
            "Router",
            FAILED,
            f"{gateway} does not answer",
            "Check the cable, and restart the router if other devices are offline too.",
        )
    return Check("Router", OK, gateway if states else f"{gateway}, not contacted recently")


def _dns_check(host: Host) -> Check:
    lines = [line.split() for line in (host.read_text("/etc/resolv.conf") or "").splitlines()]
    if any(len(words) > 1 and words[0] == "nameserver" for words in lines):
        return Check("Name lookup (DNS)", OK, "configured")
    return Check(
        "Name lookup (DNS)",
        WARNING,
        "no DNS server is configured",
        "Updates will not download. Set a DNS server in OpenMediaVault or on your router.",
    )


def _backup_check(host: Host, config: Config) -> Check:
    if not job_names(config):
        return Check(
            "Backup",
            WARNING,
            "not set up",
            "One drive is not a backup. See docs/backup.md.",
        )
    if not host.which("rsync"):
        return Check(
            "Backup", FAILED, "rsync is missing", "Install it with: sudo apt install rsync"
        )
    try:
        folder = check_destination(host, config)
    except BackupError as error:
        return Check("Backup", FAILED, error.message, error.advice)
    return Check("Backup", OK, f"{', '.join(job_names(config))} to {folder}")


def _alert_checks(host: Host, config: Config, path: Path | None) -> Iterator[Check]:
    if not is_enabled(config):
        return
    try:
        load_secrets(host, config, secrets_path(path))
    except NotificationError as error:
        yield Check("Alerts", FAILED, "cannot be sent", f"{error}. See docs/notifications.md.")
    else:
        yield Check("Alerts", OK, "configured; test them with: sudo orangenas notify")


def _health_checks(health: HealthReport) -> Iterator[Check]:
    if health.level == OK:
        yield Check("Health", OK, "no problems found")
    for problem in health.problems:
        level = FAILED if problem.level == CRITICAL else WARNING
        yield Check("Health", level, problem.message, problem.advice)


def examine(
    host: Host,
    config: Config,
    state: State,
    path: Path | None = None,
    error: ConfigError | None = None,
) -> SupportReport:
    """Run every check. A broken configuration is reported, and the defaults are used."""
    environment = check_environment(host)
    snapshot = take_snapshot(host, config, state, smart=True)
    health = assess(snapshot, config)
    checks = [*environment.checks, *_configuration_checks(host, path, error)]
    if error is None:
        checks += _watched_drive_checks(snapshot, config)
        checks.append(_backup_check(host, config))
        checks += _alert_checks(host, config, path)
    if snapshot.network.error is None:
        checks.append(_router_check(host, snapshot.network.gateway))
    checks += [_dns_check(host), *_health_checks(health)]

    levels = {check.level for check in checks}
    level = next((level for level in (FAILED, WARNING) if level in levels), OK)
    if level == OK and health.level == UNKNOWN:
        level = UNKNOWN
    diagnosis = Diagnosis(level, checks, health.not_checked)
    return SupportReport(environment, snapshot, health, diagnosis)


# --- Hiding private details -------------------------------------------------------------------

_UUID = re.compile(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b")
_MAC = re.compile(r"\b[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}\b")
_IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_HOME = re.compile(r"/home/[^/\s\"']+")
_ORDINARY_MOUNT = re.compile(
    r"/|/boot(/efi|/firmware)?|/home|/tmp|/var|/var/log|/srv|/srv/dev-disk-by-[a-z]+-[0-9a-fA-F-]+"
)


class Redactor:
    """Replace private values with stable names, so ADDRESS-1 always means the same address."""

    def __init__(self, snapshot: Snapshot, config: Config) -> None:
        self._names: dict[str, str] = {}
        self._counts: dict[str, int] = {}
        if snapshot.system.hostname:
            self._names[snapshot.system.hostname] = "HOSTNAME"
        for interface in snapshot.network.interfaces:
            if interface.mac:
                self._name(interface.mac, "MAC")
            for address in interface.addresses:
                self._name(address.address, "ADDRESS")
        if snapshot.network.gateway:
            self._name(snapshot.network.gateway, "ADDRESS")
        filesystems = snapshot.storage.filesystems()
        for path in [
            *(filesystem.mountpoint for filesystem in filesystems),
            *config.storage.expected_mounts,
            config.backup.destination,
            *(job.source for job in config.backup.jobs.values()),
        ]:
            if path and not _ORDINARY_MOUNT.fullmatch(path):
                self._name(path, "/PATH")
        for filesystem in filesystems:
            if filesystem.label:
                self._name(filesystem.label, "LABEL")
        for job in config.backup.jobs:
            self._name(job, "JOB")
        # Longest first, so that a value is never half replaced by a shorter one inside it.
        known = sorted(self._names, key=len, reverse=True)
        self._known = re.compile(
            r"(?<![\w.-])(?:" + "|".join(map(re.escape, known)) + r")(?![\w-]|\.\w)"
            if known
            else r"(?!)"
        )

    def _name(self, value: str, kind: str) -> str:
        if value not in self._names:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            self._names[value] = f"{kind}-{self._counts[kind]}"
        return self._names[value]

    def text(self, text: str) -> str:
        text = self._known.sub(lambda match: self._names[match[0]], text)
        for pattern, kind in ((_UUID, "UUID"), (_MAC, "MAC"), (_IPV4, "ADDRESS")):
            text = pattern.sub(lambda match, kind=kind: self._name(match[0], kind), text)
        return _HOME.sub("/home/USER", text)


def _map_strings(value: Any, change: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return change(value)
    if isinstance(value, list):
        return [_map_strings(item, change) for item in value]
    if isinstance(value, dict):
        return {key: _map_strings(item, change) for key, item in value.items()}
    if is_dataclass(value) and not isinstance(value, type):
        changed = {
            item.name: _map_strings(getattr(value, item.name), change) for item in fields(value)
        }
        return type(value)(**changed)
    return value


def redact(report: SupportReport, config: Config) -> SupportReport:
    return _map_strings(report, Redactor(report.snapshot, config).text)

"""Collect one snapshot of the NAS and judge it against the configured limits."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from orangenas.config import Config
from orangenas.host import Host
from orangenas.network import NetworkInfo, read_network
from orangenas.services import ServicesInfo, read_services
from orangenas.storage import Disk, StorageInfo, read_mounts, read_storage
from orangenas.system import SystemInfo, read_system

OK, WARNING, CRITICAL, UNKNOWN = "ok", "warning", "critical", "unknown"


@dataclass(frozen=True)
class Snapshot:
    system: SystemInfo
    storage: StorageInfo
    network: NetworkInfo
    services: ServicesInfo
    missing_mounts: list[str]


@dataclass(frozen=True)
class Problem:
    level: str
    code: str
    message: str
    advice: str


@dataclass(frozen=True)
class HealthReport:
    """``not_checked`` lists what could not be examined, so "ok" is never overstated.

    ``level`` is "unknown" when no problem was found but an essential source was unreadable.
    """

    level: str
    problems: list[Problem]
    not_checked: list[str]


def find_missing_mounts(host: Host, expected: list[str]) -> list[str]:
    mounted = read_mounts(host)
    return [path for path in expected if (path.rstrip("/") or "/") not in mounted]


def take_snapshot(host: Host, config: Config, *, smart: bool = False) -> Snapshot:
    return Snapshot(
        system=read_system(host),
        storage=read_storage(
            host,
            smart=smart and config.storage.smart,
            smart_device_type=config.storage.smart_device_type,
        ),
        network=read_network(host),
        services=read_services(host, config.services.extra_units),
        missing_mounts=find_missing_mounts(host, config.storage.expected_mounts),
    )


def _level(value: float, warning: float, critical: float) -> str | None:
    if value >= critical:
        return CRITICAL
    return WARNING if value >= warning else None


def _system_problems(system: SystemInfo, config: Config) -> Iterator[Problem]:
    limits = config.thresholds
    celsius = system.temperature.cpu_celsius
    if celsius is not None and (
        level := _level(celsius, limits.cpu_temperature_warning, limits.cpu_temperature_critical)
    ):
        yield Problem(
            level,
            "cpu-temperature",
            f"The processor is at {celsius:g} °C",
            "Improve airflow or add a heatsink, and check what is using the processor.",
        )
    if memory := system.memory:
        level = _level(
            memory.used_percent, limits.memory_warning_percent, limits.memory_critical_percent
        )
        if level:
            yield Problem(
                level,
                "memory",
                f"Memory is {memory.used_percent:g}% used",
                "See what is using it with: ps aux --sort=-rss | head",
            )
        if memory.swap_used_percent >= limits.swap_warning_percent:
            yield Problem(
                WARNING,
                "swap",
                f"Swap is {memory.swap_used_percent:g}% used",
                "The system is short of memory. Swapping to an SD card is slow and wears it out.",
            )
    if system.load_average and system.cpu_count:
        # The 15-minute figure ignores short bursts such as a file copy starting.
        per_core = system.load_average[-1] / system.cpu_count
        if per_core >= limits.load_warning_per_core:
            yield Problem(
                WARNING,
                "load",
                f"Load has averaged {system.load_average[-1]:g} on {system.cpu_count} cores",
                "Look for a stuck or very busy process with: top",
            )


def _disk_problems(disk: Disk) -> Iterator[Problem]:
    if disk.smart is None:
        return
    if disk.smart.status == "failed":
        yield Problem(
            CRITICAL,
            "disk-failing",
            f"{disk.device} reports that it is failing",
            "Copy your files off this disk now, then replace it.",
        )
    if disk.smart.bad_sectors:
        counts = ", ".join(f"{count} {name}" for name, count in disk.smart.bad_sectors.items())
        yield Problem(
            WARNING,
            "disk-bad-sectors",
            f"{disk.device} has bad sectors: {counts}",
            "Make sure your backup is current. Plan to replace the disk if the numbers grow.",
        )


def _storage_problems(snapshot: Snapshot, config: Config) -> Iterator[Problem]:
    limits = config.thresholds
    for path in snapshot.missing_mounts:
        yield Problem(
            CRITICAL,
            "mount-missing",
            f"{path} is not mounted",
            "Check the drive's cable and power. Do not copy files to this path until it is back: "
            "they would fill the system card instead.",
        )
    for disk in snapshot.storage.disks:
        yield from _disk_problems(disk)
    for filesystem in snapshot.storage.filesystems():
        if filesystem.mountpoint is None:
            continue
        if filesystem.used_percent is not None and (
            level := _level(
                filesystem.used_percent,
                limits.storage_warning_percent,
                limits.storage_critical_percent,
            )
        ):
            yield Problem(
                level,
                "storage-full",
                f"{filesystem.mountpoint} is {filesystem.used_percent:g}% full",
                "Delete or move files you no longer need.",
            )
        if filesystem.mountpoint == "/" and filesystem.read_only:
            yield Problem(
                CRITICAL,
                "root-read-only",
                "The system card is mounted read-only",
                "This often means the card is failing. Back up your settings and see "
                "docs/recovery.md.",
            )


def _service_problems(services: ServicesInfo, config: Config) -> Iterator[Problem]:
    for service in services.services:
        required = service.key in config.services.required
        inspect = f"See why with: systemctl status {service.unit}"
        if service.state == "failed":
            level = CRITICAL if required else WARNING
            yield Problem(level, "service-failed", f"{service.label} has failed", inspect)
        elif required and service.state != "running":
            state = service.state.replace("-", " ")
            yield Problem(CRITICAL, "service-down", f"{service.label} is {state}", inspect)
        elif service.state == "stopped" and service.starts_at_boot:
            yield Problem(
                WARNING,
                "service-stopped",
                f"{service.label} is set to start at boot but is not running",
                inspect,
            )


def _network_problems(network: NetworkInfo) -> Iterator[Problem]:
    if network.error or not network.interfaces:
        return
    if not any(
        address.scope != "link-local" for i in network.interfaces for address in i.addresses
    ):
        yield Problem(
            CRITICAL,
            "network-no-address",
            "No network interface has a usable address",
            "Check the Ethernet cable and that your router's DHCP server is on.",
        )


def _not_checked(snapshot: Snapshot, config: Config) -> Iterator[str]:
    system = snapshot.system
    if system.temperature.cpu_celsius is None:
        yield "Processor temperature: no sensor found"
    if system.memory is None:
        yield "Memory: information could not be read"
    for error in (snapshot.storage.error, snapshot.network.error, snapshot.services.error):
        if error:
            yield error
    if not config.storage.expected_mounts:
        yield (
            "Missing drives: list your data drive under expected_mounts in the configuration "
            "to be told when it disappears"
        )
    if not config.storage.smart:
        yield "Disk health: turned off in the configuration"
    elif any(disk.smart is None for disk in snapshot.storage.disks):
        yield "Disk health: not read by this command"
    for disk in snapshot.storage.disks:
        if disk.smart and disk.smart.status in ("unavailable", "standby"):
            yield f"Disk health of {disk.device}: {disk.smart.reason}"


def _essentials_unreadable(snapshot: Snapshot) -> bool:
    return bool(
        snapshot.storage.error
        or snapshot.network.error
        or snapshot.services.error
        or snapshot.system.memory is None
    )


def assess(snapshot: Snapshot, config: Config) -> HealthReport:
    problems = [
        *_storage_problems(snapshot, config),
        *_system_problems(snapshot.system, config),
        *_service_problems(snapshot.services, config),
        *_network_problems(snapshot.network),
    ]
    problems.sort(key=lambda problem: problem.level != CRITICAL)
    level = UNKNOWN if _essentials_unreadable(snapshot) else OK
    if problems:
        level = problems[0].level
    return HealthReport(
        level=level,
        problems=problems,
        not_checked=list(_not_checked(snapshot, config)),
    )

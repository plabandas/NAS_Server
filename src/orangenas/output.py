"""Plain-text rendering. Meaning is always carried by words; colour only repeats it."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from orangenas.environment import EnvironmentReport
from orangenas.monitoring import HealthReport, Snapshot
from orangenas.network import Interface, NetworkInfo
from orangenas.services import ServicesInfo
from orangenas.storage import Disk, Filesystem, StorageInfo
from orangenas.system import SystemInfo, Temperatures

NOT_AVAILABLE = "not available"
_COLOURS = {"ok": "32", "warning": "33", "unknown": "33", "critical": "31", "failed": "31"}


class Style:
    def __init__(self, colour: bool = False) -> None:
        self.colour = colour

    def _wrap(self, text: str, code: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.colour else text

    def heading(self, text: str) -> str:
        return self._wrap(text, "1")

    def level(self, level: str, width: int = 0) -> str:
        return self._wrap(level.upper().ljust(width), _COLOURS.get(level, "0"))


def format_bytes(value: int | None) -> str:
    if value is None:
        return NOT_AVAILABLE
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit in ("B", "KiB", "MiB") else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TiB"


def format_duration(seconds: int | None) -> str:
    if seconds is None:
        return NOT_AVAILABLE
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    parts = [(days, "day"), (hours, "hour"), (rest // 60, "minute")]
    words = [f"{count} {name}{'' if count == 1 else 's'}" for count, name in parts if count]
    return ", ".join(words[:2]) or "less than a minute"


def _rows(rows: Iterable[tuple[str, str]], indent: str = "  ") -> list[str]:
    rows = list(rows)
    width = max((len(label) for label, _ in rows), default=0)
    return [f"{indent}{label.ljust(width)}  {value}" for label, value in rows]


def _table(header: Sequence[str], rows: Sequence[Sequence[str]], indent: str = "  ") -> list[str]:
    widths = [max(len(row[i]) for row in (header, *rows)) for i in range(len(header))]
    return [
        (
            indent + "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True))
        ).rstrip()
        for row in (header, *rows)
    ]


def render_system(system: SystemInfo, style: Style) -> list[str]:
    memory = system.memory
    cpu = NOT_AVAILABLE if system.cpu_percent is None else f"{system.cpu_percent:g}% used"
    if system.cpu_count:
        cpu += f", {system.cpu_count} cores"
    load = " ".join(f"{value:.2f}" for value in system.load_average or []) or NOT_AVAILABLE
    celsius = system.temperature.cpu_celsius
    if memory is None:
        memory_text = swap_text = NOT_AVAILABLE
    else:
        memory_text = (
            f"{format_bytes(memory.used_bytes)} of {format_bytes(memory.total_bytes)} "
            f"used ({memory.used_percent:g}%)"
        )
        swap_text = (
            f"{format_bytes(memory.swap_used_bytes)} of {format_bytes(memory.swap_total_bytes)} "
            f"used ({memory.swap_used_percent:g}%)"
            if memory.swap_total_bytes
            else "none configured"
        )
    os_text = system.os.name + (f" - {system.os.image}" if system.os.image else "")
    return [
        style.heading(system.hostname or "Unknown host"),
        *_rows(
            [
                ("Hardware", system.hardware or "not identified"),
                ("System", os_text),
                ("Kernel", f"{system.os.kernel or NOT_AVAILABLE} ({system.architecture})"),
                ("Uptime", format_duration(system.uptime_seconds)),
                ("Processor", cpu),
                ("Load", f"{load} (1, 5 and 15 minutes)" if system.load_average else load),
                ("Temperature", NOT_AVAILABLE if celsius is None else f"{celsius:g} °C"),
                ("Memory", memory_text),
                ("Swap", swap_text),
            ]
        ),
    ]


def _filesystem_row(filesystem: Filesystem) -> list[str]:
    if filesystem.mountpoint is None:
        usage = f"not mounted, {format_bytes(filesystem.size_bytes)}"
    elif filesystem.used_percent is None:
        usage = "usage not available"
    else:
        usage = (
            f"{format_bytes(filesystem.used_bytes)} of {format_bytes(filesystem.total_bytes)} "
            f"({filesystem.used_percent:g}%)"
        )
    if filesystem.read_only:
        usage += ", read-only"
    return [filesystem.mountpoint or "-", filesystem.device, filesystem.type or "-", usage]


def _filesystem_table(filesystems: Sequence[Filesystem], indent: str = "  ") -> list[str]:
    if not filesystems:
        return [f"{indent}No filesystems found"]
    return _table(
        ("MOUNTED AT", "DEVICE", "TYPE", "USED"),
        [_filesystem_row(filesystem) for filesystem in filesystems],
        indent,
    )


def _smart_text(disk: Disk) -> str:
    smart = disk.smart
    if smart is None:
        return "not requested"
    text = smart.status
    if smart.reason:
        text += f" - {smart.reason}"
    extras = []
    if smart.temperature_celsius is not None:
        extras.append(f"{smart.temperature_celsius} °C")
    if smart.power_on_hours is not None:
        extras.append(f"{smart.power_on_hours} hours powered on")
    extras += [f"{count} {name} sectors" for name, count in smart.bad_sectors.items()]
    return f"{text} ({', '.join(extras)})" if extras else text


def render_storage(storage: StorageInfo, missing_mounts: list[str], style: Style) -> list[str]:
    lines = [f"Not mounted but expected: {path}" for path in missing_mounts]
    if storage.error:
        return [*lines, storage.error]
    if not storage.disks:
        return [*lines, "No disks found"]
    for disk in storage.disks:
        if lines:
            lines.append("")
        details = [disk.kind, format_bytes(disk.size_bytes), disk.transport]
        lines.append(style.heading(disk.device))
        lines += _rows(
            [
                ("Model", disk.model or "not reported"),
                ("Type", ", ".join(detail for detail in details if detail)),
                ("Health", _smart_text(disk)),
            ]
        )
        lines += _filesystem_table(disk.filesystems)
    return lines


_SCOPE_NOTES = {
    "private": "local network",
    "tailscale": "your tailnet only, not public",
    "public": "public internet address",
    "link-local": "this network segment only",
    "carrier-nat": "carrier or Tailscale shared range, not public",
}


def _link_state(interface: Interface) -> str:
    # Tunnels such as Tailscale have no cable, so the kernel reports "unknown" while they work.
    if interface.state == "unknown" and interface.addresses:
        return "active"
    return interface.state


def render_network(network: NetworkInfo, style: Style) -> list[str]:
    lines: list[str] = [network.error] if network.error else []
    if not network.interfaces:
        lines.append("No network interfaces found")
    for interface in network.interfaces:
        speed = f"{interface.speed_mbps} Mb/s" if interface.speed_mbps else "speed not reported"
        lines.append(style.heading(interface.name))
        rows = [("State", _link_state(interface))]
        if interface.physical:
            rows += [("Speed", speed), ("MAC", interface.mac or NOT_AVAILABLE)]
        rows += [
            (
                "Address",
                f"{item.address}/{item.prefix_length} ({_SCOPE_NOTES.get(item.scope, item.scope)})",
            )
            for item in interface.addresses
        ]
        lines += _rows(rows)
    lines.append(f"Gateway: {network.gateway or 'none'}")
    return lines


def render_services(info: ServicesInfo, *, include_missing: bool = True) -> list[str]:
    if info.error:
        return [info.error]
    boot = {True: "starts at boot", False: "does not start at boot", None: ""}
    rows = [
        (service.label, service.state.replace("-", " "), boot[service.starts_at_boot])
        for service in info.services
        if include_missing or service.state != "not-installed"
    ]
    if not rows:
        return ["  None of the monitored services are installed"]
    return _table(("SERVICE", "STATE", "AT BOOT"), rows)


def render_temperature(temperatures: Temperatures) -> list[str]:
    if not temperatures.sensors:
        return ["No temperature sensors found on this hardware"]
    return _rows([(s.name, f"{s.celsius:g} °C") for s in temperatures.sensors], indent="")


def render_status(snapshot: Snapshot, report: HealthReport, style: Style) -> list[str]:
    storage = snapshot.storage
    storage_lines = (
        [f"  {storage.error}"] if storage.error else _filesystem_table(storage.filesystems())
    )
    network_rows = [
        (
            interface.name,
            ", ".join([_link_state(interface), *(a.address for a in interface.addresses)]),
        )
        for interface in snapshot.network.interfaces
    ]
    count = len(report.problems)
    found = f"{count} problem{'' if count == 1 else 's'} found; " if count else ""
    return [
        *render_system(snapshot.system, style),
        "",
        style.heading("Storage"),
        *storage_lines,
        "",
        style.heading("Network"),
        *(_rows(network_rows) or ["  No network interfaces found"]),
        "",
        style.heading("Services"),
        *render_services(snapshot.services, include_missing=False),
        "",
        f"Health: {style.level(report.level)} ({found}disk health is not included here)",
        "Details: orangenas health",
    ]


def render_health(report: HealthReport, style: Style) -> list[str]:
    lines = [f"Health: {style.level(report.level)}"]
    for problem in report.problems:
        lines += [
            f"  {style.level(problem.level, 8)}  {problem.message}",
            f"{'':12}{problem.advice}",
        ]
    if report.not_checked:
        lines += ["", "Not checked:", *(f"  - {item}" for item in report.not_checked)]
    return lines


def render_environment(report: EnvironmentReport, style: Style) -> list[str]:
    width = max(len(check.name) for check in report.checks)
    lines = []
    for check in report.checks:
        lines.append(f"{style.level(check.level, 7)}  {check.name.ljust(width)}  {check.detail}")
        if check.advice:
            lines.append(f"{'':{width + 11}}{check.advice}")
    summary = {
        "ok": "This system is a good fit.",
        "warning": "This system can be used, but read the warnings above.",
        "failed": "Fix the failed checks above first.",
    }
    return [*lines, "", summary[report.level]]

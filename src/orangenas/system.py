"""Operating system, processor, memory and temperature."""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field

from orangenas.host import Host

CPU_SAMPLE_SECONDS = 0.5


@dataclass(frozen=True)
class OperatingSystem:
    name: str
    id: str | None
    version_id: str | None
    codename: str | None
    kernel: str | None
    image: str | None


@dataclass(frozen=True)
class Memory:
    total_bytes: int
    used_bytes: int
    available_bytes: int
    used_percent: float
    swap_total_bytes: int
    swap_used_bytes: int
    swap_used_percent: float


@dataclass(frozen=True)
class TemperatureSensor:
    name: str
    celsius: float


@dataclass(frozen=True)
class Temperatures:
    cpu_celsius: float | None
    sensors: list[TemperatureSensor] = field(default_factory=list)


@dataclass(frozen=True)
class SystemInfo:
    hostname: str | None
    hardware: str | None
    architecture: str
    os: OperatingSystem
    cpu_count: int | None
    cpu_percent: float | None
    load_average: list[float] | None
    uptime_seconds: int | None
    memory: Memory | None
    temperature: Temperatures


def read_os_release(host: Host) -> dict[str, str]:
    values: dict[str, str] = {}
    text = host.read_text("/etc/os-release") or host.read_text("/usr/lib/os-release") or ""
    for line in text.splitlines():
        key, separator, raw = line.strip().partition("=")
        if not separator or key.startswith("#"):
            continue
        try:
            parts = shlex.split(raw)
        except ValueError:
            continue
        values[key] = parts[0] if parts else ""
    return values


def _image_name(host: Host) -> str | None:
    """Name the board image, since vendor and Armbian images behave differently from Debian."""
    if host.exists("/etc/armbian-release"):
        return "Armbian"
    if host.exists("/etc/orangepi-release"):
        return "Orange Pi vendor image"
    return None


def read_operating_system(host: Host) -> OperatingSystem:
    release = read_os_release(host)
    kernel = host.read_text("/proc/sys/kernel/osrelease")
    return OperatingSystem(
        name=release.get("PRETTY_NAME") or release.get("NAME") or "Unknown Linux",
        id=release.get("ID") or None,
        version_id=release.get("VERSION_ID") or None,
        codename=release.get("VERSION_CODENAME") or None,
        kernel=kernel.strip() if kernel else None,
        image=_image_name(host),
    )


def read_hostname(host: Host) -> str | None:
    text = host.read_text("/proc/sys/kernel/hostname") or host.read_text("/etc/hostname")
    return text.strip() or None if text else None


def read_hardware_model(host: Host) -> str | None:
    """Board name from the device tree (ARM boards) or DMI tables (PCs)."""
    for source in ("/proc/device-tree/model", "/sys/class/dmi/id/product_name"):
        text = host.read_text(source)
        if text and (model := text.replace("\x00", "").strip()):
            return model
    return None


def _cpu_times(host: Host) -> tuple[int, int] | None:
    """Return (idle, total) clock ticks since boot."""
    text = host.read_text("/proc/stat") or ""
    for line in text.splitlines():
        fields = line.split()
        if fields and fields[0] == "cpu":
            try:
                # guest time is already counted inside user time, so stop after "steal".
                ticks = [int(value) for value in fields[1:9]]
            except ValueError:
                return None
            if len(ticks) < 4:
                return None
            idle = ticks[3] + (ticks[4] if len(ticks) > 4 else 0)
            return idle, sum(ticks)
    return None


def read_cpu_percent(host: Host, sample_seconds: float = CPU_SAMPLE_SECONDS) -> float | None:
    before = _cpu_times(host)
    if before is None:
        return None
    host.sleep(sample_seconds)
    after = _cpu_times(host)
    if after is None:
        return None
    total = after[1] - before[1]
    if total <= 0:
        return None
    busy = total - (after[0] - before[0])
    return round(min(max(100 * busy / total, 0.0), 100.0), 1)


def read_cpu_count(host: Host) -> int | None:
    text = host.read_text("/proc/stat") or ""
    names = (line.split(maxsplit=1)[0] for line in text.splitlines() if line.strip())
    count = sum(1 for name in names if name.startswith("cpu") and name[3:].isdigit())
    return count or None


def read_load_average(host: Host) -> list[float] | None:
    try:
        return [
            float(value) for value in (host.read_text("/proc/loadavg") or "").split()[:3]
        ] or None
    except ValueError:
        return None


def read_uptime(host: Host) -> int | None:
    try:
        return int(float((host.read_text("/proc/uptime") or "").split()[0]))
    except (IndexError, ValueError):
        return None


def _percent(part: int, whole: int) -> float:
    return round(100 * part / whole, 1) if whole else 0.0


def read_memory(host: Host) -> Memory | None:
    values: dict[str, int] = {}
    for line in (host.read_text("/proc/meminfo") or "").splitlines():
        key, _, rest = line.partition(":")
        fields = rest.split()
        if fields and fields[0].isdigit():
            values[key] = int(fields[0]) * 1024
    if "MemTotal" not in values or "MemAvailable" not in values:
        return None
    total, available = values["MemTotal"], values["MemAvailable"]
    swap_total = values.get("SwapTotal", 0)
    swap_used = swap_total - values.get("SwapFree", swap_total)
    return Memory(
        total_bytes=total,
        used_bytes=total - available,
        available_bytes=available,
        used_percent=_percent(total - available, total),
        swap_total_bytes=swap_total,
        swap_used_bytes=swap_used,
        swap_used_percent=_percent(swap_used, swap_total),
    )


def read_temperatures(host: Host) -> Temperatures:
    sensors: list[TemperatureSensor] = []
    for zone in host.list_dir("/sys/class/thermal"):
        if not zone.startswith("thermal_zone"):
            continue
        raw = host.read_text(f"/sys/class/thermal/{zone}/temp")
        try:
            value = float((raw or "").strip())
        except ValueError:
            continue
        # The kernel reports thousandths of a degree. Some older Allwinner vendor kernels
        # report whole degrees, and no working board is at 0.2 degrees or below.
        celsius = value if abs(value) < 200 else value / 1000
        if not -40 <= celsius <= 150:
            continue
        name = (host.read_text(f"/sys/class/thermal/{zone}/type") or zone).strip()
        sensors.append(TemperatureSensor(name=name, celsius=round(celsius, 1)))
    return Temperatures(cpu_celsius=_cpu_temperature(sensors), sensors=sensors)


def _cpu_temperature(sensors: list[TemperatureSensor]) -> float | None:
    for marker in ("cpu", "x86_pkg", "soc"):
        matches = [sensor.celsius for sensor in sensors if marker in sensor.name.lower()]
        if matches:
            return max(matches)
    return None


def read_system(host: Host) -> SystemInfo:
    return SystemInfo(
        hostname=read_hostname(host),
        hardware=read_hardware_model(host),
        architecture=host.machine(),
        os=read_operating_system(host),
        cpu_count=read_cpu_count(host),
        cpu_percent=read_cpu_percent(host),
        load_average=read_load_average(host),
        uptime_seconds=read_uptime(host),
        memory=read_memory(host),
        temperature=read_temperatures(host),
    )

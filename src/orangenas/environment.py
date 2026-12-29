"""Is this machine a good fit for the toolkit, and for OpenMediaVault?

The release tables below were checked against the official pages on 2026-12-29:

* https://docs.openmediavault.org/en/stable/releases.html
* https://docs.openmediavault.org/en/stable/prerequisites.html
* https://www.debian.org/releases/

See docs/compatibility.md when updating them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from orangenas.host import Host
from orangenas.system import (
    OperatingSystem,
    read_hardware_model,
    read_memory,
    read_operating_system,
)

OK, WARNING, FAILED = "ok", "warning", "failed"

MIB = 1024 * 1024
MINIMUM_PYTHON = (3, 11)
MINIMUM_FREE_BYTES = 50 * MIB
COMFORTABLE_FREE_BYTES = 1024 * MIB
# OpenMediaVault asks for 1 GiB. The kernel keeps some for itself, so a 1 GiB board shows less.
OMV_MINIMUM_MEMORY_BYTES = 900 * MIB


@dataclass(frozen=True)
class DebianRelease:
    codename: str
    omv_major: int
    note: str | None = None


DEBIAN_RELEASES = {
    "13": DebianRelease("trixie", 8),
    "12": DebianRelease(
        "bookworm",
        7,
        "Debian 12 has long-term security support until 2028-06-30, but its OpenMediaVault "
        "release (7) reached end of life in June 2026",
    ),
    "11": DebianRelease(
        "bullseye", 6, "Debian 11 stopped receiving security updates on 2026-08-31"
    ),
}
OMV_ARCHITECTURES = ("arm64", "amd64")

# command -> (Debian package, why it is wanted, needed for core features)
TOOLS = {
    "lsblk": ("util-linux", "lists disks and filesystems", True),
    "ip": ("iproute2", "reads network addresses", True),
    "systemctl": ("systemd", "reads service status", True),
    "smartctl": ("smartmontools", "reads disk health", False),
    "rsync": ("rsync", "copies files for backups", False),
}


@dataclass(frozen=True)
class Check:
    name: str
    level: str
    detail: str
    advice: str | None = None


@dataclass(frozen=True)
class EnvironmentReport:
    checks: list[Check] = field(default_factory=list)

    @property
    def level(self) -> str:
        levels = {check.level for check in self.checks}
        return next((level for level in (FAILED, WARNING) if level in levels), OK)


def _package_version(host: Host, package: str) -> str | None:
    result = host.run(
        ["dpkg-query", "--show", "--showformat=${db:Status-Status} ${Version}", package]
    )
    status, _, version = result.stdout.strip().partition(" ")
    return version if result.ok and status == "installed" else None


def _debian_architecture(host: Host) -> str | None:
    result = host.run(["dpkg", "--print-architecture"])
    return result.stdout.strip() or None if result.ok else None


def _check_os(system: OperatingSystem) -> Check:
    name = system.name + (f" ({system.image})" if system.image else "")
    if system.id != "debian":
        return Check(
            "Operating system",
            WARNING,
            name,
            "Only Debian is supported. Monitoring may still work here, but it is untested.",
        )
    release = DEBIAN_RELEASES.get(system.version_id or "")
    if release is None:
        return Check(
            "Operating system", WARNING, name, "This Debian release has not been checked yet."
        )
    return Check("Operating system", WARNING if release.note else OK, name, release.note)


def _check_architecture(machine: str, packages: str | None) -> Check:
    if packages is None:
        return Check(
            "Architecture", WARNING, machine, "The Debian package architecture could not be read."
        )
    detail = f"{machine}, {packages} packages"
    if packages in OMV_ARCHITECTURES:
        return Check("Architecture", OK, detail)
    if machine in ("aarch64", "x86_64"):
        advice = (
            "The kernel is 64-bit but the installed system is 32-bit. OpenMediaVault 8 needs "
            "a 64-bit image."
        )
    else:
        advice = "OpenMediaVault 8 supports only 64-bit ARM and 64-bit x86."
    return Check("Architecture", WARNING, detail, advice)


def _check_memory(host: Host) -> Check:
    memory = read_memory(host)
    if memory is None:
        return Check("Memory", WARNING, "unknown", "Memory information could not be read.")
    detail = f"{memory.total_bytes / MIB:.0f} MiB"
    if memory.total_bytes < OMV_MINIMUM_MEMORY_BYTES:
        return Check(
            "Memory",
            WARNING,
            detail,
            "OpenMediaVault needs at least 1 GiB. This toolkit itself needs far less.",
        )
    return Check("Memory", OK, detail)


def _check_disk_space(host: Host) -> Check:
    usage = host.usage("/")
    if usage is None:
        return Check("System disk", WARNING, "unknown", "Free space on / could not be read.")
    detail = f"{usage.available_bytes // MIB} MiB free"
    if usage.available_bytes < MINIMUM_FREE_BYTES:
        return Check("System disk", FAILED, detail, "Free some space before installing anything.")
    if usage.available_bytes < COMFORTABLE_FREE_BYTES:
        return Check(
            "System disk", WARNING, detail, "System updates may fail with so little space."
        )
    return Check("System disk", OK, detail)


def _check_python(version: tuple[int, int, int]) -> Check:
    detail = ".".join(str(part) for part in version)
    if version < MINIMUM_PYTHON:
        return Check("Python", FAILED, detail, "Python 3.11 or newer is required (Debian 12+).")
    return Check("Python", OK, detail)


def _check_systemd(host: Host) -> Check:
    if host.exists("/run/systemd/system"):
        return Check("Service manager", OK, "systemd")
    return Check(
        "Service manager", WARNING, "systemd is not running", "Service status is unavailable."
    )


def _check_tools(host: Host) -> list[Check]:
    checks = []
    for command, (package, purpose, required) in TOOLS.items():
        if host.which(command):
            checks.append(Check(f"Tool: {command}", OK, purpose))
        else:
            level = FAILED if required else WARNING
            advice = f"Install it with: sudo apt install {package}"
            checks.append(Check(f"Tool: {command}", level, f"missing ({purpose})", advice))
    return checks


def _check_openmediavault(host: Host, system: OperatingSystem) -> Check:
    release = DEBIAN_RELEASES.get(system.version_id or "") if system.id == "debian" else None
    version = _package_version(host, "openmediavault")
    if version is None:
        if release is None:
            detail = "not installed; no release matches this system"
        else:
            detail = f"not installed; release {release.omv_major} matches this system"
        return Check("OpenMediaVault", OK, detail)
    major = re.match(r"(?:\d+:)?(\d+)", version)
    if release and major and int(major[1]) != release.omv_major:
        return Check(
            "OpenMediaVault",
            WARNING,
            version,
            f"Release {release.omv_major} is the one built for Debian {system.version_id}. "
            "A mismatch usually means an upgrade did not finish.",
        )
    return Check("OpenMediaVault", OK, version)


def check_environment(host: Host) -> EnvironmentReport:
    system = read_operating_system(host)
    return EnvironmentReport(
        [
            Check("Hardware", OK, read_hardware_model(host) or "not identified"),
            _check_os(system),
            _check_architecture(host.machine(), _debian_architecture(host)),
            _check_memory(host),
            _check_disk_space(host),
            _check_python(host.python_version()),
            _check_systemd(host),
            *_check_tools(host),
            _check_openmediavault(host, system),
        ]
    )

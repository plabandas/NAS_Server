"""Disks, filesystems and SMART health. Nothing in this module writes to a device."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from orangenas.host import Host

LSBLK_COLUMNS = "NAME,PATH,TYPE,SIZE,FSTYPE,UUID,LABEL,MODEL,TRAN,ROTA,RM,MOUNTPOINTS"

# Compressed-RAM devices and eMMC boot areas look like disks to lsblk but hold no user storage.
_NOT_STORAGE = re.compile(r"^(zram|ram|loop|fd)\d+$|^mmcblk\d+boot\d+$")
# Signatures that lsblk reports as a "filesystem" but which are never mounted directly.
_NOT_MOUNTABLE = {"swap", "LVM2_member", "linux_raid_member", "crypto_LUKS", "zfs_member"}
_OCTAL_ESCAPE = re.compile(r"\\([0-7]{3})")

# ATA attributes that count sectors the drive could not read or had to replace.
_BAD_SECTOR_ATTRIBUTES = {5: "reallocated", 197: "pending", 198: "uncorrectable"}


@dataclass(frozen=True)
class Mount:
    """One line of the kernel's mount table. ``device`` is its major:minor number."""

    mountpoint: str
    type: str
    device: str
    read_only: bool


@dataclass(frozen=True)
class SmartHealth:
    """``status`` is passed, failed, standby or unavailable; ``reason`` explains the last two."""

    status: str
    reason: str | None = None
    temperature_celsius: int | None = None
    power_on_hours: int | None = None
    bad_sectors: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Filesystem:
    device: str
    type: str | None
    label: str | None
    uuid: str | None
    size_bytes: int | None
    mountpoint: str | None
    read_only: bool | None
    total_bytes: int | None
    used_bytes: int | None
    available_bytes: int | None
    used_percent: float | None


@dataclass(frozen=True)
class Disk:
    device: str
    model: str | None
    transport: str | None
    size_bytes: int | None
    kind: str
    smart: SmartHealth | None
    filesystems: list[Filesystem]


@dataclass(frozen=True)
class StorageInfo:
    disks: list[Disk]
    error: str | None = None

    def filesystems(self) -> list[Filesystem]:
        """All filesystems once each; a RAID volume is listed under every member disk."""
        unique = {fs.device: fs for disk in self.disks for fs in disk.filesystems}
        return list(unique.values())


def _decode_path(text: str) -> str:
    """Undo the kernel's escaping of spaces in the mount table."""
    return _OCTAL_ESCAPE.sub(lambda match: chr(int(match[1], 8)), text)


def read_mounts(host: Host) -> dict[str, Mount]:
    """Map each mountpoint to what is mounted there now.

    A filesystem counts as read-only only if the filesystem itself is. A systemd service with
    ProtectSystem sees every folder as read-only, and that must not raise an alarm.
    """
    mounts: dict[str, Mount] = {}
    for line in (host.read_text("/proc/self/mountinfo") or "").splitlines():
        before, separator, after = line.partition(" - ")
        left, right = before.split(" "), after.split(" ")
        if separator and len(left) >= 6 and len(right) >= 3:
            mountpoint = _decode_path(left[4])
            # A later line hides an earlier one with the same mountpoint.
            mounts[mountpoint] = Mount(
                mountpoint=mountpoint,
                type=right[0],
                device=left[2],
                read_only="ro" in right[2].split(","),
            )
    return mounts


def _integer(value: Any) -> int | None:
    # lsblk prints numbers as strings in older releases.
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _flag(value: Any) -> bool:
    return value in (True, 1, "1")


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _walk(device: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield device
    for child in device.get("children") or []:
        yield from _walk(child)


def _filesystem(host: Host, device: dict[str, Any], mounts: dict[str, Mount]) -> Filesystem:
    mountpoints = [
        point
        for point in device.get("mountpoints") or []
        if isinstance(point, str) and point.startswith("/")
    ]
    # Bind mounts add extra entries; the shortest path is the real mount.
    mountpoint = min(mountpoints, key=len) if mountpoints else None
    usage = host.usage(mountpoint) if mountpoint else None
    mount = mounts.get(mountpoint) if mountpoint else None
    return Filesystem(
        device=str(device.get("path") or device.get("name")),
        type=_text(device.get("fstype")),
        label=_text(device.get("label")),
        uuid=_text(device.get("uuid")),
        size_bytes=_integer(device.get("size")),
        mountpoint=mountpoint,
        read_only=mount.read_only if mount else None,
        total_bytes=usage.total_bytes if usage else None,
        used_bytes=usage.used_bytes if usage else None,
        available_bytes=usage.available_bytes if usage else None,
        used_percent=usage.used_percent if usage else None,
    )


def _disk_kind(device: dict[str, Any]) -> str:
    if str(device.get("name", "")).startswith("mmcblk"):
        return "SD/eMMC"
    if not _flag(device.get("rota")):
        return "SSD/flash"
    # Many USB enclosures describe every drive as rotating, including SSDs.
    return "USB disk" if device.get("tran") == "usb" else "HDD"


def read_smart(host: Host, device: str, device_type: str = "auto") -> SmartHealth:
    """Ask smartctl for a drive's own health verdict without waking a sleeping disk."""
    if device.startswith("/dev/mmcblk"):
        return SmartHealth("unavailable", "SD and eMMC cards do not support SMART")
    result = host.run(
        [
            "smartctl",
            "--json",
            "--info",
            "--health",
            "--attributes",
            "--nocheck=standby",
            f"--device={device_type}",
            device,
        ]
    )
    if result.failure:
        return SmartHealth("unavailable", result.failure)
    try:
        report = json.loads(result.stdout)
        control = report.get("smartctl", {})
        messages = " ".join(str(item.get("string", "")) for item in control.get("messages", []))
    except (AttributeError, ValueError):
        return SmartHealth("unavailable", "smartctl returned output that could not be read")

    passed = (report.get("smart_status") or {}).get("passed")
    if passed is None:
        return _smart_not_read(messages)
    return SmartHealth(
        status="passed" if passed else "failed",
        reason=None if passed else "the drive reports that it is failing",
        temperature_celsius=_integer((report.get("temperature") or {}).get("current")),
        power_on_hours=_integer((report.get("power_on_time") or {}).get("hours")),
        bad_sectors=_bad_sectors(report),
    )


def _smart_not_read(messages: str) -> SmartHealth:
    lowered = messages.lower()
    if "standby" in lowered or "sleep" in lowered:
        return SmartHealth("standby", "the disk is asleep and was not woken")
    if "permission denied" in lowered:
        return SmartHealth("unavailable", "reading SMART data needs root; run with sudo")
    if "unknown usb bridge" in lowered or "please specify device type" in lowered:
        return SmartHealth(
            "unavailable",
            "smartctl does not recognise this USB enclosure; "
            'try smart_device_type = "sat" in the [storage] section of the configuration',
        )
    return SmartHealth("unavailable", "the drive or its enclosure does not report SMART data")


def _bad_sectors(report: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for attribute in (report.get("ata_smart_attributes") or {}).get("table") or []:
        name = _BAD_SECTOR_ATTRIBUTES.get(attribute.get("id"))
        value = _integer((attribute.get("raw") or {}).get("value"))
        if name and value:
            counts[name] = value
    return counts


def read_storage(
    host: Host, *, smart: bool = False, smart_device_type: str = "auto"
) -> StorageInfo:
    result = host.run(["lsblk", "--json", "--bytes", "--output", LSBLK_COLUMNS])
    if not result.ok:
        reason = result.failure or result.stderr.strip() or "lsblk failed"
        return StorageInfo([], f"Disks could not be listed: {reason}")
    try:
        devices = json.loads(result.stdout)["blockdevices"]
    except (KeyError, TypeError, ValueError):
        return StorageInfo([], "Disks could not be listed: lsblk output could not be read")

    mounts = read_mounts(host)
    disks: list[Disk] = []
    for device in devices:
        if device.get("type") != "disk" or _NOT_STORAGE.match(str(device.get("name", ""))):
            continue
        path = str(device.get("path") or f"/dev/{device.get('name')}")
        filesystems = [
            _filesystem(host, node, mounts)
            for node in _walk(device)
            if node.get("fstype") and node["fstype"] not in _NOT_MOUNTABLE
        ]
        disks.append(
            Disk(
                device=path,
                model=_text(device.get("model")),
                transport=_text(device.get("tran")),
                size_bytes=_integer(device.get("size")),
                kind=_disk_kind(device),
                smart=read_smart(host, path, smart_device_type) if smart else None,
                filesystems=filesystems,
            )
        )
    return StorageInfo(disks)

"""A read-only look at the drives after a crash or reinstallation.

This module never mounts, repairs, formats or partitions anything. It says what is there and
which step of docs/recovery.md comes next.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterator
from dataclasses import dataclass, field

from orangenas.environment import OK, WARNING, Check
from orangenas.host import Host
from orangenas.storage import Disk, Filesystem, read_storage

OMV_CONFIG = "/etc/openmediavault/config.xml"
_UUID_SOURCE = re.compile(r"(?:UUID=|/dev/disk/by-uuid/)\"?([0-9A-Za-z-]+)")
_SMALL_FILESYSTEM_BYTES = 1024**3


@dataclass(frozen=True)
class SharedFolder:
    name: str
    path: str
    exists: bool


@dataclass(frozen=True)
class RecoveryReport:
    level: str
    checks: list[Check]
    shared_folders: list[SharedFolder] = field(default_factory=list)
    not_checked: list[str] = field(default_factory=list)


def _fstab(host: Host) -> dict[str, str]:
    """Map the UUIDs in /etc/fstab to the folders where they should be mounted."""
    entries = {}
    for line in (host.read_text("/etc/fstab") or "").splitlines():
        fields = line.split()
        if len(fields) >= 3 and not line.lstrip().startswith("#") and fields[2] != "swap":
            match = _UUID_SOURCE.match(fields[0])
            if match and fields[1].startswith("/"):
                entries[match[1].lower()] = fields[1]
    return entries


def _filesystem_check(disk: Disk, filesystem: Filesystem, fstab: dict[str, str]) -> Check:
    uuid = (filesystem.uuid or "").lower()
    name = f"{filesystem.device} on {disk.model or disk.device}"
    detail = f"{filesystem.type}, UUID {filesystem.uuid or 'unknown'}"
    if filesystem.mountpoint:
        return Check(name, OK, f"{detail}, mounted at {filesystem.mountpoint}")
    if uuid in fstab:
        return Check(
            name,
            WARNING,
            f"{detail}, should be mounted at {fstab[uuid]} but is not",
            f"See why with: systemctl status '{fstab[uuid]}'. Do not format it.",
        )
    if (filesystem.size_bytes or 0) < _SMALL_FILESYSTEM_BYTES:
        return Check(name, OK, f"{detail}, small and not mounted; probably used for starting up")
    return Check(
        name,
        WARNING,
        f"{detail}, existing filesystem, not mounted",
        "It probably holds files. Check them read-only first (step 4 of docs/recovery.md), then "
        "mount it in OpenMediaVault under Storage > File Systems. Do not choose Wipe or Create.",
    )


def _disk_checks(disks: list[Disk], fstab: dict[str, str]) -> Iterator[Check]:
    for disk in disks:
        for filesystem in disk.filesystems:
            yield _filesystem_check(disk, filesystem, fstab)
        if not disk.filesystems:
            if not disk.size_bytes:
                yield Check(
                    disk.device, WARNING, "reports no size", "The drive or card is not readable."
                )
                continue
            yield Check(
                f"{disk.device} ({disk.model or 'unknown model'})",
                WARNING,
                "no filesystem was recognised",
                "This is normal for a new drive. If it should hold files, stop: do not "
                "initialize or format it. Try another cable or enclosure first.",
            )
    found = {(filesystem.uuid or "").lower() for disk in disks for filesystem in disk.filesystems}
    for uuid, mountpoint in fstab.items():
        if uuid not in found:
            yield Check(
                mountpoint,
                WARNING,
                f"its drive (UUID {uuid}) is not connected",
                "Check the cable, the enclosure and the power supply.",
            )


def _text(element: ElementTree.Element, tag: str) -> str:
    return (element.findtext(tag) or "").strip()


def _shared_folders(host: Host) -> tuple[list[SharedFolder], str | None]:
    text = host.read_text(OMV_CONFIG)
    if text is None:
        if host.exists("/etc/openmediavault"):
            return [], "OpenMediaVault's shared folders: run with sudo to read its settings"
        return [], None
    try:
        # This is the system's own file, readable only by root, not data from elsewhere.
        root = ElementTree.fromstring(text)  # noqa: S314
    except ElementTree.ParseError:
        return [], f"OpenMediaVault's shared folders: {OMV_CONFIG} is damaged"
    mounts = {
        _text(entry, "uuid"): _text(entry, "dir")
        for entry in root.iterfind("./system/fstab/mntent")
    }
    folders = []
    for share in root.iterfind("./system/shares/sharedfolder"):
        base = mounts.get(_text(share, "mntentref"), "")
        if base:
            path = f"{base}/{_text(share, 'reldirpath').strip('/')}".rstrip("/")
            folders.append(SharedFolder(_text(share, "name"), path, host.exists(path)))
    return folders, None


def assess_recovery(host: Host) -> RecoveryReport:
    storage = read_storage(host)
    checks: list[Check] = []
    not_checked: list[str] = []
    if storage.error:
        not_checked.append(storage.error)
    else:
        checks += _disk_checks(storage.disks, _fstab(host))
    folders, reason = _shared_folders(host)
    if reason:
        not_checked.append(reason)
    checks += [
        Check(
            f"Shared folder {folder.name}",
            WARNING,
            f"{folder.path} is missing",
            "Mount its drive first. If the drive is mounted, check the folder's relative path in "
            "OpenMediaVault.",
        )
        for folder in folders
        if not folder.exists
    ]
    level = WARNING if any(check.level != OK for check in checks) else OK
    if level == OK and storage.error:
        level = "unknown"
    return RecoveryReport(level, checks, folders, not_checked)

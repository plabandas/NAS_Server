"""State of the systemd services a NAS depends on."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from orangenas.host import Host

# Short name -> (label, systemd unit)
KNOWN_SERVICES: dict[str, tuple[str, str]] = {
    "openmediavault": ("OpenMediaVault", "openmediavault-engined.service"),
    "web": ("Web interface (nginx)", "nginx.service"),
    "smb": ("SMB file sharing", "smbd.service"),
    "ssh": ("SSH", "ssh.service"),
    "tailscale": ("Tailscale", "tailscaled.service"),
    "ftp": ("FTP (legacy)", "proftpd.service"),
}
_SSH_SOCKET = "ssh.socket"
_PROPERTIES = "LoadState,ActiveState,SubState,UnitFileState"


@dataclass(frozen=True)
class Service:
    """``state`` is one of running, stopped, failed, starting, stopping, masked,
    not-installed or unknown.
    """

    key: str
    label: str
    unit: str
    state: str
    starts_at_boot: bool | None


@dataclass(frozen=True)
class ServicesInfo:
    services: list[Service]
    error: str | None = None


def _parse_blocks(output: str) -> list[dict[str, str]]:
    blocks = []
    for block in output.strip().split("\n\n"):
        pairs = (line.partition("=") for line in block.splitlines())
        blocks.append({key: value for key, separator, value in pairs if separator})
    return blocks


def _state(properties: dict[str, str]) -> str:
    if properties.get("LoadState") == "not-found":
        return "not-installed"
    if properties.get("LoadState") == "masked":
        return "masked"
    return {
        "active": "running",
        "reloading": "running",
        "inactive": "stopped",
        "failed": "failed",
        "activating": "starting",
        "deactivating": "stopping",
    }.get(properties.get("ActiveState", ""), "unknown")


def _starts_at_boot(properties: dict[str, str]) -> bool | None:
    state = properties.get("UnitFileState", "")
    if state in ("enabled", "enabled-runtime"):
        return True
    return False if state in ("disabled", "masked") else None


def read_services(host: Host, extra_units: Sequence[str] = ()) -> ServicesInfo:
    entries = [(key, label, unit) for key, (label, unit) in KNOWN_SERVICES.items()]
    entries += [(unit, unit, unit) for unit in extra_units]
    units = [unit for _, _, unit in entries]
    result = host.run(["systemctl", "show", f"--property={_PROPERTIES}", *units, _SSH_SOCKET])
    if not result.ok:
        reason = result.failure or result.stderr.strip() or "systemctl failed"
        return ServicesInfo([], f"Services could not be read: {reason}")
    blocks = _parse_blocks(result.stdout)
    if len(blocks) != len(units) + 1:
        return ServicesInfo([], "Services could not be read: unexpected output from systemctl")

    ssh_socket = blocks[-1]
    services = []
    for (key, label, unit), properties in zip(entries, blocks[:-1], strict=True):
        state, at_boot = _state(properties), _starts_at_boot(properties)
        # With socket activation the service is idle until someone connects.
        if key == "ssh" and state == "stopped" and _state(ssh_socket) == "running":
            state, at_boot = "running", _starts_at_boot(ssh_socket)
        services.append(Service(key, label, unit, state, at_boot))
    return ServicesInfo(services)

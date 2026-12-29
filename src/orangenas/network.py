"""Network interfaces and addresses. Everything here is read locally; nothing is sent."""

from __future__ import annotations

import ipaddress
import json
from dataclasses import dataclass, field

from orangenas.host import Host

# Tailscale gives every device an address from the carrier-grade NAT range. It works only
# inside your own tailnet and is not a public address.
_SHARED_RANGE = ipaddress.ip_network("100.64.0.0/10")
_TAILSCALE_IPV6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")


@dataclass(frozen=True)
class Address:
    address: str
    prefix_length: int
    scope: str


@dataclass(frozen=True)
class Interface:
    name: str
    state: str
    mac: str | None
    speed_mbps: int | None
    physical: bool
    addresses: list[Address] = field(default_factory=list)


@dataclass(frozen=True)
class NetworkInfo:
    interfaces: list[Interface]
    gateway: str | None
    error: str | None = None


def classify_address(address: str, interface: str = "") -> str:
    """Say where an address can be reached from: tailscale, private, link-local, public..."""
    ip = ipaddress.ip_address(address)
    if ip in _TAILSCALE_IPV6 or (ip in _SHARED_RANGE and interface.startswith("tailscale")):
        return "tailscale"
    if ip in _SHARED_RANGE:
        return "carrier-nat"
    if ip.is_loopback:
        return "loopback"
    if ip.is_link_local:
        return "link-local"
    return "public" if ip.is_global else "private"


def _speed(host: Host, name: str) -> int | None:
    text = host.read_text(f"/sys/class/net/{name}/speed")
    try:
        speed = int((text or "").strip())
    except ValueError:
        return None
    return speed if speed > 0 else None  # drivers report -1 when there is no link


def _addresses(host: Host) -> tuple[dict[str, list[Address]], str | None]:
    result = host.run(["ip", "-json", "address", "show"])
    if not result.ok:
        return {}, f"Addresses could not be read: {result.failure or result.stderr.strip()}"
    found: dict[str, list[Address]] = {}
    try:
        for entry in json.loads(result.stdout or "[]"):
            name = entry.get("ifname")
            if not name:
                continue  # some iproute2 versions emit empty objects
            found[name] = [
                Address(
                    address=item["local"],
                    prefix_length=item["prefixlen"],
                    scope=classify_address(item["local"], name),
                )
                for item in entry.get("addr_info", [])
                if "local" in item
            ]
    except (AttributeError, KeyError, TypeError, ValueError):
        return {}, "Addresses could not be read: unexpected output from ip"
    return found, None


def _gateway(host: Host) -> str | None:
    result = host.run(["ip", "-json", "route", "show", "default"])
    if not result.ok:
        return None
    try:
        routes = json.loads(result.stdout or "[]")
        return next((route["gateway"] for route in routes if route.get("gateway")), None)
    except (AttributeError, TypeError, ValueError):
        return None


def read_network(host: Host) -> NetworkInfo:
    addresses, error = _addresses(host)
    interfaces: list[Interface] = []
    for name in host.list_dir("/sys/class/net"):
        base = f"/sys/class/net/{name}"
        if name == "lo" or not host.exists(f"{base}/operstate"):
            continue
        physical = host.exists(f"{base}/device")
        if not physical and not addresses.get(name):
            continue  # unused bridges, tunnels and container links are only noise
        mac = (host.read_text(f"{base}/address") or "").strip() if physical else ""
        interfaces.append(
            Interface(
                name=name,
                state=(host.read_text(f"{base}/operstate") or "unknown").strip(),
                mac=mac or None,
                speed_mbps=_speed(host, name),
                physical=physical,
                addresses=addresses.get(name, []),
            )
        )
    interfaces.sort(key=lambda interface: (not interface.physical, interface.name))
    return NetworkInfo(interfaces=interfaces, gateway=_gateway(host), error=error)

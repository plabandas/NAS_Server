from __future__ import annotations

import pytest

from conftest import result
from orangenas.host import CommandResult
from orangenas.network import classify_address, read_network
from orangenas.services import read_services


@pytest.mark.parametrize(
    ("address", "interface", "scope"),
    [
        ("192.168.0.226", "eth0", "private"),
        ("10.0.0.5", "eth0", "private"),
        ("100.64.1.2", "tailscale0", "tailscale"),
        ("100.127.255.255", "tailscale0", "tailscale"),
        ("100.128.0.1", "tailscale0", "public"),
        ("100.64.1.2", "eth0", "carrier-nat"),
        ("fd7a:115c:a1e0::1", "tailscale0", "tailscale"),
        ("fe80::1", "eth0", "link-local"),
        ("169.254.3.4", "eth0", "link-local"),
        ("8.8.8.8", "eth0", "public"),
    ],
)
def test_addresses_are_classified(address, interface, scope):
    assert classify_address(address, interface) == scope


def test_reads_interfaces(nas):
    network = read_network(nas)
    ethernet, tailscale = network.interfaces
    assert (ethernet.name, ethernet.state, ethernet.speed_mbps) == ("eth0", "up", 1000)
    assert ethernet.mac == "02:00:00:00:00:01"
    assert ethernet.addresses[0].address == "192.168.0.226"
    assert tailscale.addresses[0].scope == "tailscale"
    assert tailscale.mac is None
    assert network.gateway == "192.168.0.1"


@pytest.mark.parametrize("speed", ["-1", "", "unknown"])
def test_unknown_link_speed(nas, speed):
    nas.write("/sys/class/net/eth0/speed", speed)
    assert read_network(nas).interfaces[0].speed_mbps is None


def test_unused_virtual_interfaces_are_hidden(nas):
    nas.write("/sys/class/net/docker0/operstate", "down\n")
    assert "docker0" not in [interface.name for interface in read_network(nas).interfaces]


@pytest.mark.parametrize("answer", [None, result("broken"), CommandResult(1, "", "bad option")])
def test_address_errors_still_leave_the_link_state(nas, answer):
    if answer is None:
        del nas.commands["ip"]
    else:
        nas.commands["ip"] = answer
    network = read_network(nas)
    assert "could not be read" in network.error
    assert [interface.name for interface in network.interfaces] == ["eth0"]
    assert network.gateway is None


def states(info):
    return {service.key: service.state for service in info.services}


def test_reads_service_states(nas):
    nas.service_states["smbd.service"] = ("loaded", "failed", "enabled")
    nas.service_states["nginx.service"] = ("masked", "inactive", "masked")
    assert states(read_services(nas)) == {
        "openmediavault": "running",
        "web": "masked",
        "smb": "failed",
        "ssh": "running",
        "tailscale": "running",
        "ftp": "not-installed",
    }


def test_socket_activated_ssh_counts_as_running(nas):
    nas.service_states["ssh.service"] = ("loaded", "inactive", "disabled")
    nas.service_states["ssh.socket"] = ("loaded", "active", "enabled")
    ssh = next(service for service in read_services(nas).services if service.key == "ssh")
    assert (ssh.state, ssh.starts_at_boot) == ("running", True)


def test_extra_units_are_included(nas):
    nas.service_states["docker.service"] = ("loaded", "active", "enabled")
    assert states(read_services(nas, ["docker.service"]))["docker.service"] == "running"


@pytest.mark.parametrize(
    "answer", [None, CommandResult(1, "", "System has not been booted with systemd"), result("")]
)
def test_missing_systemd_is_explained(nas, answer):
    if answer is None:
        del nas.commands["systemctl"]
    else:
        nas.commands["systemctl"] = answer
    info = read_services(nas)
    assert info.services == []
    assert "could not be read" in info.error

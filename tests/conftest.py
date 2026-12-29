"""Test doubles: a directory of sample system files standing in for a real NAS.

The sample values are invented for testing. They are shaped like the output of the real
tools on Debian 12, but they are not measurements from any physical board.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from orangenas import config, dashboard, notifications, state
from orangenas.host import CommandResult, FilesystemUsage, Host

GIB = 1024**3
DATA_MOUNT = "/srv/dev-disk-by-uuid-0a1b2c3d-1111-2222-3333-444455556666"

STAT_BEFORE = "cpu  1000 0 500 8000 500 0 0 0 0 0\ncpu0 250 0 125 2000 125 0 0 0 0 0\n" + "".join(
    f"cpu{n} 250 0 125 2000 125 0 0 0 0 0\n" for n in (1, 2, 3)
)
STAT_AFTER = STAT_BEFORE.replace("cpu  1000 0 500 8000 500", "cpu  1040 0 510 8140 510")

LSBLK = {
    "blockdevices": [
        {
            "name": "sda",
            "path": "/dev/sda",
            "type": "disk",
            "size": 120034123776,
            "fstype": None,
            "uuid": None,
            "label": None,
            "model": "Sample SSD 120GB ",
            "tran": "usb",
            "rota": False,
            "rm": False,
            "mountpoints": [None],
            "children": [
                {
                    "name": "sda1",
                    "path": "/dev/sda1",
                    "type": "part",
                    "size": 120033075200,
                    "fstype": "ext4",
                    "uuid": "0a1b2c3d-1111-2222-3333-444455556666",
                    "label": None,
                    "model": None,
                    "tran": None,
                    "rota": False,
                    "rm": False,
                    "mountpoints": [f"{DATA_MOUNT}/bind", DATA_MOUNT],
                }
            ],
        },
        {
            "name": "mmcblk0",
            "path": "/dev/mmcblk0",
            "type": "disk",
            "size": 31914983424,
            "fstype": None,
            "uuid": None,
            "label": None,
            "model": None,
            "tran": None,
            "rota": False,
            "rm": False,
            "mountpoints": [None],
            "children": [
                {
                    "name": "mmcblk0p1",
                    "path": "/dev/mmcblk0p1",
                    "type": "part",
                    "size": 31600000000,
                    "fstype": "ext4",
                    "uuid": "aaaa1111-0000-0000-0000-000000000001",
                    "label": "opi_root",
                    "model": None,
                    "tran": None,
                    "rota": False,
                    "rm": False,
                    "mountpoints": ["/"],
                }
            ],
        },
        {
            "name": "zram0",
            "path": "/dev/zram0",
            "type": "disk",
            "size": 516000000,
            "fstype": "swap",
            "mountpoints": ["[SWAP]"],
        },
    ]
}

SMART_PASSED = {
    "smartctl": {"exit_status": 0},
    "smart_status": {"passed": True},
    "temperature": {"current": 36},
    "power_on_time": {"hours": 4210},
    "ata_smart_attributes": {
        "table": [{"id": 5, "name": "Reallocated_Sector_Ct", "raw": {"value": 0}}]
    },
}

IP_ADDRESSES = [
    {"ifname": "lo", "addr_info": [{"local": "127.0.0.1", "prefixlen": 8}]},
    {
        "ifname": "eth0",
        "addr_info": [
            {"local": "192.168.0.226", "prefixlen": 24},
            {"local": "fe80::1", "prefixlen": 64},
        ],
    },
    {"ifname": "tailscale0", "addr_info": [{"local": "100.64.1.2", "prefixlen": 32}]},
]

SERVICE_STATES = {
    "openmediavault-engined.service": ("loaded", "active", "enabled"),
    "nginx.service": ("loaded", "active", "enabled"),
    "smbd.service": ("loaded", "active", "enabled"),
    "ssh.service": ("loaded", "active", "enabled"),
    "tailscaled.service": ("loaded", "active", "enabled"),
    "proftpd.service": ("not-found", "inactive", ""),
    "ssh.socket": ("loaded", "inactive", "disabled"),
}


def mount_table(*mounts: tuple[str, str, str, str]) -> str:
    """Lines of /proc/self/mountinfo from (mountpoint, type, major:minor, filesystem options)."""
    lines = []
    for number, (mountpoint, kind, device, options) in enumerate(mounts, 30):
        escaped = mountpoint.replace("\\", "\\134").replace(" ", "\\040")
        lines.append(
            f"{number} 1 {device} / {escaped} rw,relatime shared:1 - {kind} /dev/x {options}\n"
        )
    return "".join(lines)


ROOT_MOUNT = ("/", "ext4", "179:1", "rw")


def result(data: object, returncode: int = 0) -> CommandResult:
    return CommandResult(returncode, data if isinstance(data, str) else json.dumps(data))


class FakeHost(Host):
    """A Host backed by a temporary directory and canned command results."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.linux = True
        self.machine_name = "aarch64"
        self.python = (3, 11, 2)
        self.time = 1_767_000_000.0
        self.modes: dict[Path, int] = {}
        self.commands: dict[str, CommandResult | Callable[[Sequence[str]], CommandResult]] = {}
        self.usages: dict[str, FilesystemUsage] = {}
        self.calls: list[list[str]] = []
        self.stat_after: str | None = None
        self.service_states = dict(SERVICE_STATES)
        self.lsblk = copy.deepcopy(LSBLK)

    def write(self, absolute: str, text: str) -> None:
        target = self.path(absolute)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode())

    def remove(self, absolute: str) -> None:
        self.path(absolute).unlink()

    def is_linux(self) -> bool:
        return self.linux

    def machine(self) -> str:
        return self.machine_name

    def python_version(self) -> tuple[int, int, int]:
        return self.python

    def now(self) -> float:
        return self.time

    def file_mode(self, path: Path) -> int | None:
        return self.modes.get(path, super().file_mode(path))

    def sleep(self, seconds: float) -> None:
        if self.stat_after is not None:
            self.write("/proc/stat", self.stat_after)

    def usage(self, mountpoint: str) -> FilesystemUsage | None:
        return self.usages.get(mountpoint)

    def which(self, command: str) -> str | None:
        return f"/usr/bin/{command}" if command in self.commands else None

    def run(self, args: Sequence[str], timeout: float | None = 10.0) -> CommandResult:
        self.calls.append(list(args))
        answer = self.commands.get(args[0])
        if answer is None:
            return CommandResult(None, failure=f"{args[0]} is not installed")
        return answer(args) if callable(answer) else answer

    def systemctl(self, args: Sequence[str]) -> CommandResult:
        blocks = []
        for unit in args[3:]:  # after "systemctl show --property=..."
            load, active, enabled = self.service_states.get(unit, ("not-found", "inactive", ""))
            blocks.append(
                f"LoadState={load}\nActiveState={active}\nSubState=x\nUnitFileState={enabled}"
            )
        return CommandResult(0, "\n\n".join(blocks) + "\n")


@pytest.fixture
def nas(tmp_path: Path) -> FakeHost:
    """A healthy 1 GiB ARM board running OpenMediaVault 7 on Debian 12."""
    host = FakeHost(tmp_path / "root")
    host.write(
        "/etc/os-release",
        'PRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\nNAME="Debian GNU/Linux"\n'
        'VERSION_ID="12"\nVERSION_CODENAME=bookworm\nID=debian\n',
    )
    host.write("/etc/orangepi-release", "BOARD=orangepizero2\n")
    host.write("/proc/sys/kernel/hostname", "orangepi\n")
    host.write("/proc/sys/kernel/osrelease", "6.1.31-sample\n")
    host.write("/proc/device-tree/model", "OrangePi Zero2\x00")
    host.write("/proc/stat", STAT_BEFORE)
    host.stat_after = STAT_AFTER
    host.write("/proc/loadavg", "0.42 0.31 0.25 1/180 4242\n")
    host.write("/proc/uptime", "273600.55 1000000.00\n")
    host.write(
        "/proc/meminfo",
        "MemTotal:        1000000 kB\nMemFree:          200000 kB\nMemAvailable:     600000 kB\n"
        "SwapTotal:        500000 kB\nSwapFree:         450000 kB\n",
    )
    host.write("/proc/self/mountinfo", mount_table(ROOT_MOUNT, (DATA_MOUNT, "ext4", "8:1", "rw")))
    host.write("/sys/class/thermal/thermal_zone0/type", "cpu-thermal\n")
    host.write("/sys/class/thermal/thermal_zone0/temp", "54200\n")
    host.write("/sys/class/thermal/thermal_zone1/type", "gpu-thermal\n")
    host.write("/sys/class/thermal/thermal_zone1/temp", "51900\n")
    host.write("/sys/class/net/lo/operstate", "unknown\n")
    host.write("/sys/class/net/eth0/operstate", "up\n")
    host.write("/sys/class/net/eth0/speed", "1000\n")
    host.write("/sys/class/net/eth0/address", "02:00:00:00:00:01\n")
    host.write("/sys/class/net/eth0/device/uevent", "")
    host.write("/sys/class/net/tailscale0/operstate", "unknown\n")
    host.write("/run/systemd/system/.keep", "")
    host.write("/etc/resolv.conf", "nameserver 192.168.0.1\n")
    host.usages = {
        "/": FilesystemUsage(30 * GIB, 6 * GIB, 24 * GIB),
        DATA_MOUNT: FilesystemUsage(110 * GIB, 44 * GIB, 66 * GIB),
    }
    host.commands = {
        "lsblk": lambda args: result(host.lsblk),
        "smartctl": result(SMART_PASSED),
        "ip": lambda args: result(
            IP_ADDRESSES
            if "address" in args
            else [{"dst": "192.168.0.1", "state": ["REACHABLE"]}]
            if "neighbour" in args
            else [{"dst": "default", "gateway": "192.168.0.1"}]
        ),
        "systemctl": host.systemctl,
        "dpkg": result("arm64\n"),
        "dpkg-query": result("installed 7.7.24-7"),
        "rsync": CommandResult(1, "", "the tests must not copy anything here"),
    }
    return host


@pytest.fixture(autouse=True)
def saved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> state.State:
    """An empty state folder, used by every command the test runs."""
    monkeypatch.setenv(state.ENVIRONMENT_VARIABLE, str(tmp_path / "state"))
    return state.State(tmp_path / "state")


@pytest.fixture(autouse=True)
def isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep the tests away from any real configuration, and say where the user's file goes."""
    monkeypatch.delenv(config.ENVIRONMENT_VARIABLE, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    for module in (config, dashboard, notifications):
        monkeypatch.setattr(module, "SYSTEM_CONFIG", tmp_path / "etc" / "config.toml")
    path = tmp_path / "xdg" / "orangenas" / "config.toml"
    path.parent.mkdir(parents=True)
    return path

from __future__ import annotations

import pytest

from conftest import DATA_MOUNT, GIB, SMART_PASSED, result
from orangenas.config import Config, parse_config
from orangenas.host import CommandResult, FilesystemUsage
from orangenas.monitoring import assess, take_snapshot


def health(host, config=None):
    config = config or Config()
    return assess(take_snapshot(host, config, smart=True), config)


def codes(report):
    return [(problem.code, problem.level) for problem in report.problems]


def test_healthy_board_has_no_problems(nas):
    report = health(nas, parse_config({"storage": {"expected_mounts": [DATA_MOUNT]}}))
    assert (report.level, report.problems) == ("ok", [])
    assert report.not_checked == [
        "Disk health of /dev/mmcblk0: SD and eMMC cards do not support SMART"
    ]


@pytest.mark.parametrize("path", [DATA_MOUNT, DATA_MOUNT + "/"])
def test_missing_data_drive_is_critical(nas, path):
    nas.lsblk["blockdevices"].pop(0)
    nas.write("/proc/self/mounts", "/dev/mmcblk0p1 / ext4 rw 0 0\n")
    report = health(nas, parse_config({"storage": {"expected_mounts": [path]}}))
    assert report.level == "critical"
    assert codes(report) == [("mount-missing", "critical")]


def test_existing_folder_without_a_drive_still_counts_as_missing(nas):
    # The folder is left behind on the SD card when a drive drops out.
    nas.path(DATA_MOUNT).mkdir(parents=True)
    nas.write("/proc/self/mounts", "/dev/mmcblk0p1 / ext4 rw 0 0\n")
    report = health(nas, parse_config({"storage": {"expected_mounts": [DATA_MOUNT]}}))
    assert ("mount-missing", "critical") in codes(report)


@pytest.mark.parametrize(
    ("used", "expected"),
    [(84, []), (85, [("storage-full", "warning")]), (95, [("storage-full", "critical")])],
)
def test_storage_limits_are_inclusive(nas, used, expected):
    nas.usages[DATA_MOUNT] = FilesystemUsage(100 * GIB, used * GIB, (100 - used) * GIB)
    assert codes(health(nas)) == expected


def test_hot_processor(nas):
    nas.write("/sys/class/thermal/thermal_zone0/temp", "86000")
    assert codes(health(nas)) == [("cpu-temperature", "critical")]


def test_memory_and_swap_pressure(nas):
    nas.write(
        "/proc/meminfo",
        "MemTotal: 1000 kB\nMemAvailable: 100 kB\nSwapTotal: 100 kB\nSwapFree: 10 kB\n",
    )
    assert codes(health(nas)) == [("memory", "warning"), ("swap", "warning")]


def test_sustained_load(nas):
    nas.write("/proc/loadavg", "0.10 0.20 9.00 1/1 1")
    assert codes(health(nas)) == [("load", "warning")]


def test_failing_disk_is_listed_before_warnings(nas):
    nas.write("/sys/class/thermal/thermal_zone0/temp", "72000")
    nas.commands["smartctl"] = result({**SMART_PASSED, "smart_status": {"passed": False}}, 8)
    assert codes(health(nas)) == [("disk-failing", "critical"), ("cpu-temperature", "warning")]


def test_read_only_system_card(nas):
    nas.write("/proc/self/mounts", "/dev/mmcblk0p1 / ext4 ro 0 0\n")
    assert codes(health(nas)) == [("root-read-only", "critical")]


def test_failed_and_stopped_services(nas):
    nas.service_states["smbd.service"] = ("loaded", "failed", "enabled")
    nas.service_states["nginx.service"] = ("loaded", "inactive", "enabled")
    nas.service_states["tailscaled.service"] = ("loaded", "inactive", "disabled")
    assert codes(health(nas)) == [("service-stopped", "warning"), ("service-failed", "warning")]


def test_required_services_raise_the_level(nas):
    nas.service_states["smbd.service"] = ("loaded", "failed", "enabled")
    report = health(nas, parse_config({"services": {"required": ["smb", "ftp"]}}))
    assert codes(report) == [("service-failed", "critical"), ("service-down", "critical")]


def test_no_network_address(nas):
    nas.commands["ip"] = result(
        [{"ifname": "eth0", "addr_info": [{"local": "fe80::1", "prefixlen": 64}]}]
    )
    assert codes(health(nas)) == [("network-no-address", "critical")]


def test_unreadable_essentials_are_unknown_not_ok(nas):
    nas.commands["systemctl"] = CommandResult(1, "", "no systemd here")
    report = health(nas)
    assert report.level == "unknown"
    assert any("no systemd here" in item for item in report.not_checked)


def test_missing_sensor_is_mentioned_but_is_not_a_problem(nas):
    nas.write("/sys/class/thermal/thermal_zone0/type", "battery")
    report = health(nas)
    assert report.level == "ok"
    assert "Processor temperature: no sensor found" in report.not_checked


def test_smart_can_be_turned_off(nas):
    report = health(nas, parse_config({"storage": {"smart": False}}))
    assert "Disk health: turned off in the configuration" in report.not_checked
    assert not any(call[0] == "smartctl" for call in nas.calls)

from __future__ import annotations

import pytest

from conftest import DATA_MOUNT, SMART_PASSED, mount_table, result
from orangenas.host import CommandResult, FilesystemUsage
from orangenas.storage import Mount, read_mounts, read_smart, read_storage


def test_lists_disks_and_ignores_compressed_ram(nas):
    storage = read_storage(nas)
    assert [disk.device for disk in storage.disks] == ["/dev/sda", "/dev/mmcblk0"]
    assert [disk.kind for disk in storage.disks] == ["SSD/flash", "SD/eMMC"]
    assert storage.disks[0].model == "Sample SSD 120GB"


@pytest.mark.parametrize(("transport", "kind"), [("usb", "USB disk"), ("sata", "HDD")])
def test_usb_enclosures_are_not_trusted_about_rotation(nas, transport, kind):
    nas.lsblk["blockdevices"][0].update(rota=True, tran=transport)
    assert read_storage(nas).disks[0].kind == kind


def test_bind_mounts_do_not_hide_the_real_mountpoint(nas):
    data = read_storage(nas).disks[0].filesystems[0]
    assert data.mountpoint == DATA_MOUNT
    assert data.used_percent == 40.0
    assert data.read_only is False


def test_unmounted_filesystem_is_listed_without_usage(nas):
    nas.lsblk["blockdevices"][0]["children"][0]["mountpoints"] = [None]
    data = read_storage(nas).disks[0].filesystems[0]
    assert data.mountpoint is None
    assert data.used_percent is None
    assert data.uuid == "0a1b2c3d-1111-2222-3333-444455556666"


def test_raid_volume_is_counted_once(nas):
    volume = {"name": "md0", "path": "/dev/md0", "type": "raid1", "fstype": "ext4", "size": 1}
    member = {"type": "disk", "size": 1, "fstype": "linux_raid_member", "children": [volume]}
    nas.lsblk["blockdevices"] = [
        {"name": "sda", "path": "/dev/sda", **member},
        {"name": "sdb", "path": "/dev/sdb", **member},
    ]
    storage = read_storage(nas)
    assert len(storage.disks) == 2
    assert [filesystem.device for filesystem in storage.filesystems()] == ["/dev/md0"]


def test_missing_lsblk_is_explained(nas):
    del nas.commands["lsblk"]
    storage = read_storage(nas)
    assert storage.disks == []
    assert "lsblk is not installed" in storage.error


def test_unreadable_lsblk_output_is_explained(nas):
    nas.commands["lsblk"] = result("not json")
    assert "could not be read" in read_storage(nas).error


def test_mountpoints_with_spaces_are_decoded(nas):
    nas.write("/proc/self/mountinfo", mount_table(("/srv/my disk", "ext4", "8:1", "ro,relatime")))
    assert read_mounts(nas) == {"/srv/my disk": Mount("/srv/my disk", "ext4", "8:1", True)}


def test_a_protected_service_does_not_see_a_failing_card(nas):
    # Inside a systemd sandbox the mount is read-only while the filesystem itself is not.
    nas.write(
        "/proc/self/mountinfo", "30 1 179:1 / / ro,relatime shared:1 - ext4 /dev/mmcblk0p1 rw\n"
    )
    assert read_mounts(nas)["/"].read_only is False


def test_damaged_mount_lines_are_skipped(nas):
    nas.write("/proc/self/mountinfo", "30 1\n\nnonsense - x\n")
    assert read_mounts(nas) == {}


def test_usage_matches_df_rounding():
    # Reserved blocks: 100 total, 50 used, only 45 available to ordinary users.
    assert FilesystemUsage(100, 50, 45).used_percent == 52.6
    assert FilesystemUsage(0, 0, 0).used_percent == 0.0


def test_smart_is_read_only_when_requested(nas):
    read_storage(nas)
    assert not any(call[0] == "smartctl" for call in nas.calls)


def test_smart_passed(nas):
    smart = read_smart(nas, "/dev/sda")
    assert (smart.status, smart.temperature_celsius, smart.power_on_hours) == ("passed", 36, 4210)
    assert smart.bad_sectors == {}


def test_smart_failure_and_bad_sectors(nas):
    nas.commands["smartctl"] = result(
        {
            **SMART_PASSED,
            "smart_status": {"passed": False},
            "ata_smart_attributes": {"table": [{"id": 197, "raw": {"value": 8}}]},
        },
        returncode=8,
    )
    smart = read_smart(nas, "/dev/sda")
    assert smart.status == "failed"
    assert smart.bad_sectors == {"pending": 8}


@pytest.mark.parametrize(
    ("message", "status", "reason"),
    [
        ("Smartctl open device: /dev/sda failed: Permission denied", "unavailable", "sudo"),
        ("/dev/sda: Unknown USB bridge [0x1234:0x5678]", "unavailable", "smart_device_type"),
        ("Device is in STANDBY mode, exit(2)", "standby", "not woken"),
        ("Something else", "unavailable", "does not report SMART"),
    ],
)
def test_smart_explains_why_there_is_no_answer(nas, message, status, reason):
    nas.commands["smartctl"] = result({"smartctl": {"messages": [{"string": message}]}}, 2)
    smart = read_smart(nas, "/dev/sda")
    assert smart.status == status
    assert reason in smart.reason


@pytest.mark.parametrize("answer", [CommandResult(1, "garbage"), CommandResult(0, "[]")])
def test_smart_survives_unexpected_output(nas, answer):
    nas.commands["smartctl"] = answer
    assert read_smart(nas, "/dev/sda").status == "unavailable"


def test_sd_cards_are_never_sent_to_smartctl(nas):
    assert "do not support" in read_smart(nas, "/dev/mmcblk0").reason
    assert nas.calls == []


def test_smart_device_type_is_passed_on(nas):
    read_smart(nas, "/dev/sda", "sat")
    assert "--device=sat" in nas.calls[0]

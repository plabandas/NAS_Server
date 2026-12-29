from __future__ import annotations

import copy

from conftest import DATA_MOUNT, LSBLK, result
from orangenas.host import CommandResult
from orangenas.recovery import OMV_CONFIG, assess_recovery

DATA_UUID = "0a1b2c3d-1111-2222-3333-444455556666"
OMV = f"""<?xml version="1.0"?>
<config><system>
<fstab><mntent><uuid>m1</uuid><dir>{DATA_MOUNT}</dir></mntent></fstab>
<shares>
<sharedfolder><name>photos</name><mntentref>m1</mntentref><reldirpath>photos/</reldirpath></sharedfolder>
<sharedfolder><name>music</name><mntentref>m1</mntentref><reldirpath>music/</reldirpath></sharedfolder>
</shares></system></config>"""


def details(report):
    return {check.name: check.detail for check in report.checks}


def advice(report):
    return " ".join(check.advice or "" for check in report.checks)


def unmount_data(nas):
    nas.lsblk["blockdevices"][0]["children"][0]["mountpoints"] = [None]


def test_everything_in_place(nas):
    nas.write("/etc/fstab", f"/dev/disk/by-uuid/{DATA_UUID} {DATA_MOUNT} ext4 defaults 0 2\n")
    report = assess_recovery(nas)
    assert report.level == "ok"
    assert len(report.checks) == 2


def test_existing_filesystem_after_a_reinstall_is_protected(nas):
    unmount_data(nas)
    report = assess_recovery(nas)
    assert report.level == "warning"
    assert "existing filesystem, not mounted" in str(details(report))
    assert "Do not choose Wipe or Create" in advice(report)


def test_drive_that_should_be_mounted(nas):
    unmount_data(nas)
    nas.write("/etc/fstab", f"UUID={DATA_UUID} {DATA_MOUNT} ext4 defaults 0 2\n")
    assert f"should be mounted at {DATA_MOUNT} but is not" in str(details(assess_recovery(nas)))


def test_disconnected_drive(nas):
    nas.lsblk["blockdevices"].pop(0)
    nas.write("/etc/fstab", f"# comment\nUUID={DATA_UUID} {DATA_MOUNT} ext4 defaults 0 2\n")
    assert "is not connected" in details(assess_recovery(nas))[DATA_MOUNT]


def test_drive_without_a_filesystem_is_not_called_empty(nas):
    nas.lsblk["blockdevices"][0]["children"] = []
    report = assess_recovery(nas)
    assert "no filesystem was recognised" in str(details(report))
    assert "do not initialize or format it" in advice(report)


def test_missing_shared_folder(nas):
    nas.write(OMV_CONFIG, OMV)
    nas.path(f"{DATA_MOUNT}/photos").mkdir(parents=True)
    report = assess_recovery(nas)
    assert [(folder.name, folder.exists) for folder in report.shared_folders] == [
        ("photos", True),
        ("music", False),
    ]
    assert details(report)["Shared folder music"] == f"{DATA_MOUNT}/music is missing"


def test_damaged_settings_are_reported(nas):
    nas.write(OMV_CONFIG, "<config><system>")
    assert "is damaged" in assess_recovery(nas).not_checked[0]


def test_unreadable_drives_are_unknown(nas):
    nas.commands["lsblk"] = CommandResult(1, "", "broken")
    assert assess_recovery(nas).level == "unknown"


def test_it_only_lists_drives(nas):
    nas.commands["lsblk"] = result(copy.deepcopy(LSBLK))
    assess_recovery(nas)
    assert {call[0] for call in nas.calls} == {"lsblk"}

from __future__ import annotations

import json

import pytest

from conftest import DATA_MOUNT, result
from orangenas.cli import main
from orangenas.config import BackupJob, BackupSettings, Config, parse_config
from orangenas.diagnostics import Redactor, examine
from orangenas.monitoring import take_snapshot


def checks(nas, saved, config=None, path=None):
    report = examine(nas, config or Config(), saved, path)
    return {check.name: check for check in report.diagnosis.checks}


def test_advice_for_a_new_installation(nas, saved):
    found = checks(nas, saved)
    assert DATA_MOUNT in found["Data drive"].advice
    assert found["Backup"].level == "warning"
    assert found["Router"].detail == "192.168.0.1"
    assert found["Health"].level == "ok"


def test_watched_drive_needs_no_advice(nas, saved):
    config = parse_config({"storage": {"expected_mounts": [DATA_MOUNT]}})
    assert "Data drive" not in checks(nas, saved, config)


@pytest.mark.parametrize(
    ("answer", "level"),
    [
        ([{"state": ["FAILED"]}], "failed"),
        ([{"state": ["STALE"]}], "ok"),
        ([], "ok"),
        (["unexpected"], "ok"),
    ],
)
def test_router(nas, saved, answer, level):
    normal = nas.commands["ip"]
    nas.commands["ip"] = lambda args: result(answer) if "neighbour" in args else normal(args)
    assert checks(nas, saved)["Router"].level == level


def test_missing_route_and_dns(nas, saved):
    normal = nas.commands["ip"]
    nas.commands["ip"] = lambda args: result([]) if "route" in args else normal(args)
    nas.write("/etc/resolv.conf", "# nothing\n")
    found = checks(nas, saved)
    assert found["Router"].detail == "no default route"
    assert found["Name lookup (DNS)"].level == "warning"


def test_backup_drive_that_is_not_mounted(nas, saved, tmp_path):
    settings = BackupSettings(destination=str(tmp_path), jobs={"photos": BackupJob("/srv/x")})
    assert "on the system card" in checks(nas, saved, Config(backup=settings))["Backup"].detail


def test_configuration_that_everyone_can_change(nas, saved, isolated_config):
    isolated_config.write_text("")
    nas.modes[isolated_config] = 0o666
    found = checks(nas, saved, path=isolated_config)
    assert "chmod o-w" in found["Configuration access"].advice


def test_alerts_without_their_secrets(nas, saved, isolated_config):
    config = parse_config({"notifications": {"telegram": True}})
    assert checks(nas, saved, config, isolated_config)["Alerts"].level == "failed"


def test_report_hides_private_details(nas, capsys, isolated_config):
    nas.write("/proc/sys/kernel/hostname", "karims-nas\n")
    nas.lsblk["blockdevices"][0]["children"][0]["label"] = "Karim"
    isolated_config.write_text(
        '[storage]\nexpected_mounts = ["/media/karim/disk"]\n'
        '[backup]\ndestination = "/media/karim/disk/backup"\n'
        '[backup.jobs.divorce]\nsource = "/home/karim/papers"\n'
    )
    for arguments in (["report"], ["report", "--json"]):
        assert main(arguments, nas) == 0
        text = capsys.readouterr().out
        for private in (
            "karim",
            "Karim",
            "divorce",
            "papers",
            "192.168.0.226",
            "192.168.0.1",
            "100.64.1.2",
            "02:00:00:00:00:01",
            "0a1b2c3d-1111-2222-3333-444455556666",
        ):
            assert private not in text, private
        assert "HOSTNAME" in text
        assert "ADDRESS-1" in text
        assert "6.1.31-sample" in text or "Debian GNU/Linux 12" in text
    assert json.loads(text)["data"]["version"]


def test_redaction_keeps_ordinary_text(nas, saved):
    config = Config()
    nas.write("/proc/sys/kernel/hostname", "nas\n")
    hide = Redactor(take_snapshot(nas, config, saved), config).text
    assert hide("nas is up, nasty is not, x.nas.lan") == "HOSTNAME is up, nasty is not, x.nas.lan"
    assert hide("version 1.2.3, 192.168.0.2260") == "version 1.2.3, 192.168.0.2260"
    assert hide("192.168.0.226 via 192.168.0.226.") == "ADDRESS-1 via ADDRESS-1."

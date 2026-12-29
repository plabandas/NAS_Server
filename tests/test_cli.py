from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from conftest import DATA_MOUNT, result
from orangenas import __version__
from orangenas.cli import _COMMANDS, build_parser, main
from orangenas.host import CommandResult

ROOT = Path(__file__).parents[1]
READ_ONLY_COMMANDS = {
    "lsblk": re.compile(r"--json --bytes --output [A-Z,]+"),
    "ip": re.compile(r"-json (address show|route show default)"),
    "systemctl": re.compile(r"show --property=\S+( [\w@.-]+)+"),
    "smartctl": re.compile(
        r"--json --info --health --attributes --nocheck=standby --device=\w+ /dev/\w+"
    ),
    "dpkg": re.compile(r"--print-architecture"),
    "dpkg-query": re.compile(r"--show --showformat=\S+ \S+ openmediavault"),
}


@pytest.mark.parametrize("command", _COMMANDS)
def test_every_command_works_as_text_and_json(nas, capsys, command):
    text_code = main([command], nas)
    assert capsys.readouterr().out.strip()

    json_code = main([command, "--json"], nas)
    document = json.loads(capsys.readouterr().out)
    assert document["command"] == command
    assert document["schema_version"] == 1
    assert document["generated_at"] == "2025-12-29T09:20:00+00:00"
    assert text_code == json_code


@pytest.mark.parametrize("command", _COMMANDS)
def test_commands_only_ever_read(nas, capsys, command):
    main([command], nas)
    for call in nas.calls:
        assert READ_ONLY_COMMANDS[call[0]].fullmatch(" ".join(call[1:])), call


def test_status_overview(nas, capsys):
    assert main(["status"], nas) == 0
    out = capsys.readouterr().out
    for expected in (
        "OrangePi Zero2",
        "Debian GNU/Linux 12 (bookworm) - Orange Pi vendor image",
        "3 days, 4 hours",
        "25% used, 4 cores",
        "54.2 °C",
        "44.0 GiB of 110.0 GiB (40%)",
        "192.168.0.226",
        "Health: OK",
    ):
        assert expected in out
    assert "\x1b[" not in out


def test_status_survives_a_bare_system(nas, capsys, tmp_path):
    nas.root = tmp_path / "empty"
    nas.commands = {}
    nas.usages = {}
    nas.stat_after = None
    assert main(["status"], nas) == 0
    out = capsys.readouterr().out
    assert "not available" in out
    assert "Health: UNKNOWN" in out


def test_health_exit_codes(nas, capsys):
    assert main(["health"], nas) == 0
    nas.write("/sys/class/thermal/thermal_zone0/temp", "75000")
    assert main(["health"], nas) == 1
    nas.write("/sys/class/thermal/thermal_zone0/temp", "95000")
    assert main(["health"], nas) == 2
    nas.write("/sys/class/thermal/thermal_zone0/temp", "50000")
    nas.commands["lsblk"] = CommandResult(1, "", "boom")
    assert main(["health"], nas) == 3


def test_storage_names_a_missing_mount(nas, capsys, isolated_config):
    isolated_config.write_text('[storage]\nexpected_mounts = ["/srv/gone"]\n')
    assert main(["storage"], nas) == 0
    assert "Not mounted but expected: /srv/gone" in capsys.readouterr().out


def test_temperature_without_sensors(nas, capsys):
    for zone in ("thermal_zone0", "thermal_zone1"):
        nas.remove(f"/sys/class/thermal/{zone}/temp")
    assert main(["temperature"], nas) == 3
    assert "No temperature sensors" in capsys.readouterr().out


def test_network_does_not_call_a_tailscale_address_public(nas, capsys):
    main(["network"], nas)
    out = capsys.readouterr().out
    assert "100.64.1.2/32 (your tailnet only, not public)" in out
    assert "unknown" not in out  # a working tunnel must not look broken


def test_environment_failure_exit_code(nas, capsys):
    nas.python = (3, 9, 0)
    assert main(["environment"], nas) == 2


def test_config_output_can_be_used_as_a_config_file(nas, capsys, tmp_path):
    main(["config"], nas)
    shown = capsys.readouterr().out.split("\n", 1)[1]
    copy = tmp_path / "copy.toml"
    copy.write_text(shown)
    assert main(["config", "--config", str(copy)], nas) == 0


def test_bad_configuration_stops_the_command(nas, capsys, isolated_config):
    isolated_config.write_text("[thresholds]\nmemory_warning_percent = 500\n")
    assert main(["health"], nas) == 78
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "must be between 1 and 100" in captured.err


def test_bad_configuration_does_not_block_unrelated_commands(nas, capsys, isolated_config):
    isolated_config.write_text("broken")
    assert main(["version"], nas) == 0
    assert main(["environment"], nas) == 1


def test_usage_errors_do_not_look_like_critical_health(nas, capsys):
    assert main([], nas) == 64
    assert main(["explode"], nas) == 64
    assert main(["status", "--wrong"], nas) == 64


def test_help_and_version(nas, capsys):
    assert main(["--help"], nas) == 0
    assert "exit codes:" in capsys.readouterr().out
    assert main(["--version"], nas) == 0
    assert capsys.readouterr().out.strip() == f"orangenas {__version__}"


def test_other_operating_systems_are_refused(nas, capsys):
    nas.linux = False
    assert main(["status"], nas) == 69
    assert "run it on the NAS" in capsys.readouterr().err
    assert main(["config"], nas) == 0


def test_json_has_no_disk_serial_numbers(nas, capsys):
    nas.commands["smartctl"] = result(
        {"serial_number": "SECRET123", "smart_status": {"passed": True}}
    )
    main(["storage", "--json"], nas)
    out = capsys.readouterr().out
    assert DATA_MOUNT in out
    assert "SECRET123" not in out


@pytest.mark.parametrize("document", ["README.md", "docs/cli.md"])
def test_documentation_lists_exactly_the_implemented_commands(document):
    text = (ROOT / document).read_text(encoding="utf-8")
    documented = set(re.findall(r"^\| `orangenas ([a-z]+)`", text, flags=re.MULTILINE))
    assert documented == set(_COMMANDS)


def test_parser_covers_every_command():
    help_text = build_parser().format_help()
    assert all(name in help_text for name in _COMMANDS)

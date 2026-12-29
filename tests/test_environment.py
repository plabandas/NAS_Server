from __future__ import annotations

import pytest

from conftest import result
from orangenas.environment import check_environment
from orangenas.host import CommandResult, FilesystemUsage

MIB = 1024 * 1024


def checks(host):
    return {check.name: check for check in check_environment(host).checks}


def use_debian(host, version, codename):
    host.write(
        "/etc/os-release",
        f'PRETTY_NAME="Debian GNU/Linux {version}"\nID=debian\nVERSION_ID="{version}"\n'
        f"VERSION_CODENAME={codename}\n",
    )


def test_debian_13_with_matching_omv_is_a_good_fit(nas):
    use_debian(nas, 13, "trixie")
    nas.commands["dpkg-query"] = result("installed 8.0.10-1")
    report = check_environment(nas)
    assert report.level == "ok"
    assert all(check.advice is None for check in report.checks)


def test_debian_12_warns_that_its_omv_release_has_ended(nas):
    check = checks(nas)["Operating system"]
    assert check.level == "warning"
    assert "end of life" in check.advice


@pytest.mark.parametrize(
    "os_release", ['ID=ubuntu\nVERSION_ID="24.04"\n', 'ID=debian\nVERSION_ID="99"\n', ""]
)
def test_other_systems_are_flagged_as_untested(nas, os_release):
    nas.write("/etc/os-release", os_release)
    assert checks(nas)["Operating system"].level == "warning"


@pytest.mark.parametrize(
    ("machine", "packages", "level", "advice"),
    [
        ("aarch64", "arm64", "ok", None),
        ("x86_64", "amd64", "ok", None),
        ("armv7l", "armhf", "warning", "64-bit ARM"),
        ("aarch64", "armhf", "warning", "installed system is 32-bit"),
        ("riscv64", "riscv64", "warning", "64-bit ARM"),
    ],
)
def test_architectures(nas, machine, packages, level, advice):
    nas.machine_name = machine
    nas.commands["dpkg"] = result(packages)
    check = checks(nas)["Architecture"]
    assert check.level == level
    assert check.advice is None if advice is None else advice in check.advice


def test_512_mib_board_is_too_small_for_omv(nas):
    nas.write("/proc/meminfo", "MemTotal: 490000 kB\nMemAvailable: 300000 kB\n")
    check = checks(nas)["Memory"]
    assert check.level == "warning"
    assert "1 GiB" in check.advice


@pytest.mark.parametrize(("free", "level"), [(10, "failed"), (500, "warning"), (5000, "ok")])
def test_system_disk_space(nas, free, level):
    nas.usages["/"] = FilesystemUsage(30000 * MIB, 1000 * MIB, free * MIB)
    assert checks(nas)["System disk"].level == level


def test_old_python_fails(nas):
    nas.python = (3, 9, 2)
    assert checks(nas)["Python"].level == "failed"


def test_missing_tools_name_the_package_to_install(nas):
    del nas.commands["lsblk"], nas.commands["smartctl"]
    found = checks(nas)
    assert found["Tool: lsblk"].level == "failed"
    assert found["Tool: smartctl"].level == "warning"
    assert "apt install smartmontools" in found["Tool: smartctl"].advice


def test_no_systemd(nas):
    nas.path("/run/systemd/system/.keep").unlink()
    nas.path("/run/systemd/system").rmdir()
    assert checks(nas)["Service manager"].level == "warning"


def test_mismatched_omv_is_reported(nas):
    nas.commands["dpkg-query"] = result("installed 6.9.15-1")
    check = checks(nas)["OpenMediaVault"]
    assert check.level == "warning"
    assert "Release 7" in check.advice


@pytest.mark.parametrize(
    "answer", [CommandResult(1, "", "no packages found"), result("config-files 7.0-1")]
)
def test_absent_or_removed_omv(nas, answer):
    nas.commands["dpkg-query"] = answer
    check = checks(nas)["OpenMediaVault"]
    assert (check.level, check.detail) == ("ok", "not installed; release 7 matches this system")

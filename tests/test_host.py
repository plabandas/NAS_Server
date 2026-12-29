"""The real Host. Parts that need Linux are skipped elsewhere and run in CI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from orangenas.host import Host

linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs Linux")


def test_missing_and_unreadable_files_are_none(tmp_path):
    host = Host(tmp_path)
    (tmp_path / "folder").mkdir()
    assert host.read_text("/missing") is None
    assert host.read_text("/folder") is None
    assert host.list_dir("/missing") == []


def test_undecodable_bytes_do_not_crash(tmp_path):
    (tmp_path / "file").write_bytes(b"ok\xff")
    assert Host(tmp_path).read_text("/file") == "ok\ufffd"


def test_missing_command_is_explained():
    result = Host().run(["orangenas-no-such-tool"])
    assert not result.ok
    assert result.failure == "orangenas-no-such-tool is not installed"


@linux_only
def test_arguments_are_not_interpreted_by_a_shell():
    result = Host().run(["echo", "$HOME; id"])
    assert result.stdout == "$HOME; id\n"


@linux_only
def test_slow_commands_are_stopped():
    assert "no answer" in Host().run(["sleep", "5"], timeout=0.2).failure


@linux_only
def test_usage_of_the_real_root():
    assert Host().usage("/").total_bytes > 0


@linux_only
@pytest.mark.parametrize("command", ["status", "storage", "network", "services", "environment"])
def test_commands_run_on_a_real_linux_system(command):
    completed = subprocess.run(
        [sys.executable, "-m", "orangenas", command, "--json"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env={"PYTHONPATH": str(Path(__file__).parents[1] / "src"), "HOME": "/nonexistent"},
    )
    assert completed.returncode in (0, 1, 2, 3), completed.stderr
    assert completed.stderr == ""
    assert json.loads(completed.stdout)["command"] == command

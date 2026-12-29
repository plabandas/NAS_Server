from __future__ import annotations

import os

import pytest

from orangenas import state
from orangenas.state import ALERTS, BACKUPS, DISK_HEALTH, EVENTS, State, StateError


def test_missing_and_damaged_files_read_as_empty(saved):
    assert saved.read(ALERTS) == {}
    assert saved.events() == []
    saved.directory.mkdir()
    (saved.directory / ALERTS).write_text("{broken")
    (saved.directory / BACKUPS).write_text("[1, 2]")
    assert saved.read(ALERTS) == saved.read(BACKUPS) == {}


def test_event_list_is_limited_and_survives_damage(saved, monkeypatch):
    monkeypatch.setattr(state, "MAX_EVENTS", 3)
    for number in range(5):
        saved.add_event(number, "backup", "ok", f"event {number}", ["x"] * 50)
    assert [event.message for event in saved.events()] == ["event 2", "event 3", "event 4"]
    assert len(saved.events()[0].details) == state.MAX_DETAILS

    path = saved.directory / EVENTS
    path.write_text("half a li\n" + path.read_text())
    assert len(saved.events()) == 3


def test_failed_write_leaves_the_old_file_and_no_rubbish(saved, monkeypatch):
    saved.write(BACKUPS, {"a": 1})

    def fail(self, target):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("pathlib.Path.replace", fail)
    with pytest.raises(StateError, match="No space left"):
        saved.write(BACKUPS, {"a": 2})
    assert saved.read(BACKUPS) == {"a": 1}
    assert [path.name for path in saved.directory.iterdir()] == [BACKUPS]


def test_disk_health_is_kept_apart_from_the_system_card(tmp_path):
    split = State(tmp_path / "card", tmp_path / "memory")
    split.write(DISK_HEALTH, {"checked": 1})
    assert (tmp_path / "memory" / DISK_HEALTH).exists()
    assert not (tmp_path / "card").exists()


@pytest.mark.skipif(os.name != "posix", reason="needs Linux permissions")
def test_events_can_name_private_files_so_they_are_private(saved, tmp_path):
    probe = tmp_path / "probe"
    probe.mkdir(mode=0o700)
    if probe.stat().st_mode & 0o077:
        pytest.skip("this filesystem does not keep permissions")
    saved.add_event(1, "backup", "ok", "x")
    saved.write(BACKUPS, {})
    assert (saved.directory / EVENTS).stat().st_mode & 0o777 == 0o600
    assert (saved.directory / BACKUPS).stat().st_mode & 0o777 == 0o644


def test_users_without_their_own_backups_see_the_shared_state(tmp_path, monkeypatch):
    monkeypatch.delenv(state.ENVIRONMENT_VARIABLE)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(state, "SYSTEM_STATE", tmp_path / "shared")
    monkeypatch.setattr(state, "is_root", lambda: False)
    own = tmp_path / "home" / "orangenas"
    assert State.locate().directory == own
    (tmp_path / "shared").mkdir()
    assert State.locate().directory == tmp_path / "shared"
    assert State.for_writing().directory == own
    own.mkdir(parents=True)
    assert State.locate().directory == own

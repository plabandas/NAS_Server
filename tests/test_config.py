from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from orangenas import config
from orangenas.config import Config, ConfigError, find_config, load_config, parse_config

EXAMPLE = Path(__file__).parents[1] / "config" / "config.example.toml"


def problems(data):
    with pytest.raises(ConfigError) as caught:
        parse_config(data)
    return caught.value.problems


def test_example_file_lists_every_setting_with_its_default():
    data = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))
    listed = [f"{section}.{key}" for section, values in data.items() for key in values]
    assert listed == config.setting_names()
    assert parse_config(data) == Config()


def test_every_setting_has_a_validator():
    checked = [f"{name}.{key}" for name, keys in config._VALIDATORS.items() for key in keys]
    assert checked == config.setting_names()


def test_partial_file_keeps_other_defaults():
    loaded = parse_config({"thresholds": {"storage_warning_percent": 70}})
    assert loaded.thresholds.storage_warning_percent == 70
    assert loaded.thresholds.storage_critical_percent == 95.0


def test_all_problems_are_reported_together():
    found = problems(
        {
            "thresholds": {"memory_warning_percent": "high", "storage_warnng_percent": 80},
            "storage": {"expected_mounts": ["srv/data"], "smart": "yes"},
            "servces": {},
        }
    )
    assert len(found) == 5
    text = "\n".join(found)
    assert "thresholds.memory_warning_percent: must be a number" in text
    assert "did you mean storage_warning_percent?" in text
    assert "did you mean services?" in text


@pytest.mark.parametrize("value", [0, 101, -5, True, float("nan"), float("inf")])
def test_percentages_must_make_sense(value):
    assert problems({"thresholds": {"memory_warning_percent": value}})


def test_warning_must_be_below_critical():
    found = problems({"thresholds": {"cpu_temperature_warning": 90}})
    assert found == [
        "thresholds.cpu_temperature_warning: must be lower than cpu_temperature_critical"
    ]


@pytest.mark.parametrize("unit", ["--now", "docker", "a b.service", "../x.service", "x.service\n"])
def test_unit_names_cannot_smuggle_options(unit):
    assert problems({"services": {"extra_units": [unit]}})


def test_required_services_must_be_known():
    assert "samba" in problems({"services": {"required": ["samba"]}})[0]
    data = {"services": {"required": ["smb", "docker.service"], "extra_units": ["docker.service"]}}
    assert parse_config(data).services.required == ["smb", "docker.service"]


def test_smart_device_type_is_limited_to_known_values():
    assert problems({"storage": {"smart_device_type": "sat; reboot"}})


def test_section_must_be_a_table():
    assert problems({"storage": 5}) == ["storage: must be a section written as [storage]"]


def test_no_file_means_defaults():
    assert find_config() is None
    assert load_config(None) == Config()


def test_search_order(isolated_config, tmp_path, monkeypatch):
    config.SYSTEM_CONFIG.parent.mkdir()
    config.SYSTEM_CONFIG.write_text("")
    assert find_config() == config.SYSTEM_CONFIG
    isolated_config.write_text("")
    assert find_config() == isolated_config
    monkeypatch.setenv(config.ENVIRONMENT_VARIABLE, str(tmp_path / "env.toml"))
    assert find_config() == tmp_path / "env.toml"
    assert find_config("chosen.toml") == Path("chosen.toml")


def test_unreadable_and_broken_files(tmp_path):
    with pytest.raises(ConfigError, match="cannot be read"):
        load_config(tmp_path / "missing.toml")
    broken = tmp_path / "broken.toml"
    broken.write_text("[storage\n")
    with pytest.raises(ConfigError, match="not valid TOML"):
        load_config(broken)


def test_permission_error_is_reported(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("builtins.open", refuse)
    with pytest.raises(ConfigError, match="Permission denied"):
        load_config(tmp_path / "secret.toml")

from __future__ import annotations

import pytest

from orangenas.system import (
    read_cpu_percent,
    read_hardware_model,
    read_memory,
    read_system,
    read_temperatures,
)


def test_reads_a_healthy_board(nas):
    system = read_system(nas)

    assert system.hostname == "orangepi"
    assert system.hardware == "OrangePi Zero2"
    assert system.architecture == "aarch64"
    assert system.os.name == "Debian GNU/Linux 12 (bookworm)"
    assert system.os.image == "Orange Pi vendor image"
    assert system.cpu_count == 4
    assert system.load_average == [0.42, 0.31, 0.25]
    assert system.uptime_seconds == 273600


def test_cpu_percent_counts_only_the_time_between_two_samples(nas):
    # 200 ticks passed, 150 of them idle or waiting for a disk.
    assert read_cpu_percent(nas) == 25.0


def test_cpu_percent_is_unknown_when_no_time_passed(nas):
    nas.stat_after = None
    assert read_cpu_percent(nas) is None


def test_memory_in_use_excludes_cache_that_can_be_reclaimed(nas):
    memory = read_memory(nas)
    assert memory.total_bytes == 1_000_000 * 1024
    assert memory.used_percent == 40.0
    assert memory.swap_used_percent == 10.0


def test_no_swap_is_not_an_error(nas):
    nas.write("/proc/meminfo", "MemTotal: 1000 kB\nMemAvailable: 500 kB\nSwapTotal: 0 kB\n")
    assert read_memory(nas).swap_used_percent == 0.0


def test_everything_missing_gives_unknowns_rather_than_a_crash(tmp_path, nas):
    nas.root = tmp_path / "empty"
    nas.stat_after = None
    system = read_system(nas)

    assert system.os.name == "Unknown Linux"
    assert system.hostname is None
    assert system.memory is None
    assert system.cpu_percent is None
    assert system.uptime_seconds is None
    assert system.temperature.sensors == []


def test_pc_model_comes_from_dmi(nas):
    nas.remove("/proc/device-tree/model")
    nas.write("/sys/class/dmi/id/product_name", "Sample PC\n")
    assert read_hardware_model(nas) == "Sample PC"


def test_cpu_sensor_is_preferred_over_others(nas):
    temperatures = read_temperatures(nas)
    assert temperatures.cpu_celsius == 54.2
    assert [sensor.name for sensor in temperatures.sensors] == ["cpu-thermal", "gpu-thermal"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("61000", 61.0), ("61", 61.0), ("999999", None), ("", None), ("broken", None)],
)
def test_temperature_units_and_nonsense_values(nas, raw, expected):
    nas.write("/sys/class/thermal/thermal_zone0/temp", raw)
    assert read_temperatures(nas).cpu_celsius == expected


def test_unrelated_sensor_is_not_called_the_cpu(nas):
    nas.write("/sys/class/thermal/thermal_zone0/type", "battery")
    temperatures = read_temperatures(nas)
    assert temperatures.cpu_celsius is None
    assert len(temperatures.sensors) == 2

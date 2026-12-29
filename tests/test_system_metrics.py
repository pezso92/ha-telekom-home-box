"""Tests for optional resource readings and privacy-preserving diagnostics."""

import pytest

from custom_components.telekom_home_box.metrics import build_readings, system_capabilities


def test_system_measurements_and_defaults():
    """Use KiB and unitless load averages, keeping CPU opt-in."""
    groups = {
        "memory_total": "262144",
        "memory_free": "65536",
        "load_1": "0.42",
        "load_5": 0.3,
        "load_15": 0.25,
        "cpu_usage": 37,
    }
    readings = build_readings(None, None, None, groups)
    assert readings["memory_used"].value == 196608
    assert readings["memory_used"].unit == "KiB"
    assert readings["memory_usage"].value == 75
    assert readings["memory_total"].enabled
    assert readings["memory_free"].enabled
    assert readings["load_1"].value == 0.42
    assert readings["load_1"].unit is None
    assert not readings["load_5"].enabled
    assert not readings["load_15"].enabled
    assert readings["cpu_usage"].value == 37
    assert not readings["cpu_usage"].enabled
    assert all(reading.diagnostic for reading in readings.values())
    assert not any("temperature" in key for key in readings)


@pytest.mark.parametrize(
    ("total", "free"),
    [(None, 1), (0, 0), (10, 11), (True, 1), ("NaN", 1), (10, -1), (2**60, 1)],
)
def test_invalid_memory_is_not_reported(total, free):
    """Reject missing, inconsistent, or implausible memory counters."""
    readings = build_readings(None, None, None, {"memory_total": total, "memory_free": free})
    assert not any(key.startswith("memory_") for key in readings)


@pytest.mark.parametrize("value", [None, True, "NaN", "inf", -1, "unknown"])
def test_invalid_load_and_cpu_are_not_reported(value):
    """Missing and invalid measurements must never become zero."""
    readings = build_readings(None, None, None, {"load_1": value, "cpu_usage": value})
    assert "load_1" not in readings
    assert "cpu_usage" not in readings


def test_cpu_range_and_zero_values():
    """Zero is valid while CPU values above 100 are not."""
    readings = build_readings(None, None, None, {"load_1": 0, "cpu_usage": 101})
    assert readings["load_1"].value == 0
    assert "cpu_usage" not in readings


def test_wrapped_and_direct_resources():
    """Support XMO objects as well as scalar leaf values."""
    groups = {
        "memory_total": {"memory_status": {"total": "1024", "serial_number": "private"}},
        "memory_free": {"free": "256"},
        "load_1": {"process_status": {"load_average": {"load1": "0.5"}}},
        "load_5": {"load_average": {"load5": "0.4"}},
        "load_15": {"load15": "0.3"},
        "cpu_usage": {"process_status": {"cpu_usage": 100}},
        "temperature_sensors": {
            "temperature_status": {"temperature_sensors": [
                {"alias": "CPU", "enable": False, "status": "Disabled", "value": 67,
                 "last_update": "0001-01-01T00:00:00Z"}
            ]}
        },
    }
    readings = build_readings(None, None, None, groups)
    assert readings["memory_used"].value == 768
    assert readings["load_1"].value == 0.5
    assert readings["load_5"].value == 0.4
    assert readings["load_15"].value == 0.3
    assert readings["cpu_usage"].value == 100
    probe = system_capabilities(groups)
    assert probe["temperature_sensors"]["sensors"][0]["enable"] is False
    assert "private" not in repr(probe)


def test_capabilities_are_allowlisted():
    """Only numeric measurements and safe temperature metadata leave the reader."""
    probe = system_capabilities({
        "memory_total": "262144",
        "cpu_usage": "not a number",
        "password": "do-not-export",
        "temperature_sensors": [
            {"name": "CPU", "enable": "true", "status": "Enabled", "value": "55",
             "last_update": "2026-12-29T10:00:00Z", "serial_number": "do-not-export"},
            {"name": "private-device-name", "status": "private-status", "value": "private-value",
             "last_update": "private-timestamp", "ip_address": "192.0.2.1"},
        ],
    })
    sensors = probe["temperature_sensors"]["sensors"]
    assert sensors[0]["name"] == "cpu"
    assert sensors[0]["value"]["number"] == 55
    assert sensors[0]["last_update"] == "valid"
    assert sensors[1]["name"] == "other"
    assert sensors[1]["status"] is None
    assert sensors[1]["last_update"] == "unparsed"
    for private in ("do-not-export", "private-", "192.0.2.1"):
        assert private not in repr(probe)


def test_temperature_diagnostics_safe_names_and_dates():
    """Preserve known sensor names and distinguish never measured timestamps."""
    probe = system_capabilities({
        "temperature_sensors": [],
        "temperature_sensor": [
            {"alias": "mainsensor1", "enable": 1, "last_update": "0001-01-01T00:00:00Z"},
            {"alias": "batsensor2", "enable": 0, "last_update": "1-01-01T01: 00: 00+0100"},
            {"alias": "blvsensor3", "last_update": None},
            {"alias": "mainsensor123456", "last_update": "unrecognized"},
        ],
    })
    sensors = probe["temperature_sensors"]["sensors"]
    assert [s["name"] for s in sensors] == ["mainsensor1", "batsensor2", "blvsensor3", "other"]
    assert [s["enable"] for s in sensors[:2]] == [True, False]
    assert [s["last_update"] for s in sensors] == ["never", "never", "missing", "unparsed"]


@pytest.mark.parametrize("label", ["tv 02-11-22-33-44-AA", "tv-AA-10-20-30-40-BB"])
def test_hyphenated_mac_is_removed_before_ipv4(label):
    """Avoid leaving a MAC suffix after partial IPv4 masking."""
    from types import SimpleNamespace

    from custom_components.telekom_home_box.metrics import connected_hosts

    hosts = connected_hosts([SimpleNamespace(active=True, host_name=label)])
    assert hosts[0].name in {"tv …", "tv-…"}

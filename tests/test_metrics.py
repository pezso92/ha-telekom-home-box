"""Tests for gateway reading normalization."""

import math

import pytest

from custom_components.telekom_home_box.metrics import (
    build_readings,
    counter,
    link_state,
    number,
    optical_quality,
)


@pytest.mark.parametrize("value", [None, True, "", "nan", "inf", math.inf, {}, "bad"])
def test_invalid_numbers(value):
    """Missing and nonfinite numbers must not become zero."""
    assert number(value) is None


def test_counter_precision():
    """Preserve large byte counters."""
    assert counter("18446744073709551615") == 18446744073709551615
    assert counter("-1") is None
    assert counter(True) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("UP", True), ("DOWN", False), ("LOWER_LAYER_DOWN", False), ("UNKNOWN", None), (None, None)],
)
def test_link_state(raw, expected):
    assert link_state(raw) is expected


@pytest.mark.parametrize(
    ("signal", "expected"),
    [(-20, "normal"), (-27.5, "warning"), (-28, "critical"), (-8, "critical"), (-8.5, "warning")],
)
def test_quality(signal, expected):
    assert optical_quality(signal, -28, -8) == expected
    assert optical_quality(signal, 0, 0) is None


def test_readings():
    """Normalize documented optical, Ethernet and radio fields."""
    readings = build_readings(
        "123",
        None,
        [True, False, True],
        {
            "optical": [
                {
                    "alias": "OPTICAL0",
                    "status": "UP",
                    "temperature": 33167,
                    "optical_signal_level": -21000,
                    "lower_optical_threshold": -28000,
                    "upper_optical_threshold": -8000,
                    "voltage": 3300000,
                    "stats": {"bytes_received": "99999999999999", "bytes_sent": "123"},
                }
            ],
            "ethernet": [{"alias": "PHY1", "status": "DOWN", "stats": {"errors_sent": 2}}],
            "radios": [{"alias": "RADIO2G4", "status": "UP", "channel": "6"}],
        },
    )
    assert readings["uptime"].value == 123
    assert readings["connected_devices"].value == 2
    assert readings["optical_optical0_temperature"].value == pytest.approx(33.167)
    assert readings["optical_optical0_signal"].value == -21
    assert readings["optical_optical0_quality"].value == "normal"
    assert readings["optical_optical0_voltage"].value == pytest.approx(3.3)
    assert readings["optical_optical0_rx"].value == 99999999999999
    assert readings["ethernet_phy1_link"].value is False
    assert readings["radios_radio2g4_channel"].value == 6
    assert "reboots" not in readings


def test_missing_fields_and_duplicate_aliases():
    """Do not invent values or duplicate entity IDs."""
    readings = build_readings(
        None,
        None,
        [True, None],
        {
            "optical": [
                {"alias": "OPTICAL0", "status": "UNKNOWN"},
                {"alias": "OPTICAL0", "temperature": 123},
            ],
            "ethernet": None,
            "radios": {"unexpected": True},
        },
    )
    assert set(readings) == {"optical_optical0_link"}
    assert readings["optical_optical0_link"].value is None

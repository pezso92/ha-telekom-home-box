"""Tests for gateway reading normalization."""

import math
import re
from types import SimpleNamespace

import pytest

from custom_components.telekom_home_box.metrics import (
    build_readings,
    connected_hosts,
    counter,
    internet_connection,
    link_state,
    number,
    optical_quality,
)


@pytest.mark.parametrize(
    "alias",
    ["ETH-192.0.2.42", "ETH-02-11-22-33-44-AA", "ETH-2001:db8::42", "192.0.2.42"],
)
def test_interface_addresses_never_enter_labels_or_ids(alias):
    """Redact interface addresses before creating persistent entity identifiers."""
    readings = build_readings(None, None, None, {
        "ethernet": [{"alias": alias, "status": "UP"}, {"alias": "PHY2", "status": "UP"}]
    })
    assert readings["ethernet_redacted_interface_1_link"].label == "Interface 1"
    assert readings["ethernet_phy2_link"].label == "PHY2"
    assert not re.search(r"192_0_2_42|02_11_22_33_44_aa|2001_db8", repr(readings).lower())


def test_redacted_interfaces_have_distinct_identifiers():
    """Two private aliases must not collapse into one entity."""
    readings = build_readings(None, None, None, {
        "ethernet": [
            {"alias": "ETH-192.0.2.42", "status": "UP"},
            {"alias": "ETH-192.0.2.43", "status": "UP"},
        ]
    })
    assert "ethernet_redacted_interface_1_link" in readings
    assert "ethernet_redacted_interface_2_link" in readings


@pytest.mark.parametrize("alias", ["PHY1 ", " PHY1", "PHY1\n"])
def test_harmless_alias_whitespace_preserves_identifier(alias):
    """Keep the existing entity ID when cleaning a display label."""
    readings = build_readings(None, None, None, {
        "ethernet": [{"alias": alias, "status": "UP"}]
    })
    assert readings["ethernet_phy1_link"].label == "PHY1"


def test_private_alias_uses_stable_interface_name_when_reordered():
    """Keep physical ports distinct even when the gateway changes their order."""
    ports = [
        {"alias": "ETH-192.0.2.42", "ifc_name": "PHY1", "status": "UP"},
        {"alias": "ETH-192.0.2.43", "ifc_name": "PHY2", "status": "DOWN"},
    ]
    for order in (ports, list(reversed(ports))):
        readings = build_readings(None, None, None, {"ethernet": order})
        assert readings["ethernet_phy1_link"].value is True
        assert readings["ethernet_phy2_link"].value is False
        assert "192.0.2" not in repr(readings)


def test_private_alias_uses_name_when_interface_name_is_private():
    """Try the remaining safe name before falling back to position."""
    readings = build_readings(None, None, None, {"ethernet": [
        {"alias": "192.0.2.42", "ifc_name": "192.0.2.43", "name": "PHY3", "status": "UP"}
    ]})
    assert readings["ethernet_phy3_link"].label == "PHY3"


def test_positional_fallback_does_not_collide_with_real_names():
    """Preserve real names and all readings when a fallback shares their slug."""
    ports = [
        {"alias": "192.0.2.42", "status": "UP"},
        {"alias": "redacted_interface_1", "status": "DOWN"},
    ]
    readings = build_readings(None, None, None, {"ethernet": ports})
    assert readings["ethernet_redacted_interface_1_link"].value is False
    assert readings["ethernet_redacted_interface_1_2_link"].value is True


@pytest.mark.parametrize("reverse", [False, True])
def test_secondary_name_cannot_take_primary_identifier(reverse):
    """Keep the primary port's state even when a private alias falls back to its name."""
    ports = [
        {"alias": "ETH-192.0.2.42", "ifc_name": "PHY1", "status": "UP"},
        {"alias": "PHY1", "status": "DOWN"},
    ]
    if reverse:
        ports.reverse()
    readings = build_readings(None, None, None, {"ethernet": ports})
    assert readings["ethernet_phy1_link"].value is False
    index = 2 if reverse else 1
    assert readings[f"ethernet_redacted_interface_{index}_link"].value is True
    assert "192.0.2.42" not in repr(readings)


def test_colliding_secondary_names_both_get_positional_identifiers():
    """Avoid assigning a shared fallback name to either private port."""
    ports = [
        {"alias": "192.0.2.42", "ifc_name": "PHY1", "status": "UP"},
        {"alias": "192.0.2.43", "ifc_name": "PHY1", "status": "DOWN"},
    ]
    readings = build_readings(None, None, None, {"ethernet": ports})
    assert readings["ethernet_redacted_interface_1_link"].value is True
    assert readings["ethernet_redacted_interface_2_link"].value is False
    assert "ethernet_phy1_link" not in readings


def test_connected_hosts_only_expose_display_fields():
    """Keep active display names and connection types without addresses."""
    devices = [
        SimpleNamespace(
            active=True, user_friendly_name="Laptop", interface_type="Ethernet",
            phys_address="02:11:22:33:44:55", ip_address="192.0.2.1",
        ),
        SimpleNamespace(active=False, host_name="Offline"),
        SimpleNamespace(active=True, host_name="192.0.2.2", alias="02:11:22:33:44:55"),
        SimpleNamespace(active=True, host_name="Phone\nHome", interface_type="Wi-Fi"),
    ]
    hosts = connected_hosts(devices)
    assert [(h.name, h.connection) for h in hosts] == [
        (None, None), ("Laptop", "Ethernet"), ("PhoneHome", "Wi-Fi")
    ]
    assert "192.0.2" not in repr(hosts)
    assert "02:11:22:33:44:55" not in repr(hosts)


def test_unknown_host_activity_is_not_reported_as_empty():
    """Do not show an incomplete list as a complete one."""
    assert connected_hosts(None) is None
    assert connected_hosts([SimpleNamespace(active=None)]) is None
    assert connected_hosts([]) == ()


@pytest.mark.parametrize(
    "address",
    ["AA:BB:CC:DD:EE:FF", "AA-BB-CC-DD-EE-FF", "AA_BB_CC_DD_EE_FF", "aabbccddeeff"],
)
def test_host_names_do_not_leak_embedded_mac_addresses(address):
    """Redact addresses before truncation and omit address-only names."""
    hosts = connected_hosts([
        SimpleNamespace(active=True, host_name=f"android-{address}", interface_type="Wi-Fi"),
        SimpleNamespace(active=True, host_name=address),
        SimpleNamespace(active=True, host_name="x" * 75 + "-" + address),
    ])
    assert {host.name for host in hosts} == {None, "android-…", "x" * 75 + "-…"}


@pytest.mark.parametrize(
    "address",
    ["192.0.2.42", "2001:db8::42", "fe80::1%eth0", "::ffff:192.0.2.42",
     "2001:db8:aa:bb:cc:dd:ee:ff"],
)
def test_display_fields_redact_embedded_ip_addresses(address):
    """Redact addresses in names and connection labels before truncation."""
    hosts = connected_hosts([
        SimpleNamespace(
            active=True, host_name=f"router [{address}]",
            interface_type=f"link {address}",
        ),
        SimpleNamespace(active=True, host_name=address),
    ])
    assert {(host.name, host.connection) for host in hosts} == {
        (None, None), ("router […]", "link …"),
    }


def test_label_separator_before_ipv6():
    """Mask an address immediately following a colon."""
    hosts = connected_hosts([SimpleNamespace(active=True, host_name="router:2001:db8::42")])
    assert hosts[0].name == "router…"


@pytest.mark.parametrize(
    ("label", "sensitive"),
    [
        ("ip-192-168-1-20", "192-168-1-20"),
        ("192_168_1_20", "192_168_1_20"),
        ("192.168.001.020", "192.168.001.020"),
        ("2001:db8::1.fritz.box", "2001:db8::1"),
        ("2001:db8::1.dev", "2001:db8::1"),
        ("mobile:2001:db8:0:1:2:3:4:5", "2001:db8:0:1:2:3:4:5"),
        ("2001:db8:0:1:2:3:4:5:", "2001:db8:0:1:2:3:4:5"),
        ("device2001:db8::1", "2001:db8::1"),
        ("mac:AA:BB:CC:DD:EE:FF", "AA:BB:CC:DD:EE:FF"),
        ("aabb.ccdd.eeff", "aabb.ccdd.eeff"),
        ("02-11-22-33-44-55", "02-11-22-33-44-55"),
    ],
)
def test_address_like_host_labels_are_redacted(label, sensitive):
    """Mask common hostname formats and adjacent punctuation."""
    hosts = connected_hosts([SimpleNamespace(active=True, host_name=f"host {label}")])
    assert sensitive.lower() not in hosts[0].name.lower()
    assert "…" in hosts[0].name


def test_address_only_hostname_forms_are_hidden():
    """Do not present an address-only label as a device name."""
    hosts = connected_hosts([SimpleNamespace(active=True, host_name="192_168_1_20")])
    assert hosts[0].name is None


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("ec2-10-0-0-5.local", "ec….local"),
        ("tv2-192-168-1-20", "tv…"),
        ("ip-192-168-1-20-3", "ip-…"),
        ("1.192.168.1.20", None),
        ("2026-192-168-1-20", None),
        ("192.168.1.20.5000", None),
        ("192_168_1_20_4", None),
        ("999.0.2.42", "999.0.2.42"),
        ("1-2-3", "1-2-3"),
        ("Backup 2026-12-29-1", "Backup 2026-12-29-1"),
    ],
)
def test_address_runs_with_adjacent_numbers(label, expected):
    """Mask the whole numeric run if it contains an IPv4-shaped window."""
    hosts = connected_hosts([SimpleNamespace(active=True, host_name=label)])
    assert hosts[0].name == expected


def test_non_address_version_numbers_are_preserved():
    """Leave invalid IP candidates and ordinary labels unchanged."""
    hosts = connected_hosts([
        SimpleNamespace(active=True, host_name="firmware 999.0.2.42", interface_type="Wi-Fi"),
    ])
    assert hosts[0].name == "firmware 999.0.2.42"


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


@pytest.mark.parametrize(
    ("primary", "backup", "expected"),
    [
        (True, False, "primary"),
        (True, True, "primary"),
        (True, None, "primary"),
        (False, True, "backup"),
        (False, False, "offline"),
        (False, None, None),
        (None, True, None),
        (None, False, None),
        (None, None, None),
    ],
)
def test_internet_connection(primary, backup, expected):
    """Never guess when a state is unknown."""
    assert internet_connection(primary, backup) == expected


@pytest.mark.parametrize(
    "backup", [[], [{"alias": "IP_BACKUP"}], [{"alias": "IP_BACKUP", "status": "UNKNOWN"}]]
)
def test_missing_backup_state_is_not_offline(backup):
    """A missing backup interface may be unsupported or an incomplete response."""
    internet = [{"alias": "IP_DATA", "status": "DOWN"}, *backup]
    readings = build_readings(None, None, None, {"internet": internet})
    assert readings["internet_connection"].value is None


def test_internet_readings_use_only_the_wan_interface():
    """Read totals and daily traffic from IP_DATA and ignore addresses."""
    readings = build_readings(
        None,
        None,
        None,
        {
            "internet": [
                {"alias": "IP_BR_LAN", "status": "UP", "stats": {"bytes_received": "1"}},
                {
                    "alias": "IP_DATA",
                    "status": "LOWERLAYERDOWN",
                    "i_pv4_addresses": [{"ip_address": "192.0.2.10"}],
                    "stats": {
                        "bytes_received": "11845780220",
                        "current_day": {"bytes_received": "0", "bytes_sent": "7"},
                    },
                },
                {"alias": "IP_BACKUP", "status": "UP"},
            ],
        },
    )
    assert {key: reading.value for key, reading in readings.items()} == {
        "internet_connection": "backup",
        "internet_received": 11845780220,
        "internet_received_today": 0,
        "internet_sent_today": 7,
    }


@pytest.mark.parametrize(
    "value",
    [None, {}, [None], [{"status": "UP"}], [{"alias": "IP_BR_LAN", "status": "UP"}]],
)
def test_missing_wan_interface_creates_no_readings(value):
    assert build_readings(None, None, None, {"internet": value}) == {}


def test_malformed_wan_statistics():
    """Keep the connection state when the statistics are unusable."""
    for stats in (None, [], {"bytes_received": "", "current_day": []}):
        internet = [{"alias": "IP_DATA", "status": "UP", "stats": stats}]
        assert set(build_readings(None, None, None, {"internet": internet})) == {
            "internet_connection"
        }


def test_laser_bias_current():
    readings = build_readings(
        None, None, None, {"optical": [{"alias": "OPTICAL0", "bias_current": 14350}]}
    )
    reading = readings["optical_optical0_bias"]
    assert (reading.value, reading.unit, reading.enabled) == (14.35, "mA", False)

"""Normalize optional Sagemcom readings without assuming missing values are zero."""

import ipaddress
import re
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Any

_MAC_IN_TEXT = re.compile(
    r"(?:(?:[0-9a-f]{2}[:_-]){5,}[0-9a-f]{2}"
    r"|(?<![0-9a-f])(?:(?:[0-9a-f]{4}\.){2}[0-9a-f]{4}|[0-9a-f]{12})(?![0-9a-f]))",
    re.IGNORECASE,
)
# Also recognize hostname forms such as ip-192-168-1-20.
_IPV4_IN_TEXT = re.compile(r"(?<![0-9])[0-9]+([._-])[0-9]+(?:\1[0-9]+){2,}")
# Consume whole hexadecimal runs so suffixes like ".box" cannot invalidate a match.
_IPV6_RUN = re.compile(r"[0-9a-f:]+(?:\.\d{1,3}){0,3}(?:%[0-9a-z_.-]+)?", re.IGNORECASE)


def _redact_ipv6(match: re.Match[str]) -> str:
    """Conservatively mask IPv6-shaped runs, including adjacent label fragments."""
    value = match.group()
    if (":" in value and "::" in value and re.search(r"[0-9a-f]", value, re.IGNORECASE)) or (
        value.count(":") >= 7
    ):
        return "…"
    return value


def _redact_ipv4(match: re.Match[str]) -> str:
    """Mask address-shaped octets, including leading-zero forms."""
    octets = match.group().split(match.group(1))
    valid = [len(octet) <= 3 and int(octet) <= 255 for octet in octets]
    found = any(all(valid[start : start + 4]) for start in range(len(valid) - 3))
    return "…" if found else match.group()


@dataclass(frozen=True)
class Reading:
    """A value exposed by one gateway interface."""

    key: str
    translation_key: str
    value: str | float | int | bool | None
    label: str | None = None
    unit: str | None = None
    device_class: str | None = None
    state_class: str | None = None
    binary: bool = False
    enabled: bool = True
    diagnostic: bool = False
    options: tuple[str, ...] | None = None


@dataclass(frozen=True)
class ConnectedHost:
    """Display information for an active host, without network addresses."""

    name: str | None
    connection: str | None


def connected_hosts(devices: Any) -> tuple[ConnectedHost, ...] | None:
    """Keep only active hosts with known activity and safe display fields."""
    if not isinstance(devices, list) or not all(
        isinstance(getattr(d, "active", None), bool) for d in devices
    ):
        return None

    def display_text(value: Any, limit: int) -> str | None:
        if not isinstance(value, str):
            return None
        value = "".join(c for c in value if c.isprintable()).strip()
        if not value:
            return None
        try:
            ipaddress.ip_address(value)
            return None
        except ValueError:
            pass
        if _MAC_IN_TEXT.fullmatch(value):
            return None
        value = _IPV6_RUN.sub(_redact_ipv6, value)
        value = _IPV4_IN_TEXT.sub(_redact_ipv4, value)
        value = _MAC_IN_TEXT.sub("…", value)
        return None if value == "…" else value[:limit]

    hosts = []
    for device in devices:
        if not device.active:
            continue
        name = next(
            (
                text
                for attr in ("user_friendly_name", "user_host_name", "host_name", "alias")
                if (text := display_text(getattr(device, attr, None), 80))
            ),
            None,
        )
        hosts.append(ConnectedHost(name, display_text(getattr(device, "interface_type", None), 32)))
    return tuple(sorted(hosts, key=lambda h: ((h.name or "").casefold(), h.connection or "")))


@dataclass(frozen=True)
class GatewayData:
    """Current gateway metadata and readings."""

    readings: dict[str, Reading]
    model: str
    manufacturer: str
    firmware: str | None
    logout_confirmed: bool = True
    hosts: tuple[ConnectedHost, ...] | None = dataclass_field(default=None, repr=False)


def number(value: Any) -> float | None:
    """Parse a finite numeric value, rejecting booleans and placeholders."""
    import math

    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        result = float(value)
    except (ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def counter(value: Any) -> int | None:
    """Parse a nonnegative integer counter without losing 64-bit precision."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    try:
        result = int(value)
    except ValueError:
        return None
    return result if result >= 0 else None


def link_state(value: Any) -> bool | None:
    """Interpret known interface states, preserving unknown states."""
    if not isinstance(value, str):
        return None
    state = value.upper().replace("_", "").replace("-", "")
    if state == "UP":
        return True
    if state in {"DOWN", "DORMANT", "LOWERLAYERDOWN", "NOTPRESENT", "ERROR", "TESTING"}:
        return False
    return None


def optical_quality(signal: float, lower: float, upper: float) -> str | None:
    """Classify against the gateway's reported thresholds in dBm."""
    if lower >= upper:
        return None
    if signal <= lower or signal >= upper:
        return "critical"
    if min(signal - lower, upper - signal) <= 1:
        return "warning"
    return "normal"


def internet_connection(primary: bool | None, backup: bool | None) -> str | None:
    """Name the active WAN interface, or None when the reported states do not prove it."""
    if primary is None:
        return None
    if primary:
        return "primary"
    if backup is None:
        return None
    return "backup" if backup else "offline"


def _internet_readings(value: Any) -> list[Reading]:
    """Read the WAN interfaces. Their public addresses are deliberately ignored."""
    interfaces = {
        item["alias"]: item for item in _interfaces(value) if isinstance(item.get("alias"), str)
    }
    if (primary := interfaces.get("IP_DATA")) is None:
        return []
    backup = interfaces.get("IP_BACKUP")
    readings = []
    if "status" in primary:
        state = internet_connection(
            link_state(primary["status"]),
            link_state(backup.get("status")) if backup is not None else None,
        )
        readings.append(
            Reading(
                "internet_connection",
                "internet_connection",
                state,
                device_class="enum",
                options=("primary", "backup", "offline"),
            )
        )
    stats = primary.get("stats")
    if not isinstance(stats, dict):
        return readings
    for source, suffix in ((stats, ""), (stats.get("current_day"), "_today")):
        if not isinstance(source, dict):
            continue
        for field, direction in (("bytes_received", "received"), ("bytes_sent", "sent")):
            if (amount := counter(source.get(field))) is not None:
                key = f"internet_{direction}{suffix}"
                readings.append(
                    Reading(
                        key,
                        key,
                        amount,
                        unit="B",
                        device_class="data_size",
                        state_class="total_increasing",
                    )
                )
    return readings


def _interfaces(value: Any) -> list[dict[str, Any]]:
    """Accept only lists of interface dictionaries."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def build_readings(
    uptime: Any,
    reboot_count: Any,
    active_hosts: list[bool | None] | None,
    groups: dict[str, Any],
) -> dict[str, Reading]:
    """Build stable readings from known read-only paths."""
    readings: dict[str, Reading] = {}

    def add(reading: Reading) -> None:
        readings[reading.key] = reading

    if (value := counter(uptime)) is not None:
        add(
            Reading(
                "uptime",
                "uptime",
                value,
                unit="s",
                device_class="duration",
                state_class="measurement",
                diagnostic=True,
            )
        )
    if (value := counter(reboot_count)) is not None:
        add(Reading("reboots", "reboots", value, state_class="total_increasing", diagnostic=True))
    if active_hosts is not None and all(isinstance(item, bool) for item in active_hosts):
        add(
            Reading(
                "connected_devices",
                "connected_devices",
                sum(active_hosts),
                state_class="measurement",
            )
        )

    for reading in _internet_readings(groups.get("internet")):
        add(reading)

    for group in ("optical", "ethernet", "radios"):
        seen: set[str] = set()
        for item in _interfaces(groups.get(group)):
            alias = item.get("alias") or item.get("ifc_name") or item.get("name")
            if not isinstance(alias, str) or not alias.strip():
                continue
            slug = re.sub(r"[^a-z0-9]+", "_", alias.lower()).strip("_")
            if not slug or slug in seen:
                continue
            seen.add(slug)
            prefix = f"{group}_{slug}"
            if "status" in item:
                add(
                    Reading(
                        f"{prefix}_link",
                        f"{group}_link",
                        link_state(item["status"]),
                        label=alias,
                        binary=True,
                        device_class="connectivity",
                    )
                )
            if group == "radios":
                if (channel := counter(item.get("channel"))) is not None and channel > 0:
                    add(
                        Reading(
                            f"{prefix}_channel",
                            "wifi_channel",
                            channel,
                            label=alias,
                            state_class="measurement",
                        )
                    )
                continue
            stats = item.get("stats")
            if isinstance(stats, dict):
                for field, suffix, translation in (
                    ("bytes_received", "rx", "received"),
                    ("bytes_sent", "tx", "sent"),
                    ("errors_received", "rx_errors", "received_errors"),
                    ("errors_sent", "tx_errors", "sent_errors"),
                ):
                    if (value := counter(stats.get(field))) is not None:
                        is_bytes = field.startswith("bytes")
                        add(
                            Reading(
                                f"{prefix}_{suffix}",
                                translation,
                                value,
                                label=alias,
                                unit="B" if is_bytes else None,
                                device_class="data_size" if is_bytes else None,
                                state_class="total_increasing",
                                enabled=group == "optical" and is_bytes,
                                diagnostic=True,
                            )
                        )
            if group != "optical":
                continue
            for field, suffix, translation, unit, device_class, scale in (
                (
                    "optical_signal_level",
                    "signal",
                    "optical_signal",
                    "dBm",
                    "signal_strength",
                    1000,
                ),
                (
                    "transmit_optical_level",
                    "transmit",
                    "optical_transmit",
                    "dBm",
                    "signal_strength",
                    1000,
                ),
                ("temperature", "temperature", "optical_temperature", "°C", "temperature", 1000),
                ("voltage", "voltage", "optical_voltage", "V", "voltage", 1000000),
                ("bias_current", "bias", "optical_bias", "mA", "current", 1000),
            ):
                if (value := number(item.get(field))) is not None:
                    add(
                        Reading(
                            f"{prefix}_{suffix}",
                            translation,
                            value / scale,
                            label=alias,
                            unit=unit,
                            device_class=device_class,
                            state_class="measurement",
                            enabled=suffix in {"signal", "temperature"},
                            diagnostic=suffix in {"voltage", "bias"},
                        )
                    )
            signal = number(item.get("optical_signal_level"))
            lower = number(item.get("lower_optical_threshold"))
            upper = number(item.get("upper_optical_threshold"))
            if signal is not None and lower is not None and upper is not None:
                quality = optical_quality(signal / 1000, lower / 1000, upper / 1000)
                if quality is not None:
                    add(
                        Reading(
                            f"{prefix}_quality",
                            "optical_quality",
                            quality,
                            label=alias,
                            device_class="enum",
                            options=("normal", "warning", "critical"),
                        )
                    )
    return readings

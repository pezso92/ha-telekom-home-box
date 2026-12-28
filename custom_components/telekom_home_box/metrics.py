"""Normalize optional Sagemcom readings without assuming missing values are zero."""

import re
from dataclasses import dataclass
from typing import Any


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
class GatewayData:
    """Current gateway metadata and readings."""

    readings: dict[str, Reading]
    model: str
    manufacturer: str
    firmware: str | None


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


def internet_connection(primary: bool | None, backup: bool | None, has_backup: bool) -> str | None:
    """Name the WAN interface in use, or None when the gateway does not say."""
    if primary:
        return "primary"
    if backup:
        return "backup"
    if primary is False and (backup is False or not has_backup):
        return "offline"
    return None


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
            backup is not None,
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

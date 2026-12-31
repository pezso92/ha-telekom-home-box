"""Normalize optional Sagemcom readings without assuming missing values are zero."""

import ipaddress
import re
from collections import Counter
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import datetime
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


def display_text(value: Any, limit: int) -> str | None:
    """Mask recognizable network addresses before truncating a display field."""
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
    value = _MAC_IN_TEXT.sub("…", value)
    value = _IPV4_IN_TEXT.sub(_redact_ipv4, value)
    return None if value == "…" else value[:limit]


def connected_hosts(devices: Any) -> tuple[ConnectedHost, ...] | None:
    """Keep only active hosts with known activity and safe display fields."""
    if not isinstance(devices, list) or not all(
        isinstance(getattr(d, "active", None), bool) for d in devices
    ):
        return None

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
    system_probe: dict[str, Any] = dataclass_field(default_factory=dict, repr=False)
    traffic_sample_time: float | None = dataclass_field(default=None, repr=False, compare=False)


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


def _named_interfaces(value: Any) -> list[tuple[dict[str, Any], str, str]]:
    """Choose safe, stable names before allocating positional fallbacks."""
    candidates = []
    for item in _interfaces(value):
        selected = None
        has_private_name = False
        for field in ("alias", "ifc_name", "name"):
            raw = item.get(field)
            if not isinstance(raw, str):
                continue
            clean = "".join(c for c in raw if c.isprintable()).strip()
            if not clean:
                continue
            label = display_text(clean, len(clean))
            if label != clean:
                has_private_name = True
                continue
            # Preserve the existing slug for harmless whitespace and controls.
            slug = re.sub(r"[^a-z0-9]+", "_", raw.lower()).strip("_")
            if slug:
                selected = (label, slug)
                break
        candidates.append((item, selected, has_private_name))

    # A secondary name must never take the identifier of a primary name.
    primary = {selected[1] for _, selected, private in candidates if selected and not private}
    secondary = Counter(
        selected[1] for _, selected, private in candidates if selected and private
    )
    candidates = [
        (
            item,
            None if private and selected and (selected[1] in primary or secondary[selected[1]] > 1)
            else selected,
            private,
        )
        for item, selected, private in candidates
    ]
    reserved = {selected[1] for _, selected, _ in candidates if selected}
    seen: set[str] = set()
    result = []
    for index, (item, selected, has_private_name) in enumerate(candidates, start=1):
        if selected:
            if selected[1] in seen:
                # The gateway has supplied the same identifying name twice.
                continue
            label, slug = selected
        elif has_private_name:
            label = f"Interface {index}"
            base = f"redacted_interface_{index}"
            slug = base
            suffix = 2
            while slug in seen or slug in reserved:
                slug = f"{base}_{suffix}"
                suffix += 1
        else:
            continue
        seen.add(slug)
        result.append((item, label, slug))
    return result


def _temperature_entries(value: Any) -> list[dict[str, Any]]:
    """Accept the list and single-instance forms returned by different firmware."""
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)][:16]
    if isinstance(value, dict):
        if "temperature_status" in value:
            return _temperature_entries(value["temperature_status"])
        if "temperature_sensor" in value:
            return _temperature_entries(value["temperature_sensor"])
        if "temperature_sensors" in value:
            return _temperature_entries(value["temperature_sensors"])
        if "value" in value or "status" in value or "enable" in value:
            return [value]
        return [item for item in value.values() if isinstance(item, dict)][:16]
    return []


def _resource_value(value: Any, key: str) -> Any:
    """Unwrap only known XMO resource fields, including direct and wrapped objects."""
    field, wrappers = {
        "memory_total": ("total", ("memory_status",)),
        "memory_free": ("free", ("memory_status",)),
        "load_1": ("load1", ("process_status", "load_average")),
        "load_5": ("load5", ("process_status", "load_average")),
        "load_15": ("load15", ("process_status", "load_average")),
        "cpu_usage": ("cpu_usage", ("process_status",)),
    }[key]
    for _ in range(5):
        if not isinstance(value, dict):
            return value
        if field in value:
            value = value[field]
        elif "value" in value:
            value = value["value"]
        else:
            wrapper = next((name for name in wrappers if name in value), None)
            if wrapper is None:
                return None
            value = value[wrapper]
    return value if not isinstance(value, dict) else None


def _system_groups(groups: dict[str, Any]) -> dict[str, Any]:
    """Extract only the resource fields needed by sensors and diagnostics."""
    keys = ("memory_total", "memory_free", "load_1", "load_5", "load_15", "cpu_usage")
    values = {key: _resource_value(groups.get(key), key) for key in keys}
    temperatures = groups.get("temperature_sensors")
    if not _temperature_entries(temperatures):
        fallback = groups.get("temperature_sensor")
        if _temperature_entries(fallback):
            temperatures = fallback
    values["temperature_sensors"] = temperatures
    return values


def system_capabilities(groups: dict[str, Any]) -> dict[str, Any]:
    """Describe only allowlisted resource fields. Never retain raw router responses."""
    groups = _system_groups(groups)
    def field_probe(value: Any, maximum: float) -> dict[str, Any]:
        kind = (
            "null" if value is None else
            "boolean" if isinstance(value, bool) else
            "number" if isinstance(value, (int, float)) else
            "string" if isinstance(value, str) else
            "object" if isinstance(value, dict) else
            "array" if isinstance(value, list) else "other"
        )
        parsed = number(value)
        if parsed is not None and not -274 <= parsed <= maximum:
            parsed = None
        return {"present": value is not None, "type": kind, "number": parsed}

    fields = ("memory_total", "memory_free", "load_1", "load_5", "load_15", "cpu_usage")
    result: dict[str, Any] = {
        key: field_probe(groups.get(key), 100 if key == "cpu_usage" else 10**12)
        for key in fields
    }
    sensors = _temperature_entries(groups.get("temperature_sensors"))
    temperatures = []
    for sensor in sensors:
        name = sensor.get("name") or sensor.get("alias")
        # Arbitrary names and timestamps may contain device identifiers.
        name = name.casefold().strip() if isinstance(name, str) else ""
        if name not in {"cpu", "soc", "board", "system", "ambient", "die"} and not re.fullmatch(
            r"(?:main|bat|blv)sensor[0-9]{0,2}", name
        ):
            name = "other" if name else None
        status = sensor.get("status")
        status = status.casefold() if isinstance(status, str) else None
        if status not in {"enabled", "disabled", "error"}:
            status = None
        enable = sensor.get("enable")
        if isinstance(enable, str):
            enable = {"true": True, "false": False, "1": True, "0": False}.get(enable.casefold())
        elif isinstance(enable, (int, float)) and enable in (0, 1):
            enable = bool(enable)
        elif not isinstance(enable, bool):
            enable = None
        last_update = sensor.get("last_update")
        if last_update is None or last_update == "":
            update_status = "missing"
        elif isinstance(last_update, str) and re.match(r"^0*1-\d{2}-\d{2}T", last_update.strip()):
            update_status = "never"
        else:
            try:
                date = datetime.fromisoformat(last_update.replace("Z", "+00:00"))
                update_status = "never" if date.year == 1 else "valid"
            except (TypeError, ValueError, AttributeError):
                update_status = "unparsed"
        temperatures.append({
            "name": name,
            "enable": enable,
            "status": status,
            "value": field_probe(sensor.get("value"), 200000),
            "last_update": update_status,
        })
    result["temperature_sensors"] = {
        "present": groups.get("temperature_sensors") is not None,
        "sensors": temperatures,
    }
    return result


def _system_readings(groups: dict[str, Any]) -> list[Reading]:
    """Normalize optional resource measurements without turning missing values into zero."""
    groups = _system_groups(groups)
    readings = []
    total = counter(groups.get("memory_total"))
    free = counter(groups.get("memory_free"))
    if total is not None and free is not None and 0 < total <= 2**53 and free <= total:
        for key, value, enabled in (
            ("memory_total", total, True),
            ("memory_free", free, True),
            ("memory_used", total - free, True),
        ):
            readings.append(Reading(
                key, key, value, unit="KiB", device_class="data_size",
                state_class="measurement", enabled=enabled, diagnostic=True,
            ))
        readings.append(Reading(
            "memory_usage", "memory_usage", round((total - free) * 100 / total, 2),
            unit="%", state_class="measurement", diagnostic=True,
        ))
    for key in ("load_1", "load_5", "load_15", "cpu_usage"):
        value = number(groups.get(key))
        if value is None or value < 0 or (key == "cpu_usage" and value > 100):
            continue
        readings.append(Reading(
            key, key, value, unit="%" if key == "cpu_usage" else None,
            state_class="measurement", enabled=key == "load_1", diagnostic=True,
        ))
    return readings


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

    for reading in _system_readings(groups):
        add(reading)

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
        for item, alias, slug in _named_interfaces(groups.get(group)):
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

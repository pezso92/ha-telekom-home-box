"""Calculate average primary WAN rates from successive counter samples."""

from dataclasses import replace
from math import isfinite

from .metrics import GatewayData, Reading


class TrafficRateTracker:
    """Keep only the previous successful sample in memory."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Discard the baseline after an interruption."""
        self._previous: dict[str, int] = {}
        self._time: float | None = None
        self._uptime: int | None = None
        self._reboots: int | None = None

    def update(self, data: GatewayData, now: float) -> GatewayData:
        """Add rates in Mbit/s when two comparable samples are available."""
        readings = dict(data.readings)
        connection = readings.get("internet_connection")
        if not isfinite(now) or connection is None or connection.value != "primary":
            self.reset()
            return data

        def integer_value(key: str) -> int | None:
            reading = readings.get(key)
            value = reading.value if reading else None
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                return value
            return None

        uptime = integer_value("uptime")
        reboots = integer_value("reboots")
        restarted = (
            uptime is not None and self._uptime is not None and uptime < self._uptime
        ) or (reboots is not None and self._reboots is not None and reboots != self._reboots)
        elapsed = now - self._time if self._time is not None else 0
        current = {}
        for direction in ("received", "sent"):
            key = f"internet_{direction}"
            amount = integer_value(key)
            if amount is None:
                continue
            current[key] = amount
            previous = self._previous.get(key)
            if restarted or elapsed <= 0 or previous is None or amount < previous:
                continue
            try:
                rate = (amount - previous) * 8 / elapsed / 1_000_000
            except OverflowError:
                continue
            if not isfinite(rate):
                continue
            rate_key = f"internet_{direction}_rate"
            readings[rate_key] = Reading(
                rate_key,
                rate_key,
                rate,
                unit="Mbit/s",
                device_class="data_rate",
                state_class="measurement",
            )
        self._previous = current
        self._time = now
        self._uptime = uptime
        self._reboots = reboots
        return replace(data, readings=readings)

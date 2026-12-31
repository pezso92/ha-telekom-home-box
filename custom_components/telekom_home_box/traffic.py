"""Calculate average primary WAN rates from successive counter samples."""

from dataclasses import replace
from math import isfinite

from .metrics import GatewayData, Reading

MIN_INTERVAL = 30


class TrafficRateTracker:
    """Keep only the previous successful sample in memory."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Discard the baseline after an interruption."""
        self._previous: dict[str, tuple[str, int, float, float | None]] = {}
        self._uptime: int | None = None
        self._reboots: int | None = None

    def update(self, data: GatewayData, now: float) -> GatewayData:
        """Add rates in Mbit/s when comparable counters are available."""
        readings = dict(data.readings)
        connection = readings.get("internet_connection")
        timestamp = data.traffic_sample_time if data.traffic_sample_time is not None else now
        if not isfinite(timestamp) or connection is None or connection.value != "primary":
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
        if (
            uptime is not None and self._uptime is not None and uptime < self._uptime
        ) or (reboots is not None and self._reboots is not None and reboots != self._reboots):
            self.reset()

        for direction in ("received", "sent"):
            key = f"internet_{direction}"
            source = key
            amount = integer_value(source)
            if amount is None:
                source = f"{key}_today"
                amount = integer_value(source)
            if amount is None:
                self._previous.pop(key, None)
                continue
            previous = self._previous.get(key)
            rate = None
            if previous is not None:
                old_source, old_amount, old_time, old_rate = previous
                elapsed = timestamp - old_time
                if source == old_source and amount >= old_amount and elapsed > 0:
                    if elapsed < MIN_INTERVAL:
                        rate = old_rate
                        # Keep the older baseline for the next usable interval.
                        self._add_rate(readings, key, rate)
                        continue
                    try:
                        rate = (amount - old_amount) * 8 / elapsed / 1_000_000
                    except OverflowError:
                        rate = None
                    if rate is not None and not isfinite(rate):
                        rate = None
            self._previous[key] = (source, amount, timestamp, rate)
            self._add_rate(readings, key, rate)
        self._uptime, self._reboots = uptime, reboots
        return replace(data, readings=readings)

    @staticmethod
    def _add_rate(readings: dict[str, Reading], key: str, rate: float | None) -> None:
        """Expose a rate only when a comparable pair exists."""
        if rate is not None:
            rate_key = f"{key}_rate"
            readings[rate_key] = Reading(
                rate_key, rate_key, rate, unit="Mbit/s",
                device_class="data_rate", state_class="measurement",
            )

"""Track sustained changes in reported optical receive power."""

from collections import deque
from dataclasses import replace
from math import isfinite
from statistics import median

from .metrics import GatewayData, Reading

WINDOW = 3600
MIN_SPAN = 900
GROUP_SIZE = 3
DROP_ON = 2.0
DROP_OFF = 1.0


class OpticalTrendTracker:
    """Compare median signal levels within a bounded in-memory window."""

    def __init__(self, max_gap: float) -> None:
        self._max_gap = max_gap
        self.reset()

    def reset(self) -> None:
        """Discard measurements after an interruption."""
        self._samples: dict[str, deque[tuple[float, float]]] = {}
        self._degrading: dict[str, bool] = {}
        self._uptime: int | None = None
        self._reboots: int | None = None

    def update(self, data: GatewayData, now: float) -> GatewayData:
        """Add diagnostic drop and degradation readings when enough data exists."""
        if not isfinite(now):
            self.reset()
            return data
        readings = dict(data.readings)

        def counter_value(key: str) -> int | None:
            reading = readings.get(key)
            value = reading.value if reading else None
            return value if isinstance(value, int) and not isinstance(value, bool) else None

        uptime, reboots = counter_value("uptime"), counter_value("reboots")
        if (
            uptime is not None and self._uptime is not None and uptime < self._uptime
        ) or (reboots is not None and self._reboots is not None and reboots != self._reboots):
            self.reset()
        self._uptime, self._reboots = uptime, reboots
        signals = {
            key: reading
            for key, reading in data.readings.items()
            if reading.translation_key == "optical_signal"
            and isinstance(reading.value, (int, float))
            and not isinstance(reading.value, bool)
            and isfinite(reading.value)
            and (
                (link := readings.get(f"{key.removesuffix('_signal')}_link")) is None
                or link.value is True
            )
        }
        for key in self._samples.keys() - signals.keys():
            del self._samples[key]
            self._degrading.pop(key, None)

        for key, signal in signals.items():
            samples = self._samples.setdefault(key, deque(maxlen=128))
            if samples and (now <= samples[-1][0] or now - samples[-1][0] > self._max_gap):
                samples.clear()
                self._degrading.pop(key, None)
            samples.append((now, signal.value))
            while samples and now - samples[0][0] > WINDOW:
                samples.popleft()
            if len(samples) < 2 * GROUP_SIZE:
                continue
            points = list(samples)
            first, last = points[:GROUP_SIZE], points[-GROUP_SIZE:]
            if median(t for t, _ in last) - median(t for t, _ in first) < MIN_SPAN:
                continue
            drop = max(0.0, median(v for _, v in first) - median(v for _, v in last))
            degrading = self._degrading.get(key, False)
            if drop >= DROP_ON:
                degrading = True
            elif drop <= DROP_OFF:
                degrading = False
            self._degrading[key] = degrading
            prefix = key.removesuffix("_signal")
            drop_key = f"{prefix}_signal_drop"
            warning_key = f"{prefix}_signal_degrading"
            readings[drop_key] = Reading(
                drop_key,
                "optical_signal_drop",
                round(drop, 2),
                label=signal.label,
                unit="dB",
                state_class="measurement",
                enabled=False,
                diagnostic=True,
            )
            readings[warning_key] = Reading(
                warning_key,
                "optical_signal_degrading",
                degrading,
                label=signal.label,
                binary=True,
                device_class="problem",
            )
        return replace(data, readings=readings)

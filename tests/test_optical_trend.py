"""Tests for optical receive-power trend detection."""

from unittest import TestCase

from custom_components.telekom_home_box.metrics import GatewayData, Reading
from custom_components.telekom_home_box.optical_trend import OpticalTrendTracker

SIGNAL = "optical_phy1_signal"
DROP = "optical_phy1_signal_drop"
WARNING = "optical_phy1_signal_degrading"


def sample(signal=-20.0, *, link=True, uptime=None, reboots=None):
    """Build a sample without a router connection."""
    readings = {}
    if signal is not None:
        readings[SIGNAL] = Reading(SIGNAL, "optical_signal", signal, label="PHY1")
    if link is not None:
        readings["optical_phy1_link"] = Reading("optical_phy1_link", "optical_link", link)
    for key, value in (("uptime", uptime), ("reboots", reboots)):
        if value is not None:
            readings[key] = Reading(key, key, value)
    return GatewayData(readings, "test", "test", None)


class OpticalTrendTests(TestCase):
    """Check smoothing, hysteresis and interruption handling."""

    def test_sustained_drop_stays_latched_until_recovery(self):
        tracker = OpticalTrendTracker(660)
        for i in range(40):
            result = tracker.update(sample(-20 if i < 10 else -23), i * 180)
            if i >= 16:
                self.assertIs(result.readings[WARNING].value, True)
                self.assertEqual(result.readings[DROP].value, 3)
        for i in range(40, 43):
            result = tracker.update(sample(-20.5), i * 180)
        self.assertIs(result.readings[WARNING].value, False)

    def test_temporary_stronger_signal_and_manual_refresh(self):
        tracker = OpticalTrendTracker(660)
        for i in range(30):
            result = tracker.update(sample(-17 if i < 2 else -20), i * 180)
            if WARNING in result.readings:
                self.assertIs(result.readings[WARNING].value, False)
        tracker = OpticalTrendTracker(660)
        for i in range(20):
            tracker.update(sample(), i * 180)
        for offset in (2, 4):
            result = tracker.update(sample(-23), 19 * 180 + offset)
            self.assertIs(result.readings[WARNING].value, False)

    def test_missing_down_and_gap_reset_baseline(self):
        for interruption in (sample(None), sample(-25, link=False)):
            tracker = OpticalTrendTracker(660)
            for i in range(8):
                tracker.update(sample(), i * 180)
            tracker.update(interruption, 1440)
            result = tracker.update(sample(-25), 1620)
            self.assertNotIn(DROP, result.readings)
        tracker = OpticalTrendTracker(660)
        for i in range(8):
            tracker.update(sample(), i * 180)
        self.assertNotIn(DROP, tracker.update(sample(-25), 2200).readings)

    def test_short_gap_preserves_baseline(self):
        tracker = OpticalTrendTracker(660)
        for i in range(10):
            tracker.update(sample(), i * 180)
        for i in (11, 12, 13):
            result = tracker.update(sample(-23), i * 180)
        self.assertIs(result.readings[WARNING].value, True)

    def test_reboot_resets_even_when_signal_remains(self):
        tracker = OpticalTrendTracker(660)
        for i in range(10):
            tracker.update(sample(uptime=5000 + i, reboots=1), i * 180)
        result = tracker.update(sample(-25, uptime=5, reboots=2), 1800)
        self.assertNotIn(DROP, result.readings)

    def test_alarm_expires_and_explicit_reset(self):
        tracker = OpticalTrendTracker(660)
        for i in range(10):
            tracker.update(sample(), i * 180)
        for i in range(10, 14):
            result = tracker.update(sample(-23), i * 180)
        self.assertIs(result.readings[WARNING].value, True)
        # Keep samples within the maximum gap until the alarm expires.
        for t in range(2500, 90000, 600):
            result = tracker.update(sample(-23), t)
        self.assertNotIn(WARNING, result.readings)
        self.assertNotIn(WARNING, tracker._alarms)
        tracker.reset()
        self.assertNotIn(DROP, tracker.update(sample(-23), 100000).readings)

    def test_interfaces_are_independent(self):
        tracker = OpticalTrendTracker(660)
        for i in range(10):
            data = sample(-20 if i < 6 else -23)
            data.readings["optical_phy2_signal"] = Reading(
                "optical_phy2_signal", "optical_signal", -18, label="PHY2"
            )
            result = tracker.update(data, i * 180)
        self.assertIs(result.readings[WARNING].value, True)
        self.assertIs(result.readings["optical_phy2_signal_degrading"].value, False)

    def test_alarm_survives_login_cooldown(self):
        for interval in (60, 180):
            with self.subTest(interval=interval):
                tracker = OpticalTrendTracker(3 * interval + 600 + 120)
                count = 1800 // interval
                for i in range(count):
                    tracker.update(sample(), i * interval)
                for i in range(count, count + 3):
                    result = tracker.update(sample(-23), i * interval)
                self.assertIs(result.readings[WARNING].value, True)
                last_time = (count + 2) * interval
                result = tracker.update(sample(-23), last_time + 600 + 2 * interval + 120)
                self.assertIs(result.readings[WARNING].value, True)

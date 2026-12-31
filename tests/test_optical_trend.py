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

    def test_sustained_drop_and_recovery(self):
        tracker = OpticalTrendTracker(600)
        for i, value in enumerate([-20, -20, -20, -22.5, -22.5, -22.5]):
            result = tracker.update(sample(value), i * 300)
        self.assertEqual(result.readings[DROP].value, 2.5)
        self.assertIs(result.readings[WARNING].value, True)
        for i in range(6, 9):
            result = tracker.update(sample(-21.5), i * 300)
        self.assertEqual(result.readings[DROP].value, 1.5)
        self.assertIs(result.readings[WARNING].value, True)
        for i in range(9, 12):
            result = tracker.update(sample(-20.5), i * 300)
        self.assertEqual(result.readings[DROP].value, 0.5)
        self.assertIs(result.readings[WARNING].value, False)

    def test_single_outlier_does_not_trigger(self):
        tracker = OpticalTrendTracker(600)
        for i, value in enumerate([-20, -20, -20, -20, -20, -25, -20]):
            result = tracker.update(sample(value), i * 300)
        self.assertEqual(result.readings[DROP].value, 0)
        self.assertIs(result.readings[WARNING].value, False)

    def test_insufficient_time_or_samples(self):
        tracker = OpticalTrendTracker(600)
        for i in range(6):
            result = tracker.update(sample(-20 - i), i * 30)
        self.assertNotIn(DROP, result.readings)
        self.assertNotIn(WARNING, result.readings)

    def test_missing_down_and_gap_reset_baseline(self):
        for interruption in (sample(None), sample(-25, link=False)):
            tracker = OpticalTrendTracker(600)
            for i in range(6):
                tracker.update(sample(), i * 300)
            tracker.update(interruption, 1800)
            result = tracker.update(sample(-25), 2100)
            self.assertNotIn(DROP, result.readings)
        tracker = OpticalTrendTracker(600)
        for i in range(6):
            tracker.update(sample(), i * 300)
        self.assertNotIn(DROP, tracker.update(sample(-25), 4000).readings)

    def test_reboot_resets_even_when_signal_remains(self):
        tracker = OpticalTrendTracker(600)
        for i in range(6):
            tracker.update(sample(uptime=5000 + i, reboots=1), i * 300)
        result = tracker.update(sample(-25, uptime=5, reboots=2), 1800)
        self.assertNotIn(DROP, result.readings)

    def test_window_expires_and_explicit_reset(self):
        tracker = OpticalTrendTracker(600)
        for i in range(20):
            result = tracker.update(sample(-20 if i < 3 else -23), i * 300)
        self.assertEqual(result.readings[DROP].value, 0)
        tracker.reset()
        self.assertNotIn(DROP, tracker.update(sample(-23), 6000).readings)

    def test_interfaces_are_independent(self):
        tracker = OpticalTrendTracker(600)
        for i in range(6):
            data = sample(-20 if i < 3 else -23)
            data.readings["optical_phy2_signal"] = Reading(
                "optical_phy2_signal", "optical_signal", -18, label="PHY2"
            )
            result = tracker.update(data, i * 300)
        self.assertIs(result.readings[WARNING].value, True)
        self.assertIs(result.readings["optical_phy2_signal_degrading"].value, False)

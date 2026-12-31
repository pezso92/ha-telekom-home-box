"""Tests for primary WAN rate calculation."""

from unittest import TestCase

from custom_components.telekom_home_box.metrics import GatewayData, Reading
from custom_components.telekom_home_box.traffic import TrafficRateTracker


def sample(received=0, sent=0, *, state="primary", uptime=None, reboots=None):
    """Build a gateway sample without contacting a router."""
    values = {
        "internet_connection": state,
        "internet_received": received,
        "internet_sent": sent,
        "uptime": uptime,
        "reboots": reboots,
    }
    return GatewayData(
        {key: Reading(key, key, value) for key, value in values.items() if value is not None},
        "test",
        "test",
        None,
    )


class TrafficRateTests(TestCase):
    """Exercise counter resets, gaps and timing."""

    def test_rates_use_elapsed_time_and_large_integer_deltas(self):
        tracker = TrafficRateTracker()
        base = 2**60
        first = tracker.update(sample(base, base), 10)
        self.assertNotIn("internet_received_rate", first.readings)
        second = tracker.update(sample(base + 25_000_000, base + 2_500_000), 12)
        self.assertEqual(second.readings["internet_received_rate"].value, 100)
        self.assertEqual(second.readings["internet_sent_rate"].value, 10)
        self.assertEqual(second.readings["internet_received_rate"].unit, "Mbit/s")
        self.assertNotIn("internet_received_rate", first.readings)

    def test_counter_reset_is_independent_per_direction(self):
        tracker = TrafficRateTracker()
        tracker.update(sample(500, 100), 1)
        result = tracker.update(sample(10, 200), 2)
        self.assertNotIn("internet_received_rate", result.readings)
        self.assertGreater(result.readings["internet_sent_rate"].value, 0)
        self.assertIn("internet_received_rate", tracker.update(sample(20, 200), 3).readings)

    def test_missing_counter_requires_new_baseline(self):
        tracker = TrafficRateTracker()
        tracker.update(sample(10, 10), 1)
        tracker.update(sample(None, 20), 2)
        result = tracker.update(sample(40, 30), 3)
        self.assertNotIn("internet_received_rate", result.readings)
        self.assertIn("internet_sent_rate", result.readings)

    def test_wan_switch_discards_baseline(self):
        tracker = TrafficRateTracker()
        tracker.update(sample(10, 10), 1)
        tracker.update(sample(20, 20, state="backup"), 2)
        result = tracker.update(sample(30, 30), 3)
        self.assertNotIn("internet_received_rate", result.readings)
        self.assertIn("internet_received_rate", tracker.update(sample(40, 40), 4).readings)

    def test_restart_discards_both_rates(self):
        for before, after in (
            ({"uptime": 100}, {"uptime": 5}),
            ({"reboots": 2}, {"reboots": 3}),
        ):
            tracker = TrafficRateTracker()
            tracker.update(sample(10, 10, **before), 1)
            result = tracker.update(sample(20, 20, **after), 2)
            self.assertNotIn("internet_received_rate", result.readings)
            self.assertNotIn("internet_sent_rate", result.readings)

    def test_nonpositive_time_and_manual_reset(self):
        tracker = TrafficRateTracker()
        tracker.update(sample(10, 10), 2)
        result = tracker.update(sample(20, 20), 2)
        self.assertNotIn("internet_received_rate", result.readings)
        tracker.reset()
        result = tracker.update(sample(30, 30), 3)
        self.assertNotIn("internet_received_rate", result.readings)

    def test_zero_traffic_is_valid(self):
        tracker = TrafficRateTracker()
        tracker.update(sample(10, 10), 1)
        result = tracker.update(sample(10, 10), 2)
        self.assertEqual(result.readings["internet_received_rate"].value, 0)
        self.assertEqual(result.readings["internet_sent_rate"].value, 0)

    def test_unknown_connection_and_invalid_values(self):
        tracker = TrafficRateTracker()
        tracker.update(sample(True, -1), 1)
        result = tracker.update(sample(10, 10), 2)
        self.assertNotIn("internet_received_rate", result.readings)
        tracker.update(sample(20, 20, state=None), 3)
        result = tracker.update(sample(30, 30), 4)
        self.assertNotIn("internet_sent_rate", result.readings)

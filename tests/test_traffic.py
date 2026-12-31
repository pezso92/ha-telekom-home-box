"""Tests for primary WAN rate calculation."""

from unittest import TestCase

from custom_components.telekom_home_box.metrics import GatewayData, Reading
from custom_components.telekom_home_box.traffic import TrafficRateTracker


def sample(received=0, sent=0, *, state="primary", uptime=None, reboots=None, **extra):
    """Build a gateway sample without contacting a router."""
    values = {
        "internet_connection": state,
        "internet_received": received,
        "internet_sent": sent,
        "uptime": uptime,
        "reboots": reboots,
        **extra,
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
        second = tracker.update(sample(base + 375_000_000, base + 37_500_000), 40)
        self.assertEqual(second.readings["internet_received_rate"].value, 100)
        self.assertEqual(second.readings["internet_sent_rate"].value, 10)
        self.assertEqual(second.readings["internet_received_rate"].unit, "Mbit/s")

    def test_counter_reset_is_independent_per_direction(self):
        tracker = TrafficRateTracker()
        tracker.update(sample(500, 100), 0)
        result = tracker.update(sample(10, 200), 60)
        self.assertNotIn("internet_received_rate", result.readings)
        self.assertGreater(result.readings["internet_sent_rate"].value, 0)
        self.assertIn("internet_received_rate", tracker.update(sample(20, 200), 120).readings)

    def test_missing_counter_and_wan_switch(self):
        tracker = TrafficRateTracker()
        tracker.update(sample(10, 10), 0)
        tracker.update(sample(None, 20), 60)
        result = tracker.update(sample(40, 30), 120)
        self.assertNotIn("internet_received_rate", result.readings)
        self.assertIn("internet_sent_rate", result.readings)
        tracker.update(sample(50, 40, state="backup"), 180)
        self.assertNotIn("internet_sent_rate", tracker.update(sample(60, 50), 240).readings)

    def test_restart_discards_both_rates(self):
        for before, after in (
            ({"uptime": 100}, {"uptime": 5}),
            ({"reboots": 2}, {"reboots": 3}),
        ):
            tracker = TrafficRateTracker()
            tracker.update(sample(10, 10, **before), 0)
            result = tracker.update(sample(20, 20, **after), 60)
            self.assertNotIn("internet_received_rate", result.readings)
            self.assertNotIn("internet_sent_rate", result.readings)

    def test_daily_fallback_midnight_and_source_change(self):
        tracker = TrafficRateTracker()
        tracker.update(sample(None, None, internet_received_today=100), 0)
        result = tracker.update(sample(None, None, internet_received_today=333_000_100), 60)
        self.assertEqual(result.readings["internet_received_rate"].value, 44.4)
        result = tracker.update(sample(None, None, internet_received_today=20), 120)
        self.assertNotIn("internet_received_rate", result.readings)
        result = tracker.update(sample(None, None, internet_received_today=60), 180)
        self.assertIn("internet_received_rate", result.readings)
        self.assertNotIn("internet_received_rate", tracker.update(sample(1000), 240).readings)

    def test_rapid_refresh_keeps_baseline_and_previous_rate(self):
        tracker = TrafficRateTracker()
        tracker.update(sample(0, 0), 0)
        self.assertNotIn("internet_received_rate", tracker.update(sample(0, 0), 2).readings)
        rate = tracker.update(sample(375_000_000, 0), 30).readings["internet_received_rate"]
        self.assertEqual(rate.value, 100)
        self.assertEqual(
            tracker.update(sample(375_000_000, 0), 32).readings["internet_received_rate"].value, 100
        )
        self.assertEqual(
            tracker.update(sample(750_000_000, 0), 60).readings["internet_received_rate"].value, 100
        )

    def test_read_time_preferred_to_completion_time(self):
        from dataclasses import replace

        tracker = TrafficRateTracker()
        tracker.update(replace(sample(0, 0), traffic_sample_time=100), 115)
        result = tracker.update(replace(sample(750_000_000, 0), traffic_sample_time=160), 175)
        self.assertEqual(result.readings["internet_received_rate"].value, 100)

    def test_invalid_values_and_manual_reset(self):
        tracker = TrafficRateTracker()
        tracker.update(sample(True, -1), 0)
        self.assertNotIn("internet_received_rate", tracker.update(sample(10, 10), 60).readings)
        tracker.reset()
        self.assertNotIn("internet_sent_rate", tracker.update(sample(20, 20), 120).readings)

"""Evidence-backed JustMarkets MT5 demo research feed profile tests."""
from __future__ import annotations

import unittest

from kaito_research.features.types import FeatureRefusal
from kaito_research.mt5_feed_profiles import JUSTMARKETS_DEMO, justmarkets_demo_instrument
from kaito_research.mt5_ingestion import fetch_justmarkets_mt5_fvg_analysis


class JustMarketsMT5FeedProfileTests(unittest.TestCase):
    def test_profile_carries_verified_identity_and_bid_semantics(self):
        profile = JUSTMARKETS_DEMO
        self.assertEqual(profile.broker, "Just Global Markets Ltd.")
        self.assertEqual(profile.server, "JustMarkets-Demo")
        self.assertEqual(profile.account_environment, "demo")
        self.assertIsNone(profile.server_utc_offset_minutes)
        self.assertEqual(profile.price_semantics, "Bid OHLC")
        self.assertTrue(profile.identity_evidence)
        self.assertTrue(profile.server_offset_evidence)
        self.assertTrue(profile.price_semantics_evidence)

    def test_symbols_preserve_raw_suffix_and_normalize_for_analysis(self):
        eur = justmarkets_demo_instrument("EURUSD.s", role="traded")
        gbp = justmarkets_demo_instrument("GBPUSD.s", role="reference")
        self.assertEqual((eur.raw_symbol, eur.normalized_symbol), ("EURUSD.s", "EURUSD"))
        self.assertEqual((gbp.raw_symbol, gbp.normalized_symbol), ("GBPUSD.s", "GBPUSD"))
        self.assertEqual(eur.broker_feed, JUSTMARKETS_DEMO.broker_feed)

    def test_profile_resolves_only_validated_seasonal_windows(self):
        self.assertEqual(JUSTMARKETS_DEMO.offset_for_window(
            "2025-03-03T00:00:00", "2025-03-28T00:00:00"), 120)
        self.assertEqual(JUSTMARKETS_DEMO.offset_for_window(
            "2025-04-01T00:00:00", "2025-05-15T00:00:00"), 180)

    def test_profile_rejects_transition_crossing_and_unverified_dates(self):
        with self.assertRaises(FeatureRefusal):
            JUSTMARKETS_DEMO.offset_for_window(
                "2025-03-29T00:00:00", "2025-04-01T00:00:00")
        with self.assertRaises(FeatureRefusal):
            JUSTMARKETS_DEMO.offset_for_window(
                "2025-06-01T00:00:00", "2025-06-02T00:00:00")

    def test_analysis_entry_point_uses_validated_justmarkets_profile(self):
        class FakeClient:
            def __init__(self):
                self.kwargs = None

            def get_chart_history(self, **kwargs):
                self.kwargs = kwargs
                return {
                    "ok": True,
                    "symbol": "EURUSD.s",
                    "period": "H1",
                    "history": [
                        {"time": f"2025-04-01T{hour:02d}:00:00", "open": 1.0,
                         "high": 1.2, "low": 0.8, "close": 1.1,
                         "tick_volume": 10, "spread": 5}
                        for hour in range(8, 14)
                    ],
                }

        fake = FakeClient()
        output = fetch_justmarkets_mt5_fvg_analysis(
            raw_symbol="EURUSD.s", role="traded", timeframe="H1",
            datetime_from="2025-04-01T08:00:00",
            datetime_to="2025-04-01T14:00:00", client=fake,
        )
        ingestion = output["ingestion"]
        self.assertEqual(fake.kwargs["symbol"], "EURUSD.s")
        self.assertEqual(ingestion["instrument"]["normalized_symbol"], "EURUSD")
        self.assertEqual(ingestion["instrument"]["broker_feed"], JUSTMARKETS_DEMO.broker_feed)
        self.assertEqual(ingestion["server_utc_offset_minutes"], 180)
        self.assertEqual(ingestion["price_semantics"], "Bid OHLC")
        self.assertEqual(len(ingestion["source_bars"]), 6)

    def test_analysis_splits_market_gaps_without_interpolating(self):
        class FakeClient:
            def get_chart_history(self, **kwargs):
                hours = [8, 9, 10, 12, 13, 14]
                return {
                    "ok": True,
                    "symbol": "EURUSD.s",
                    "period": "H1",
                    "history": [
                        {"time": f"2025-04-01T{hour:02d}:00:00", "open": 1.0,
                         "high": 1.2, "low": 0.8, "close": 1.1,
                         "tick_volume": 10, "spread": 5}
                        for hour in hours
                    ],
                }

        output = fetch_justmarkets_mt5_fvg_analysis(
            raw_symbol="EURUSD.s", role="traded", timeframe="H1",
            datetime_from="2025-04-01T08:00:00",
            datetime_to="2025-04-01T15:00:00", client=FakeClient(),
        )
        self.assertEqual(output["bars_considered"], 6)
        self.assertEqual(output["market_gap_handling"]["continuous_run_count"], 2)
        self.assertEqual(output["market_gap_handling"]["inter_run_gap_count"], 1)
        self.assertEqual(
            [row["bar_count"] for row in output["market_gap_handling"]["runs"]],
            [3, 3],
        )
        self.assertEqual(len(output["ingestion"]["source_bars"]), 6)

    def test_unknown_symbols_fail_closed(self):
        with self.assertRaises(FeatureRefusal):
            justmarkets_demo_instrument("XAUUSD.s", role="traded")

    def test_blank_role_fails_closed(self):
        with self.assertRaises(FeatureRefusal):
            justmarkets_demo_instrument("EURUSD.s", role="  ")


if __name__ == "__main__":
    unittest.main()

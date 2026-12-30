"""Evidence-backed Exness MT5 research feed profile tests."""
from __future__ import annotations

import unittest

from kaito_research.features.types import FeatureRefusal
from kaito_research.mt5_ingestion import fetch_exness_mt5_fvg_analysis
from kaito_research.mt5_feed_profiles import (
    EXNESS_KE_STANDARD_DEMO,
    exness_ke_standard_demo_instrument,
)


class ExnessMT5FeedProfileTests(unittest.TestCase):
    def test_profile_carries_explicit_identity_and_data_semantics(self):
        profile = EXNESS_KE_STANDARD_DEMO
        self.assertEqual(profile.broker, "Exness (KE) Limited")
        self.assertEqual(profile.server, "ExnessKE-MT5Trial10")
        self.assertEqual(profile.account_environment, "demo")
        self.assertEqual(profile.server_utc_offset_minutes, 0)
        self.assertEqual(profile.price_semantics, "Bid OHLC")
        self.assertTrue(profile.identity_evidence)
        self.assertTrue(profile.server_offset_evidence)
        self.assertTrue(profile.price_semantics_evidence)

    def test_approved_symbols_keep_raw_and_normalized_names(self):
        eur = exness_ke_standard_demo_instrument("EURUSDm", role="traded")
        gbp = exness_ke_standard_demo_instrument("GBPUSDm", role="reference")
        self.assertEqual((eur.raw_symbol, eur.normalized_symbol), ("EURUSDm", "EURUSD"))
        self.assertEqual((gbp.raw_symbol, gbp.normalized_symbol), ("GBPUSDm", "GBPUSD"))
        self.assertEqual(eur.broker_feed, EXNESS_KE_STANDARD_DEMO.broker_feed)
        self.assertEqual(gbp.broker_feed, EXNESS_KE_STANDARD_DEMO.broker_feed)

    def test_default_analysis_entry_point_uses_approved_exness_profile(self):
        class FakeClient:
            def __init__(self):
                self.kwargs = None

            def get_chart_history(self, **kwargs):
                self.kwargs = kwargs
                return {
                    "ok": True,
                    "symbol": "EURUSDm",
                    "period": "H1",
                    "history": [
                        {"time": f"2025-04-01T{hour:02d}:00:00", "open": 1.0,
                         "high": 1.2, "low": 0.8, "close": 1.1,
                         "tick_volume": 10, "spread": 5}
                        for hour in range(8, 14)
                    ],
                }

        fake = FakeClient()
        output = fetch_exness_mt5_fvg_analysis(
            raw_symbol="EURUSDm", role="traded", timeframe="H1",
            datetime_from="2025-04-01T08:00:00",
            datetime_to="2025-04-01T14:00:00", client=fake,
        )
        ingestion = output["ingestion"]
        self.assertEqual(fake.kwargs["symbol"], "EURUSDm")
        self.assertEqual(ingestion["instrument"]["normalized_symbol"], "EURUSD")
        self.assertEqual(ingestion["instrument"]["broker_feed"], EXNESS_KE_STANDARD_DEMO.broker_feed)
        self.assertEqual(ingestion["server_utc_offset_minutes"], 0)
        self.assertEqual(ingestion["price_semantics"], "Bid OHLC")
        self.assertEqual(len(ingestion["source_bars"]), 6)

    def test_default_analysis_entry_point_rejects_unapproved_symbol(self):
        with self.assertRaises(FeatureRefusal):
            fetch_exness_mt5_fvg_analysis(
                raw_symbol="XAUUSDm", role="traded", timeframe="H1",
                datetime_from="2025-04-01T08:00:00",
                datetime_to="2025-04-01T14:00:00",
                client=object(),
            )

    def test_unknown_symbols_fail_closed(self):
        with self.assertRaises(FeatureRefusal):
            exness_ke_standard_demo_instrument("XAUUSDm", role="traded")

    def test_blank_role_fails_closed(self):
        with self.assertRaises(FeatureRefusal):
            exness_ke_standard_demo_instrument("EURUSDm", role="  ")


if __name__ == "__main__":
    unittest.main()

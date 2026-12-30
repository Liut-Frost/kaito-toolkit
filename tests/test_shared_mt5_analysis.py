"""Shared MT5 analysis contract tests across independent broker feeds."""
from __future__ import annotations

import unittest

from kaito_research.mt5_feed_profiles import (
    EXNESS_KE_STANDARD_DEMO,
    JUSTMARKETS_DEMO,
)
from kaito_research.mt5_ingestion import fetch_profiled_mt5_fvg_analysis


class SharedMT5AnalysisTests(unittest.TestCase):
    def test_brokers_share_pipeline_without_merging_provenance(self):
        class FakeClient:
            def __init__(self, symbol):
                self.symbol = symbol

            def get_chart_history(self, **kwargs):
                self.asserted_symbol = kwargs["symbol"]
                return {
                    "ok": True,
                    "symbol": self.symbol,
                    "period": "H1",
                    "history": [
                        {
                            "time": f"2025-04-01T{hour:02d}:00:00",
                            "open": 1.1000,
                            "high": 1.1010,
                            "low": 1.0990,
                            "close": 1.1005,
                            "tick_volume": 10,
                            "spread": 5,
                        }
                        for hour in (8, 9, 11, 12)
                    ],
                }

        exness = fetch_profiled_mt5_fvg_analysis(
            profile=EXNESS_KE_STANDARD_DEMO,
            raw_symbol="EURUSDm",
            role="traded",
            timeframe="H1",
            datetime_from="2025-04-01T08:00:00",
            datetime_to="2025-04-01T13:00:00",
            client=FakeClient("EURUSDm"),
        )
        justmarkets = fetch_profiled_mt5_fvg_analysis(
            profile=JUSTMARKETS_DEMO,
            raw_symbol="EURUSD.s",
            role="traded",
            timeframe="H1",
            datetime_from="2025-04-01T08:00:00",
            datetime_to="2025-04-01T13:00:00",
            client=FakeClient("EURUSD.s"),
        )

        ex_ingestion = exness["ingestion"]
        jm_ingestion = justmarkets["ingestion"]
        self.assertEqual(ex_ingestion["instrument"]["normalized_symbol"], "EURUSD")
        self.assertEqual(jm_ingestion["instrument"]["normalized_symbol"], "EURUSD")
        self.assertEqual(ex_ingestion["instrument"]["raw_symbol"], "EURUSDm")
        self.assertEqual(jm_ingestion["instrument"]["raw_symbol"], "EURUSD.s")
        self.assertNotEqual(
            ex_ingestion["instrument"]["broker_feed"],
            jm_ingestion["instrument"]["broker_feed"],
        )
        self.assertEqual(ex_ingestion["server_utc_offset_minutes"], 0)
        self.assertEqual(jm_ingestion["server_utc_offset_minutes"], 180)
        self.assertEqual(exness["market_gap_handling"]["continuous_run_count"], 2)
        self.assertEqual(justmarkets["market_gap_handling"]["continuous_run_count"], 2)
        self.assertEqual(exness["bars_considered"], 4)
        self.assertEqual(justmarkets["bars_considered"], 4)
        ex_ids = {row["bar_id"] for row in ex_ingestion["source_bars"]}
        jm_ids = {row["bar_id"] for row in jm_ingestion["source_bars"]}
        self.assertTrue(ex_ids.isdisjoint(jm_ids))


if __name__ == "__main__":
    unittest.main()

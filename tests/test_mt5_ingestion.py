"""MT5 MCP history normalization and lineage integration tests."""
from __future__ import annotations

import json
import unittest
from datetime import timedelta

from kaito_research.features.types import FeatureRefusal, Instrument
from kaito_research.mt5_ingestion import (
    build_mt5_fvg_analysis_records,
    fetch_mt5_fvg_analysis,
    ingest_mt5_chart_history,
)


EUR = Instrument("EURUSDm", "EURUSD", "Exness demo feed (fixture)", "traded")


def payload_from_bars(bars):
    history = []
    for bar in bars:
        history.append({
            "time": bar.open_time.replace(tzinfo=None).isoformat(),
            "open": bar.open,
            "high": bar.high,
            "low": bar.low,
            "close": bar.close,
            "tick_volume": 123,
            "spread": 6,
        })
    return {"ok": True, "symbol": "EURUSDm", "period": "H1", "history": history}


class MT5IngestionTests(unittest.TestCase):
    def setUp(self):
        from tests.feature_fixtures import h1
        self.source_bars = (
            h1(EUR, 0, 9, 10, 8, 9),
            h1(EUR, 1, 9, 14, 9, 13),
            h1(EUR, 2, 13, 15, 12, 14),
            h1(EUR, 3, 14, 16, 11, 15),
            h1(EUR, 4, 17.5, 18, 17, 17.5),
            h1(EUR, 5, 17.5, 18, 16, 16.5),
        )
        self.payload = payload_from_bars(self.source_bars)

    def ingest(self, payload=None, **kwargs):
        return ingest_mt5_chart_history(
            self.payload if payload is None else payload,
            instrument=EUR,
            timeframe="H1",
            server_utc_offset_minutes=0,
            server_offset_evidence="explicit fixture: UTC offset independently established",
            **kwargs,
        )

    def test_mt5_rows_become_valid_bars_and_keep_raw_source_metadata(self):
        batch = self.ingest()
        self.assertEqual(len(batch.bars), 6)
        self.assertEqual(batch.bars[0].open_time.utcoffset(), timedelta(0))
        self.assertEqual(batch.bars[0].close_time - batch.bars[0].open_time, timedelta(hours=1))
        self.assertEqual(batch.source_rows[0]["raw_mt5_time"], "2025-04-01T08:00:00")
        self.assertEqual(batch.source_rows[0]["tick_volume"], 123)
        self.assertEqual(batch.source_rows[0]["spread"], 6)
        self.assertEqual(batch.source_rows[0]["open"], 9.0)
        self.assertEqual(batch.source_rows[0]["high"], 10.0)
        self.assertEqual(batch.source_rows[0]["raw_open_time_with_offset"], batch.bars[0].raw_open_time)

    def test_fvg_output_from_mt5_batch_keeps_lineage_and_feed_provenance(self):
        batch = self.ingest()
        output = build_mt5_fvg_analysis_records(
            batch, cutoff=None, price_semantics="Bid OHLC"
        )
        decoded = json.loads(json.dumps(output))
        self.assertEqual(decoded["schema"], "kaito.fvg_series_analysis_output.v1")
        self.assertEqual(decoded["fvg_count"], 2)
        self.assertEqual(decoded["ingestion"]["source"], "MetaTrader 5 MCP get_chart_history")
        self.assertEqual(decoded["ingestion"]["instrument"]["broker_feed"], EUR.broker_feed)
        self.assertEqual(decoded["ingestion"]["price_semantics"], "Bid OHLC")
        self.assertEqual(len(decoded["ingestion"]["source_bars"]), 6)
        for observation in decoded["observations"]:
            parent_id = observation["fvg"]["fvg_id"]
            for touch in observation["midpoint_touches"]:
                self.assertEqual(touch["fvg_id"], parent_id)
                self.assertFalse(touch["is_entry"])

    def test_fetch_orchestrator_connects_mt5_history_to_fvg_output(self):
        class FakeClient:
            def __init__(self):
                self.kwargs = None

            def get_chart_history(self, **kwargs):
                self.kwargs = kwargs
                return self_payload

        self_payload = self.payload
        fake = FakeClient()
        output = fetch_mt5_fvg_analysis(
            instrument=EUR,
            timeframe="H1",
            datetime_from="2025-04-01T08:00:00",
            datetime_to="2025-04-01T14:00:00",
            server_utc_offset_minutes=0,
            server_offset_evidence="explicit fixture offset",
            price_semantics="Bid OHLC",
            client=fake,
        )
        self.assertEqual(fake.kwargs["symbol"], "EURUSDm")
        self.assertEqual(fake.kwargs["period"], "H1")
        self.assertEqual(output["fvg_count"], 2)
        self.assertEqual(output["ingestion"]["source_bars"][0]["raw_mt5_time"], "2025-04-01T08:00:00")

    def test_unknown_price_semantics_stays_unknown(self):
        batch = self.ingest()
        output = build_mt5_fvg_analysis_records(batch, cutoff=None, price_semantics=None)
        self.assertIsNone(output["ingestion"]["price_semantics"])
        self.assertTrue(all(item["fvg"]["price_semantics"] is None for item in output["observations"]))

    def test_missing_offset_evidence_is_refused(self):
        with self.assertRaises(FeatureRefusal):
            ingest_mt5_chart_history(
                self.payload, instrument=EUR, timeframe="H1",
                server_utc_offset_minutes=0, server_offset_evidence=""
            )

    def test_wrong_symbol_or_period_is_refused(self):
        wrong = dict(self.payload, symbol="GBPUSDm")
        with self.assertRaises(FeatureRefusal):
            self.ingest(wrong)

    def test_duplicate_source_timestamp_is_refused(self):
        duplicate = dict(self.payload, history=self.payload["history"] + [self.payload["history"][0]])
        with self.assertRaises(FeatureRefusal):
            self.ingest(duplicate)

    def test_timezone_aware_source_time_is_not_silently_reinterpreted(self):
        changed = json.loads(json.dumps(self.payload))
        changed["history"][0]["time"] += "+00:00"
        with self.assertRaises(FeatureRefusal):
            self.ingest(changed)

    def test_missing_or_invalid_ohlc_is_refused(self):
        changed = json.loads(json.dumps(self.payload))
        changed["history"][0]["high"] = 1
        with self.assertRaises(FeatureRefusal):
            self.ingest(changed)


if __name__ == "__main__":
    unittest.main()

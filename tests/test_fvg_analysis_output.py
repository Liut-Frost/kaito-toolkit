"""Analysis-output serialization preserves FVG parent/child lineage."""
from __future__ import annotations

import json
import unittest

from tests.feature_fixtures import EUR, cutoff_from, h1
from kaito_research.analysis_output import build_fvg_analysis_records
from kaito_research.features import fvg_at


class FVGAnalysisOutputTests(unittest.TestCase):
    def test_json_output_keeps_parent_id_on_every_touch(self):
        bars = (
            h1(EUR, 1, 9, 10, 8, 9),
            h1(EUR, 2, 9, 14, 9, 13),
            h1(EUR, 3, 13, 15, 12, 14),
            h1(EUR, 4, 14, 14, 11, 12),
            h1(EUR, 5, 12, 13, 10, 11),
        )
        gap = fvg_at(*bars[:3], cutoff=None)
        output = build_fvg_analysis_records(
            gap, bars, timeframe="H1", cutoff=None, price_semantics="Bid OHLC"
        )
        # The result can be persisted as ordinary JSON without custom encoders.
        decoded = json.loads(json.dumps(output))
        parent_id = decoded["fvg"]["fvg_id"]
        self.assertEqual(decoded["schema"], "kaito.fvg_analysis_output.v1")
        self.assertEqual(len(decoded["midpoint_touches"]), 2)
        self.assertTrue(all(row["fvg_id"] == parent_id for row in decoded["midpoint_touches"]))
        self.assertEqual(len({row["touch_id"] for row in decoded["midpoint_touches"]}), 2)
        self.assertTrue(all(row["is_entry"] is False for row in decoded["midpoint_touches"]))
        self.assertEqual(
            decoded["midpoint_touches"][0]["source_bar_ids"],
            list(gap.bar_ids + (bars[3].bar_id,)),
        )
        self.assertEqual(
            decoded["midpoint_touches"][1]["source_bar_ids"],
            list(gap.bar_ids + (bars[4].bar_id,)),
        )

    def test_unknown_price_semantics_remains_unknown(self):
        bars = (
            h1(EUR, 1, 9, 10, 8, 9),
            h1(EUR, 2, 9, 14, 9, 13),
            h1(EUR, 3, 13, 15, 12, 14),
            h1(EUR, 4, 14, 14, 11, 12),
        )
        gap = fvg_at(*bars[:3], cutoff=None)
        output = build_fvg_analysis_records(gap, bars, timeframe="H1", cutoff=None)
        self.assertIsNone(output["fvg"]["price_semantics"])


if __name__ == "__main__":
    unittest.main()



class FVGSeriesAnalysisOutputTests(unittest.TestCase):
    def test_batch_output_emits_each_gap_and_exact_touch_parent(self):
        from kaito_research.analysis_output import build_fvg_series_analysis_records

        bars = (
            h1(EUR, 0, 9, 10, 8, 9),
            h1(EUR, 1, 9, 14, 9, 13),
            h1(EUR, 2, 13, 15, 12, 14),
            h1(EUR, 3, 14, 16, 11, 15),
            h1(EUR, 4, 17.5, 18, 17, 17.5),
            h1(EUR, 5, 17.5, 18, 16, 16.5),
        )
        output = build_fvg_series_analysis_records(
            bars, timeframe="H1", cutoff=None, price_semantics="Bid OHLC"
        )
        decoded = json.loads(json.dumps(output))
        self.assertEqual(decoded["schema"], "kaito.fvg_series_analysis_output.v1")
        self.assertEqual(decoded["fvg_count"], 2)
        first, second = decoded["observations"]
        first_id = first["fvg"]["fvg_id"]
        second_id = second["fvg"]["fvg_id"]
        self.assertNotEqual(first_id, second_id)
        self.assertEqual(len(first["midpoint_touches"]), 1)
        self.assertEqual(len(second["midpoint_touches"]), 1)
        self.assertEqual(first["midpoint_touches"][0]["fvg_id"], first_id)
        self.assertEqual(second["midpoint_touches"][0]["fvg_id"], second_id)
        self.assertEqual(first["midpoint_touches"][0]["bar_id"], bars[3].bar_id)
        self.assertEqual(second["midpoint_touches"][0]["bar_id"], bars[5].bar_id)
        self.assertFalse(first["midpoint_touches"][0]["is_entry"])
        self.assertFalse(second["midpoint_touches"][0]["is_entry"])

        # Batch output must be byte-for-byte equivalent in meaning to the
        # established per-gap lineage adapter, including every later touch.
        from kaito_research.analysis_output import build_fvg_analysis_records
        from kaito_research.features import fvg_at
        expected = []
        for index in range(2, len(bars)):
            gap = fvg_at(bars[index - 2], bars[index - 1], bars[index], cutoff=None)
            if gap is not None and gap.direction != "none":
                expected.append(build_fvg_analysis_records(
                    gap, bars, timeframe="H1", cutoff=None, price_semantics="Bid OHLC"
                ))
        self.assertEqual(decoded["observations"], expected)

    def test_cutoff_excludes_gaps_not_yet_formed(self):
        from kaito_research.analysis_output import build_fvg_series_analysis_records

        bars = (
            h1(EUR, 0, 9, 10, 8, 9),
            h1(EUR, 1, 9, 14, 9, 13),
            h1(EUR, 2, 13, 15, 12, 14),
            h1(EUR, 3, 14, 16, 11, 15),
            h1(EUR, 4, 17.5, 18, 17, 17.5),
            h1(EUR, 5, 17.5, 18, 16, 16.5),
        )
        output = build_fvg_series_analysis_records(
            bars, timeframe="H1", cutoff=cutoff_from(bars[3])
        )
        self.assertEqual(output["fvg_count"], 1)
        self.assertEqual(output["bars_considered"], 4)

    def test_empty_visible_prefix_emits_no_future_gap(self):
        from kaito_research.analysis_output import build_fvg_series_analysis_records

        bars = (
            h1(EUR, 0, 9, 10, 8, 9),
            h1(EUR, 1, 9, 14, 9, 13),
            h1(EUR, 2, 13, 15, 12, 14),
        )
        early_cutoff = cutoff_from(bars[0])
        output = build_fvg_series_analysis_records(
            bars, timeframe="H1", cutoff=early_cutoff
        )
        self.assertEqual(output["fvg_count"], 0)
        self.assertEqual(output["observations"], [])

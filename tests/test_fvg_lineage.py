"""Stable FVG identity and midpoint-touch foreign-key tests."""

from __future__ import annotations

import unittest
from dataclasses import replace

from tests.feature_fixtures import EUR, GBP, h1
from kaito_research.fvg_lineage import build_fvg_linkage
from kaito_research.features import FeatureRefusal, fvg_at


class FVGLineageTests(unittest.TestCase):
    def _eur_series(self):
        first = h1(EUR, 1, 9, 10, 8, 9)
        middle = h1(EUR, 2, 9, 14, 9, 13)
        formed = h1(EUR, 3, 13, 15, 12, 14)
        touch_1 = h1(EUR, 4, 14, 14, 11, 12)
        touch_2 = h1(EUR, 5, 12, 13, 10, 11)
        return first, middle, formed, touch_1, touch_2

    def test_each_touch_has_the_exact_parent_fvg_id(self):
        bars = self._eur_series()
        gap = fvg_at(*bars[:3], cutoff=None)
        result = build_fvg_linkage(gap, bars, timeframe="H1", cutoff=None, price_semantics="Bid OHLC")
        self.assertTrue(result.fvg.fvg_id.startswith("fvg_"))
        self.assertEqual(len(result.touches), 2)
        self.assertEqual({item.fvg_id for item in result.touches}, {result.fvg.fvg_id})
        self.assertEqual(len({item.touch_id for item in result.touches}), 2)
        self.assertEqual(result.touches[0].source_bar_ids, gap.bar_ids + (bars[3].bar_id,))
        self.assertEqual(result.touches[1].source_bar_ids, gap.bar_ids + (bars[4].bar_id,))
        self.assertTrue(all(item.is_entry is False for item in result.touches))

    def test_ids_are_stable_and_feed_specific(self):
        bars = self._eur_series()
        gap = fvg_at(*bars[:3], cutoff=None)
        a = build_fvg_linkage(gap, bars, timeframe="H1", cutoff=None, price_semantics="Bid OHLC")
        b = build_fvg_linkage(gap, bars, timeframe="H1", cutoff=None, price_semantics="Bid OHLC")
        c = build_fvg_linkage(gap, bars, timeframe="H1", cutoff=None, price_semantics="Ask OHLC")
        self.assertEqual(a.fvg.fvg_id, b.fvg.fvg_id)
        self.assertNotEqual(a.fvg.fvg_id, c.fvg.fvg_id)

        gbp_bars = (
            h1(GBP, 1, 9, 10, 8, 9, prefix="gb"),
            h1(GBP, 2, 9, 14, 9, 13, prefix="gb"),
            h1(GBP, 3, 13, 15, 12, 14, prefix="gb"),
        )
        gbp_gap = fvg_at(*gbp_bars, cutoff=None)
        other = build_fvg_linkage(gbp_gap, gbp_bars, timeframe="H1", cutoff=None, price_semantics="Bid OHLC")
        self.assertNotEqual(a.fvg.fvg_id, other.fvg.fvg_id)

    def test_invalid_gap_and_wrong_feed_fail_closed(self):
        bars = self._eur_series()
        gap = fvg_at(*bars[:3], cutoff=None)
        with self.assertRaises(FeatureRefusal):
            build_fvg_linkage(None, bars, timeframe="H1", cutoff=None)
        wrong_feed = tuple(h1(GBP, i + 1, *values, prefix="gb") for i, values in enumerate(
            ((9, 10, 8, 9), (9, 14, 9, 13), (13, 15, 12, 14), (14, 14, 11, 12))
        ))
        with self.assertRaises(FeatureRefusal):
            build_fvg_linkage(gap, wrong_feed, timeframe="H1", cutoff=None)

    def test_tampered_instrument_role_metadata_fails_closed(self):
        bars = self._eur_series()
        gap = fvg_at(*bars[:3], cutoff=None)
        forged_feature = replace(gap.features[0], symbol_role="wrong-role")
        forged_gap = replace(gap, features=(forged_feature,) + gap.features[1:])
        with self.assertRaises(FeatureRefusal):
            build_fvg_linkage(forged_gap, bars, timeframe="H1", cutoff=None)

    def test_price_semantics_must_not_be_blank(self):
        bars = self._eur_series()
        gap = fvg_at(*bars[:3], cutoff=None)
        with self.assertRaises(FeatureRefusal):
            build_fvg_linkage(gap, bars, timeframe="H1", cutoff=None, price_semantics="  ")


if __name__ == "__main__":
    unittest.main()

"""FVG geometry, midpoint timing, and fractal confirmation. Synthetic bars only."""

from __future__ import annotations

import inspect
import unittest

from tests.feature_fixtures import EUR, cutoff_from, h1
from kaito_research.features import (
    BEARISH_RULE,
    BULLISH_RULE,
    FeatureRefusal,
    fractal_pivots,
    fvg_at,
    make_swing_reference,
    midpoint_interactions,
)


class FairValueGapTest(unittest.TestCase):
    def test_bullish_and_bearish_geometry(self):
        bull_1 = h1(EUR, 0, 9, 10, 8, 9)
        bull_2 = h1(EUR, 1, 9, 14, 9, 13)
        bull_3 = h1(EUR, 2, 13, 15, 12, 14)
        bull = fvg_at(bull_1, bull_2, bull_3, cutoff=None)
        self.assertEqual(BULLISH_RULE, "bar3.low > bar1.high")
        self.assertEqual(bull.direction, "bullish")
        self.assertEqual(bull.lower, 10)
        self.assertEqual(bull.upper, 12)
        self.assertEqual(bull.size, 2)
        self.assertEqual(bull.midpoint, 11)
        self.assertEqual(bull.bar_ids, (bull_1.bar_id, bull_2.bar_id, bull_3.bar_id))
        self.assertEqual(bull.known_at_raw, bull_3.raw_close_time)
        self.assertFalse(bull.annotation_used)
        self.assertEqual(bull.features[0].known_at, bull_3.close_time)
        bear_1 = h1(EUR, 0, 21, 22, 20, 21)
        bear_2 = h1(EUR, 1, 21, 21, 16, 17)
        bear_3 = h1(EUR, 2, 17, 17, 15, 16)
        bear = fvg_at(bear_1, bear_2, bear_3, cutoff=None)
        self.assertEqual(BEARISH_RULE, "bar3.high < bar1.low")
        self.assertEqual(bear.direction, "bearish")
        self.assertEqual(bear.lower, 17)
        self.assertEqual(bear.upper, 20)
        self.assertEqual(bear.size, 3)
        self.assertEqual(bear.midpoint, 18.5)

    def test_equality_and_overlap_are_not_gaps(self):
        left = h1(EUR, 0, 9, 10, 8, 9)
        mid = h1(EUR, 1, 9, 14, 8, 13)
        equal = h1(EUR, 2, 13, 15, 10, 14)
        overlap = h1(EUR, 2, 11, 12, 9, 11)
        self.assertEqual(fvg_at(left, mid, equal, cutoff=None).direction, "none")
        self.assertIsNone(fvg_at(left, mid, equal, cutoff=None).midpoint)
        self.assertEqual(fvg_at(left, mid, overlap, cutoff=None).direction, "none")
        signature = inspect.signature(fvg_at)
        self.assertNotIn("annotation", signature.parameters)
        self.assertNotIn("label", signature.parameters)

    def test_gap_is_absent_before_the_completing_close(self):
        bar1 = h1(EUR, 0, 9, 10, 8, 9)
        bar2 = h1(EUR, 1, 9, 14, 9, 13)
        bar3 = h1(EUR, 2, 13, 15, 12, 14)
        self.assertIsNone(fvg_at(bar1, bar2, bar3, cutoff=cutoff_from(bar2)))

    def test_midpoint_touch_is_only_after_formation_and_is_not_an_entry(self):
        earlier = h1(EUR, 0, 10, 20, 0, 12)
        bar1 = h1(EUR, 1, 9, 10, 8, 9)
        bar2 = h1(EUR, 2, 9, 14, 9, 13)
        bar3 = h1(EUR, 3, 13, 15, 12, 14)
        touch = h1(EUR, 4, 14, 14, 11, 12)
        later = h1(EUR, 5, 12, 16, 11, 15)
        series = (earlier, bar1, bar2, bar3, touch, later)
        gap = fvg_at(bar1, bar2, bar3, cutoff=None)
        at_formation = midpoint_interactions(gap, series, timeframe="H1", cutoff=cutoff_from(bar3))
        self.assertEqual(at_formation, ())
        seen = midpoint_interactions(gap, series, timeframe="H1", cutoff=cutoff_from(touch))
        self.assertEqual(tuple(item.bar_id for item in seen), (touch.bar_id,))
        self.assertFalse(seen[0].is_entry)
        self.assertEqual(seen[0].known_at_raw, touch.raw_close_time)
        self.assertGreater(seen[0].features[0].known_at, bar3.close_time)
        self.assertNotIn(earlier.bar_id, [item.bar_id for item in seen])
        self.assertNotIn(bar3.bar_id, [item.bar_id for item in seen])


class SwingCausalityTest(unittest.TestCase):
    def test_external_swing_keeps_the_caller_bar(self):
        chosen = h1(EUR, 0, 10, 12, 9, 11)
        higher = h1(EUR, 1, 11, 20, 10, 15)
        swing = make_swing_reference(
            (chosen, higher),
            "swing-1",
            "high",
            12,
            chosen.bar_id,
            chosen.raw_close_time,
            "caller_marked_swing",
            timeframe="H1",
            server_offset_known=True,
        )
        self.assertEqual(swing.price, 12)
        self.assertEqual(swing.source_bar_id, chosen.bar_id)
        self.assertNotEqual(swing.price, higher.high)
        with self.assertRaises(FeatureRefusal) as caught:
            make_swing_reference(
                (chosen, higher),
                "swing-2",
                "high",
                20,
                chosen.bar_id,
                chosen.raw_close_time,
                "caller_marked_swing",
                timeframe="H1",
                server_offset_known=True,
            )
        self.assertEqual(caught.exception.reason, "swing_price_not_on_bar")

    def test_swing_known_at_cannot_precede_the_source_close(self):
        chosen = h1(EUR, 0, 10, 12, 9, 11)
        with self.assertRaises(FeatureRefusal) as caught:
            make_swing_reference(
                (chosen,),
                "swing-1",
                "high",
                12,
                chosen.bar_id,
                chosen.raw_open_time,
                "caller_marked_swing",
                timeframe="H1",
                server_offset_known=True,
            )
        self.assertEqual(caught.exception.reason, "known_at_before_source_close")

    def test_fractal_waits_for_the_right_confirmation_bar(self):
        bars = (
            h1(EUR, 0, 1, 1, 0, 1),
            h1(EUR, 1, 1, 5, 1, 2),
            h1(EUR, 2, 2, 2, 1, 2),
            h1(EUR, 3, 2, 2, 0, 1),
            h1(EUR, 4, 1, 9, 1, 8),
        )
        signature = inspect.signature(fractal_pivots)
        self.assertIs(signature.parameters["left"].default, inspect.Parameter.empty)
        self.assertIs(signature.parameters["right"].default, inspect.Parameter.empty)
        hidden = fractal_pivots(bars, left=1, right=2, kind="high", timeframe="H1", cutoff=cutoff_from(bars[1]))
        self.assertEqual(hidden, ())
        still_hidden = fractal_pivots(
            bars, left=1, right=2, kind="high", timeframe="H1", cutoff=cutoff_from(bars[2])
        )
        self.assertEqual(still_hidden, ())
        confirmed = fractal_pivots(
            bars, left=1, right=2, kind="high", timeframe="H1", cutoff=cutoff_from(bars[3])
        )
        self.assertEqual(len(confirmed), 1)
        self.assertEqual(confirmed[0].source_bar_id, bars[1].bar_id)
        self.assertEqual(confirmed[0].price, 5)
        self.assertEqual(confirmed[0].known_at_raw, bars[3].raw_close_time)
        self.assertGreater(confirmed[0].features[0].known_at, bars[1].close_time)
        self.assertNotEqual(confirmed[0].price, bars[4].high)
        tied = (
            h1(EUR, 0, 1, 1, 0, 1),
            h1(EUR, 1, 1, 5, 1, 2),
            h1(EUR, 2, 2, 5, 1, 2),
        )
        self.assertEqual(
            fractal_pivots(tied, left=1, right=1, kind="high", timeframe="H1", cutoff=None),
            (),
        )
        with self.assertRaises(TypeError):
            fractal_pivots(bars, kind="high", timeframe="H1", cutoff=None)


if __name__ == "__main__":
    unittest.main()

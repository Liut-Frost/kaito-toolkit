"""SMT windows and the unfinished Tier 0 sequence. Synthetic bars only."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import unittest

from tests.feature_fixtures import DXY, EUR, GBP, cutoff_from, event_window, h1, level
from kaito_research.features import FeatureRefusal, evaluate_smt, fvg_at, tier0_facts
from kaito_research.features.smt import SmtLeg
from kaito_research.features.types import Instrument

UTC = timezone.utc


def _hour(day_hour):
    return datetime(2025, 4, 1, day_hour, tzinfo=UTC)


def _series(instrument, highs, lows, prefix):
    bars = []
    for index, (high, low) in enumerate(zip(highs, lows)):
        bars.append(h1(instrument, index, low, high, low, high, prefix=prefix))
    return tuple(bars)


class SmtAlignmentTest(unittest.TestCase):
    def test_positive_and_inverse_alignment(self):
        eur = _series(EUR, [11, 12, 11], [10, 10, 10], "eu")
        gbp = _series(GBP, [11, 12, 11], [10, 10, 10], "gb")
        dxy = _series(DXY, [101, 100, 101], [99, 98, 99], "dx")
        known = h1(EUR, 0, 1, 1, 1, 1, day=2, prefix="known")
        # The known bar above is a different day, so build levels from each series' first bar.
        eur_level = level(EUR, 11, "high", eur[0], reference_id="eur-high")
        gbp_level = level(GBP, 11, "high", gbp[0], reference_id="gbp-high")
        dxy_level = level(DXY, 99, "low", dxy[0], reference_id="dxy-low")
        start = eur[0].open_time
        end = eur[-1].close_time
        positive = evaluate_smt(
            SmtLeg(EUR, eur, eur_level, event_window(start, end, _hour(7)), "H1"),
            SmtLeg(GBP, gbp, gbp_level, event_window(start, end, _hour(20)), "H1"),
            "positive",
            cutoff=None,
        )
        inverse = evaluate_smt(
            SmtLeg(EUR, eur, eur_level, event_window(start, end), "H1"),
            SmtLeg(DXY, dxy, dxy_level, event_window(start, end), "H1"),
            "inverse",
            cutoff=None,
        )
        self.assertEqual(positive.relationship, "positive")
        self.assertEqual(positive.status, "aligned")
        self.assertTrue(positive.aligned)
        self.assertFalse(positive.screenshot_times_used)
        self.assertEqual(inverse.relationship, "inverse")
        self.assertEqual(inverse.status, "aligned")
        self.assertEqual(inverse.legs[1].raw_symbol, "DXYm")
        self.assertEqual(inverse.legs[1].normalized_symbol, "DXY")
        self.assertEqual(inverse.legs[1].symbol_role, "context_not_a_traded_symbol")
        self.assertTrue(inverse.legs[0].taken)
        self.assertTrue(inverse.legs[1].taken)
        del known

    def test_screenshot_time_does_not_change_alignment(self):
        eur = _series(EUR, [12], [10], "eu")
        gbp = _series(GBP, [12], [10], "gb")
        eur_level = level(EUR, 11, "high", eur[0])
        gbp_level = level(GBP, 11, "high", gbp[0])
        start = eur[0].open_time
        end = eur[0].close_time
        early = evaluate_smt(
            SmtLeg(EUR, eur, eur_level, event_window(start, end, _hour(1)), "H1"),
            SmtLeg(GBP, gbp, gbp_level, event_window(start, end, _hour(2)), "H1"),
            "positive",
            cutoff=None,
        )
        late = evaluate_smt(
            SmtLeg(EUR, eur, eur_level, event_window(start, end, _hour(23)), "H1"),
            SmtLeg(GBP, gbp, gbp_level, event_window(start, end, start - timedelta(days=1)), "H1"),
            "positive",
            cutoff=None,
        )
        self.assertEqual(early.status, late.status)
        self.assertEqual(early.aligned, late.aligned)
        self.assertEqual(early.relationship, late.relationship)
        self.assertFalse(early.screenshot_times_used)
        self.assertFalse(late.screenshot_times_used)

    def test_same_date_without_window_overlap_does_not_align(self):
        eur = _series(EUR, [12, 10, 10, 10, 10, 10, 10, 12], [10, 9, 9, 9, 9, 9, 9, 10], "eu")
        gbp = _series(GBP, [10, 10, 10, 10, 10, 10, 10, 12], [9, 9, 9, 9, 9, 9, 9, 10], "gb")
        eur_level = level(EUR, 11, "high", eur[0])
        gbp_level = level(GBP, 11, "high", gbp[0])
        morning = event_window(eur[0].open_time, eur[0].close_time, _hour(9))
        afternoon = event_window(eur[7].open_time, eur[7].close_time, _hour(9))
        result = evaluate_smt(
            SmtLeg(EUR, eur, eur_level, morning, "H1"),
            SmtLeg(GBP, gbp, gbp_level, afternoon, "H1"),
            "positive",
            cutoff=None,
        )
        self.assertEqual(result.status, "event_windows_do_not_overlap")
        self.assertFalse(result.aligned)
        self.assertFalse(result.windows_overlap)
        self.assertTrue(result.legs[0].taken)
        self.assertTrue(result.legs[1].taken)
        self.assertEqual(morning.start.date(), afternoon.start.date())

    def test_overlapping_windows_align_when_post_times_differ(self):
        eur = _series(EUR, [10, 12, 11, 10], [9, 10, 10, 9], "eu")
        gbp = _series(GBP, [10, 12, 11, 10], [9, 10, 10, 9], "gb")
        eur_level = level(EUR, 11, "high", eur[0])
        gbp_level = level(GBP, 11, "high", gbp[0])
        left = event_window(eur[0].open_time, eur[2].close_time, _hour(7))
        right = event_window(eur[1].open_time, eur[3].close_time, _hour(18))
        result = evaluate_smt(
            SmtLeg(EUR, eur, eur_level, left, "H1"),
            SmtLeg(GBP, gbp, gbp_level, right, "H1"),
            "positive",
            cutoff=None,
        )
        self.assertTrue(result.windows_overlap)
        self.assertEqual(result.status, "aligned")
        self.assertNotEqual(left.screenshot_posted_at_raw, right.screenshot_posted_at_raw)

    def test_takes_outside_the_intersection_do_not_align(self):
        eur = _series(EUR, [12, 10, 10, 10, 10], [10, 9, 9, 9, 9], "eu")
        gbp = _series(GBP, [10, 10, 10, 10, 12], [9, 9, 9, 9, 10], "gb")
        eur_level = level(EUR, 11, "high", eur[0])
        gbp_level = level(GBP, 11, "high", gbp[0])
        left = event_window(eur[0].open_time, eur[2].close_time)
        right = event_window(eur[2].open_time, eur[4].close_time)
        result = evaluate_smt(
            SmtLeg(EUR, eur, eur_level, left, "H1"),
            SmtLeg(GBP, gbp, gbp_level, right, "H1"),
            "positive",
            cutoff=None,
        )
        self.assertTrue(result.windows_overlap)
        self.assertTrue(result.legs[0].taken)
        self.assertTrue(result.legs[1].taken)
        self.assertEqual(result.status, "not_aligned")
        self.assertFalse(result.aligned)
        self.assertEqual(result.reason, "takes_outside_intersection")
        self.assertEqual(result.known_at_raw, eur[4].raw_close_time)
        hidden = evaluate_smt(
            SmtLeg(EUR, eur, eur_level, left, "H1"),
            SmtLeg(GBP, gbp, gbp_level, right, "H1"),
            "positive",
            cutoff=cutoff_from(eur[2]),
        )
        self.assertEqual(hidden.status, "not_aligned")
        self.assertFalse(hidden.aligned)
        self.assertNotEqual(hidden.known_at_raw, eur[4].raw_close_time)

    def test_multi_bar_miss_is_known_at_the_last_bar(self):
        eur = _series(EUR, [10, 10, 11], [9, 9, 10], "eu")
        gbp = _series(GBP, [10, 10, 10], [9, 9, 9], "gb")
        eur_level = level(EUR, 11, "high", eur[0])
        gbp_level = level(GBP, 12, "high", gbp[0])
        window = event_window(eur[0].open_time, eur[-1].close_time)
        result = evaluate_smt(
            SmtLeg(EUR, eur, eur_level, window, "H1"),
            SmtLeg(GBP, gbp, gbp_level, window, "H1"),
            "positive",
            cutoff=None,
        )
        self.assertFalse(result.aligned)
        self.assertEqual(result.reason, "neither_leg_taken")
        self.assertEqual(result.legs[0].status, "touch")
        self.assertEqual(result.legs[0].bar_id, eur[-1].bar_id)
        self.assertEqual(result.legs[0].known_at_raw, eur[-1].raw_close_time)
        self.assertEqual(result.legs[1].status, "inside")
        self.assertEqual(result.legs[1].known_at_raw, gbp[-1].raw_close_time)
        touch_feature = next(item for item in result.features if item.raw_symbol == "EURUSDm")
        self.assertEqual(touch_feature.value, 0.0)
        self.assertEqual(touch_feature.known_at, eur[-1].close_time)
        self.assertIn(eur[-1].bar_id, touch_feature.source_bar_ids)
        self.assertNotEqual(touch_feature.known_at, eur[0].close_time)

    def test_missing_paired_swing_is_unknown_not_false(self):
        eur = _series(EUR, [12], [10], "eu")
        gbp = _series(GBP, [12], [10], "gb")
        eur_level = level(EUR, 11, "high", eur[0])
        window = event_window(eur[0].open_time, eur[0].close_time)
        result = evaluate_smt(
            SmtLeg(EUR, eur, eur_level, window, "H1"),
            SmtLeg(GBP, gbp, None, window, "H1"),
            "positive",
            cutoff=None,
        )
        self.assertEqual(result.status, "unknown")
        self.assertIsNone(result.aligned)
        self.assertIsNot(result.aligned, False)
        self.assertEqual(result.reason, "missing_paired_swing")

    def test_wrong_relationship_or_side_orientation_is_refused(self):
        eur = _series(EUR, [12], [10], "eu")
        dxy = _series(DXY, [101], [98], "dx")
        window = event_window(eur[0].open_time, eur[0].close_time)
        with self.assertRaises(FeatureRefusal) as caught:
            evaluate_smt(
                SmtLeg(EUR, eur, level(EUR, 11, "high", eur[0]), window, "H1"),
                SmtLeg(DXY, dxy, level(DXY, 99, "low", dxy[0]), window, "H1"),
                "positive",
                cutoff=None,
            )
        self.assertEqual(caught.exception.reason, "unsupported_relationship")
        with self.assertRaises(FeatureRefusal) as same_side:
            evaluate_smt(
                SmtLeg(EUR, eur, level(EUR, 11, "high", eur[0]), window, "H1"),
                SmtLeg(DXY, dxy, level(DXY, 100, "high", dxy[0]), window, "H1"),
                "inverse",
                cutoff=None,
            )
        self.assertEqual(same_side.exception.reason, "unsupported_relationship")

    def test_traded_dxy_is_refused(self):
        bad = Instrument("DXYm", "DXY", "Exness", "traded")
        with self.assertRaises(FeatureRefusal) as caught:
            evaluate_smt(
                SmtLeg(EUR, _series(EUR, [12], [10], "eu"), None, event_window(_hour(8), _hour(9)), "H1"),
                SmtLeg(bad, _series(bad, [101], [98], "dx"), None, event_window(_hour(8), _hour(9)), "H1"),
                "inverse",
                cutoff=None,
            )
        self.assertEqual(caught.exception.reason, "dxy_role_invalid")


class Tier0Test(unittest.TestCase):
    def test_all_primitives_still_leave_the_sequence_incomplete(self):
        bar1 = h1(EUR, 0, 9, 10, 8, 9)
        bar2 = h1(EUR, 1, 9, 14, 9, 13)
        bar3 = h1(EUR, 2, 13, 15, 12, 14)
        gap = fvg_at(bar1, bar2, bar3, cutoff=None)
        done = tier0_facts(
            sweep_taken=True,
            displacement_met=True,
            displacement_bar_id=bar2.bar_id,
            fvg=gap,
            midpoint_touched=True,
        )
        self.assertEqual(done.liquidity_sweep, "established")
        self.assertEqual(done.displacement, "established")
        self.assertEqual(done.displacement_fvg, "established")
        self.assertEqual(done.fvg_50_percent_interaction, "established")
        self.assertEqual(done.steps_not_established, ())
        self.assertFalse(done.tier0_sequence_completed)
        self.assertEqual(done.reason, "primitives_do_not_complete_tier0")
        unlinked = tier0_facts(
            sweep_taken=True,
            displacement_met=True,
            displacement_bar_id=bar1.bar_id,
            fvg=gap,
            midpoint_touched=False,
        )
        self.assertEqual(unlinked.displacement_fvg, "not_established")
        self.assertFalse(unlinked.tier0_sequence_completed)
        wick_only = tier0_facts(
            sweep_taken=True,
            displacement_met=False,
            displacement_bar_id=None,
            fvg=None,
            midpoint_touched=False,
        )
        self.assertEqual(wick_only.liquidity_sweep, "established")
        self.assertEqual(
            wick_only.steps_not_established,
            ("displacement", "displacement_fvg", "fvg_50_percent_interaction"),
        )
        self.assertFalse(wick_only.tier0_sequence_completed)


if __name__ == "__main__":
    unittest.main()

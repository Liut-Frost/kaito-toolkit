"""Candle arithmetic and strict wick takes. Synthetic bars only."""

from __future__ import annotations

import unittest

from tests.feature_fixtures import EUR, DXY, cutoff_from, h1, level
from kaito_research.features import FeatureRefusal, candle_facts, scan_sweeps, sweep_bar
from kaito_research.features.types import Cutoff, Instrument


class CandleFactsTest(unittest.TestCase):
    def test_range_wicks_and_close_location(self):
        bar = h1(EUR, 0, 10, 14, 8, 12)
        facts = candle_facts(bar, cutoff=None)
        self.assertEqual(facts.direction, "up")
        self.assertEqual(facts.body, 2)
        self.assertEqual(facts.range, 6)
        self.assertEqual(facts.upper_wick, 2)
        self.assertEqual(facts.lower_wick, 2)
        self.assertEqual(facts.close_location, (12 - 8) / 6)
        self.assertEqual(facts.body_over_range, 2 / 6)
        self.assertEqual(facts.return_over_range, 2 / 6)
        self.assertEqual(facts.features[0].raw_symbol, "EURUSDm")
        self.assertEqual(facts.features[0].normalized_symbol, "EURUSD")
        self.assertEqual(facts.features[0].symbol_role, "traded")
        self.assertEqual(facts.features[0].known_at, bar.close_time)
        self.assertEqual(facts.features[0].known_at_raw, bar.raw_close_time)
        self.assertEqual(facts.features[0].source_bar_ids, (bar.bar_id,))
        self.assertGreater(facts.features[0].known_at, bar.open_time)

    def test_zero_range_does_not_divide(self):
        bar = h1(EUR, 0, 5, 5, 5, 5)
        facts = candle_facts(bar, cutoff=None)
        self.assertTrue(facts.zero_range)
        self.assertEqual(facts.direction, "flat")
        self.assertIsNone(facts.close_location)
        self.assertIsNone(facts.body_over_range)
        self.assertIsNone(facts.return_over_range)
        self.assertEqual(facts.upper_wick, 0)
        self.assertEqual(facts.lower_wick, 0)

    def test_zero_open_skips_return_ratio(self):
        bar = h1(EUR, 0, 0, 2, 0, 2)
        facts = candle_facts(bar, cutoff=None)
        self.assertIsNone(facts.return_over_open)
        self.assertEqual(facts.return_over_range, 1)

    def test_down_bar_and_raw_symbol_are_preserved(self):
        bar = h1(DXY, 0, 104, 105, 100, 101)
        facts = candle_facts(bar, cutoff=None)
        self.assertEqual(facts.direction, "down")
        record = facts.features[0]
        self.assertEqual(record.raw_symbol, "DXYm")
        self.assertEqual(record.normalized_symbol, "DXY")
        self.assertEqual(record.symbol_role, "context_not_a_traded_symbol")
        self.assertNotEqual(record.raw_symbol, record.normalized_symbol)

    def test_dxy_cannot_be_marked_traded(self):
        traded = Instrument("DXYm", "DXY", "Exness", "traded")
        bar = h1(traded, 0, 1, 2, 1, 2)
        with self.assertRaises(FeatureRefusal) as caught:
            candle_facts(bar, cutoff=None)
        self.assertEqual(caught.exception.reason, "dxy_role_invalid")

    def test_named_bar_after_cutoff_is_refused(self):
        bar = h1(EUR, 0, 10, 12, 9, 11)
        cutoff = Cutoff(bar.raw_open_time, bar.open_time, True)
        with self.assertRaises(FeatureRefusal) as caught:
            candle_facts(bar, cutoff=cutoff)
        self.assertEqual(caught.exception.reason, "bar_after_cutoff")
        self.assertIs(cutoff_from(bar).server_offset_known, True)


class SweepBoundaryTest(unittest.TestCase):
    def test_high_beyond_equal_and_inside(self):
        known = h1(EUR, 0, 1, 1, 1, 1)
        beyond = h1(EUR, 1, 10, 10.5, 9, 10)
        equal = h1(EUR, 1, 10, 10, 9, 10)
        inside = h1(EUR, 1, 9, 9.5, 8, 9.2)
        reference = level(EUR, 10, "high", known)
        self.assertEqual(sweep_bar(beyond, reference, cutoff=None).status, "taken")
        self.assertTrue(sweep_bar(beyond, reference, cutoff=None).taken)
        touch = sweep_bar(equal, reference, cutoff=None)
        self.assertEqual(touch.status, "touch")
        self.assertFalse(touch.taken)
        self.assertEqual(touch.features[0].value, 0.0)
        self.assertFalse(touch.is_entry)
        self.assertEqual(sweep_bar(inside, reference, cutoff=None).status, "inside")

    def test_low_beyond_equal_and_inside(self):
        known = h1(EUR, 0, 1, 1, 1, 1)
        beyond = h1(EUR, 1, 10, 11, 9.5, 10)
        equal = h1(EUR, 1, 10, 11, 10, 10.5)
        inside = h1(EUR, 1, 11, 12, 10.5, 11.5)
        reference = level(EUR, 10, "low", known)
        self.assertEqual(sweep_bar(beyond, reference, cutoff=None).status, "taken")
        self.assertEqual(sweep_bar(equal, reference, cutoff=None).status, "touch")
        self.assertEqual(sweep_bar(inside, reference, cutoff=None).status, "inside")

    def test_level_known_later_does_not_relabel_the_earlier_bar(self):
        first = h1(EUR, 0, 10, 12, 9, 11)
        second = h1(EUR, 1, 11, 13, 10, 12)
        reference = level(EUR, 10, "high", second, reference_id="later-level")
        self.assertIsNone(sweep_bar(first, reference, cutoff=None))
        scan = scan_sweeps((first, second), reference, timeframe="H1", cutoff=None)
        self.assertEqual([item.bar_id for item in scan.observations], [second.bar_id])
        self.assertEqual(scan.first_taken.bar_id, second.bar_id)
        self.assertEqual(scan.first_taken.known_at_raw, second.raw_close_time)

    def test_scan_cutoff_hides_a_later_take(self):
        known = h1(EUR, 0, 1, 1, 1, 1)
        quiet = h1(EUR, 1, 8, 9, 7, 8)
        take = h1(EUR, 2, 10, 12, 9, 11)
        reference = level(EUR, 10, "high", known)
        scan = scan_sweeps((known, quiet, take), reference, timeframe="H1", cutoff=cutoff_from(quiet))
        self.assertIsNone(scan.first_taken)
        self.assertNotIn(take.bar_id, [item.bar_id for item in scan.observations])


if __name__ == "__main__":
    unittest.main()

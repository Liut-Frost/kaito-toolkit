"""Clocks fail closed. A Z stamp is not a server offset. Synthetic bars only."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import unittest

from tests.feature_fixtures import EUR, GBP, event_window, h1
from kaito_research.features import FeatureRefusal, candle_facts, evaluate_smt, fvg_at, known_by, validate_series
from kaito_research.features.smt import SmtLeg
from kaito_research.features.types import Bar, Cutoff


def _copy(bar, **changes):
    values = {
        "bar_id": bar.bar_id,
        "instrument": bar.instrument,
        "timeframe": bar.timeframe,
        "raw_open_time": bar.raw_open_time,
        "raw_close_time": bar.raw_close_time,
        "open_time": bar.open_time,
        "close_time": bar.close_time,
        "open": bar.open,
        "high": bar.high,
        "low": bar.low,
        "close": bar.close,
        "server_offset_known": bar.server_offset_known,
    }
    values.update(changes)
    return Bar(**values)


class ClockRefusalTest(unittest.TestCase):
    def test_naive_unknown_mixed_gap_and_offset(self):
        bar = h1(EUR, 0, 10, 12, 9, 11)
        naive = _copy(bar, raw_open_time="2025-04-01T08:00:00", raw_close_time="2025-04-01T09:00:00")
        with self.assertRaises(FeatureRefusal) as naive_error:
            candle_facts(naive, cutoff=None)
        self.assertEqual(naive_error.exception.reason, "timezone_naive_timestamp")

        unknown = _copy(bar, raw_open_time="unknown")
        with self.assertRaises(FeatureRefusal) as unknown_error:
            candle_facts(unknown, cutoff=None)
        self.assertEqual(unknown_error.exception.reason, "timestamp_unknown")

        unaware = _copy(bar, server_offset_known=False)
        with self.assertRaises(FeatureRefusal) as offset_error:
            candle_facts(unaware, cutoff=None)
        self.assertEqual(offset_error.exception.reason, "offset_not_established")

        plus3 = timezone(timedelta(hours=3))
        second_open = bar.close_time.astimezone(plus3)
        second_close = second_open + timedelta(hours=1)
        shifted = _copy(
            h1(EUR, 1, 11, 13, 10, 12),
            raw_open_time=second_open.isoformat(),
            raw_close_time=second_close.isoformat(),
            open_time=second_open,
            close_time=second_close,
        )
        with self.assertRaises(FeatureRefusal) as mixed:
            validate_series((bar, shifted), timeframe="H1", cutoff=None)
        self.assertEqual(mixed.exception.reason, "mixed_timezones")

        gap = _copy(
            h1(EUR, 2, 11, 13, 10, 12),
            bar_id="gap",
            raw_open_time=(bar.close_time + timedelta(hours=1)).isoformat(),
            raw_close_time=(bar.close_time + timedelta(hours=2)).isoformat(),
            open_time=bar.close_time + timedelta(hours=1),
            close_time=bar.close_time + timedelta(hours=2),
        )
        with self.assertRaises(FeatureRefusal) as gapped:
            validate_series((bar, gap), timeframe="H1", cutoff=None)
        self.assertEqual(gapped.exception.reason, "timeframe_continuity")

        reversed_bar = h1(EUR, 0, 10, 12, 9, 11, hour0=7, prefix="r")
        with self.assertRaises(FeatureRefusal) as ordered:
            validate_series((bar, reversed_bar), timeframe="H1", cutoff=None)
        self.assertEqual(ordered.exception.reason, "bar_order_invalid")

    def test_known_at_must_be_at_or_before_cutoff(self):
        bar = h1(EUR, 0, 10, 12, 9, 11)
        facts = candle_facts(bar, cutoff=None)
        self.assertTrue(known_by(facts.features[0].known_at, Cutoff(bar.raw_close_time, bar.close_time, True)))
        earlier = Cutoff(bar.raw_open_time, bar.open_time, True)
        self.assertFalse(known_by(facts.features[0].known_at, earlier))
        stamped = _copy(
            bar,
            raw_open_time="2025-04-01T08:00:00Z",
            raw_close_time="2025-04-01T09:00:00Z",
        )
        with self.assertRaises(FeatureRefusal) as caught:
            candle_facts(_copy(stamped, server_offset_known=False), cutoff=None)
        self.assertEqual(caught.exception.reason, "offset_not_established")

    def test_mixed_offsets_are_refused_without_conversion(self):
        bar = h1(EUR, 0, 10, 12, 9, 11)
        plus1 = timezone(timedelta(hours=1))
        close_at = (bar.open_time + timedelta(hours=1)).astimezone(plus1)
        mixed = _copy(
            bar,
            raw_close_time=close_at.isoformat(),
            close_time=close_at,
        )
        with self.assertRaises(FeatureRefusal) as one_bar:
            candle_facts(mixed, cutoff=None)
        self.assertEqual(one_bar.exception.reason, "mixed_timezones")

        later_open = bar.close_time.astimezone(plus1)
        later_close = later_open + timedelta(hours=1)
        shifted = _copy(
            h1(EUR, 1, 11, 13, 10, 12),
            raw_open_time=later_open.isoformat(),
            raw_close_time=later_close.isoformat(),
            open_time=later_open,
            close_time=later_close,
        )
        with self.assertRaises(FeatureRefusal) as gap_bars:
            fvg_at(bar, h1(EUR, 1, 11, 13, 10, 12), shifted, cutoff=None)
        self.assertEqual(gap_bars.exception.reason, "mixed_timezones")

        gbp = h1(GBP, 0, 10, 12, 9, 11, prefix="gb")
        other = event_window(gbp.open_time.astimezone(plus1), gbp.close_time.astimezone(plus1))
        with self.assertRaises(FeatureRefusal) as legs:
            evaluate_smt(
                SmtLeg(EUR, (bar,), None, event_window(bar.open_time, bar.close_time), "H1"),
                SmtLeg(GBP, (gbp,), None, other, "H1"),
                "positive",
                cutoff=None,
            )
        self.assertEqual(legs.exception.reason, "mixed_timezones")

    def test_invalid_ohlc_is_refused(self):
        bar = h1(EUR, 0, 10, 9, 8, 9)
        with self.assertRaises(FeatureRefusal) as caught:
            candle_facts(bar, cutoff=None)
        self.assertEqual(caught.exception.reason, "invalid_ohlc")


if __name__ == "__main__":
    unittest.main()

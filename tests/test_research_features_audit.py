"""Adversarial checks for ordering, FVG boundaries, and cutoff leakage.

Synthetic bars only. A completed sequence in these tests is a research
classification. It is not an entry.
"""

from __future__ import annotations

import inspect
from datetime import timedelta, timezone

import unittest

from tests.feature_fixtures import DXY, EUR, GBP, cutoff_from, event_window, h1, level
from kaito_research.features import (
    FeatureRefusal,
    candle_facts,
    evaluate_smt,
    fvg_at,
    known_by,
    midpoint_interactions,
    structure_bar,
    sweep_bar,
    tier0_facts,
    validate_series,
    validate_tier0_sequence,
)
from kaito_research.features import sequence as sequence_module
from kaito_research.features.fvg import FairValueGap
from kaito_research.features.sequence import Tier0SequenceVerdict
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


def _chain(wide=False):
    first = h1(EUR, 0, 10, 12, 9, 9.5) if wide else h1(EUR, 0, 10, 10, 9, 9.5)
    return (
        first,
        h1(EUR, 1, 10, 11, 9.5, 10),
        h1(EUR, 2, 10, 10.5, 9.8, 10.2),
        h1(EUR, 3, 10.2, 14, 10.2, 13.5),
        h1(EUR, 4, 13.5, 15, 12, 14),
        h1(EUR, 5, 14, 14.2, 11.25, 12),
        h1(EUR, 6, 12, 16, 12, 15),
    )


def _config():
    from kaito_research.features import make_caller_configuration

    return make_caller_configuration("body_over_range", 0.5, "gt", "caller_configuration")


def _verdict(bars, **changes):
    values = {
        "level": level(EUR, 10, "high", bars[0]),
        "sweep_bar_id": bars[1].bar_id,
        "displacement_bar_id": bars[3].bar_id,
        "baseline_window": 3,
        "caller_configuration": _config(),
        "gap_bar_ids": (bars[2].bar_id, bars[3].bar_id, bars[4].bar_id),
        "touch_bar_id": bars[5].bar_id,
        "timeframe": "H1",
        "cutoff": cutoff_from(bars[5]),
    }
    values.update(changes)
    return validate_tier0_sequence(bars, **values)


class SequenceOrderTest(unittest.TestCase):
    def test_named_steps_complete_without_becoming_an_entry(self):
        bars = _chain()
        done = _verdict(bars)
        self.assertEqual(done.status, "completed")
        self.assertTrue(done.research_sequence_completed)
        self.assertFalse(done.is_entry)
        self.assertFalse(done.authorizes_order)
        self.assertFalse(done.kaito_policy)
        self.assertEqual(done.reason, "ordered_research_sequence")
        self.assertEqual(done.displacement_metric, "body_over_range")
        self.assertEqual(done.displacement_threshold, 0.5)
        self.assertTrue(done.displacement_threshold_met)
        names = [step.name for step in done.steps]
        self.assertEqual(
            names,
            [
                "liquidity_sweep",
                "displacement",
                "displacement_fvg",
                "fvg_50_percent_interaction",
            ],
        )
        times = [step.known_at_raw for step in done.steps]
        self.assertEqual(times, [bars[1].raw_close_time, bars[3].raw_close_time, bars[4].raw_close_time, bars[5].raw_close_time])
        self.assertEqual(times, sorted(set(times)))
        self.assertNotIn(bars[6].bar_id, [bar_id for step in done.steps for bar_id in step.source_bar_ids])
        self.assertTrue(all(record.known_at <= bars[5].close_time for record in done.features))
        interaction = next(record for record in done.features if record.name == "fvg_midpoint_interaction")
        self.assertEqual(interaction.value, 1.0)
        self.assertEqual(interaction.text_value, "touch")
        self.assertEqual(interaction.known_at, bars[5].close_time)
        self.assertGreater(interaction.known_at, bars[4].close_time)
        self.assertEqual(interaction.raw_symbol, "EURUSDm")
        self.assertEqual(interaction.normalized_symbol, "EURUSD")
        facts = tier0_facts(
            sweep_taken=True,
            displacement_met=True,
            displacement_bar_id=bars[3].bar_id,
            fvg=fvg_at(bars[2], bars[3], bars[4], cutoff=None),
            midpoint_touched=True,
        )
        self.assertFalse(facts.tier0_sequence_completed)
        self.assertEqual(facts.reason, "primitives_do_not_complete_tier0")
        source = inspect.getsource(sequence_module)
        self.assertNotIn("0.70", source)
        self.assertNotIn("1.5", source)

    def test_completion_cannot_be_relabelled_as_an_order(self):
        done = _verdict(_chain())
        with self.assertRaises(FeatureRefusal):
            Tier0SequenceVerdict(
                status="completed",
                research_sequence_completed=True,
                is_entry=True,
                authorizes_order=False,
                kaito_policy=False,
                reason="ordered_research_sequence",
                displacement_threshold_met=True,
                displacement_metric="body_over_range",
                displacement_threshold=0.5,
                steps=done.steps,
                features=(),
            )

    def test_missing_touch_is_not_inferred_from_a_later_bar(self):
        bars = _chain()
        missed = _verdict(bars, touch_bar_id=None)
        self.assertEqual(missed.status, "incomplete")
        self.assertFalse(missed.research_sequence_completed)
        self.assertEqual(missed.reason, "missing_fvg_50_percent_interaction")
        self.assertEqual(missed.features, ())
        self.assertNotIn(bars[5].bar_id, [step.event_bar_id for step in missed.steps])
        no_rule = _verdict(bars, caller_configuration=None)
        self.assertEqual(no_rule.status, "incomplete")
        self.assertEqual(no_rule.reason, "missing_displacement")
        self.assertIsNone(no_rule.displacement_threshold_met)

    def test_wrong_order_same_bar_and_unlinked_gap_are_rejected(self):
        bars = _chain()
        reversed_steps = _verdict(
            bars,
            sweep_bar_id=bars[5].bar_id,
            displacement_bar_id=bars[3].bar_id,
        )
        self.assertEqual(reversed_steps.status, "rejected")
        self.assertEqual(reversed_steps.reason, "event_order_contradicts_sequence")
        self.assertFalse(reversed_steps.research_sequence_completed)
        same_bar = _verdict(
            bars,
            sweep_bar_id=bars[3].bar_id,
            displacement_bar_id=bars[3].bar_id,
        )
        self.assertEqual(same_bar.reason, "event_order_ambiguous")
        unlinked = _verdict(
            bars,
            gap_bar_ids=(bars[3].bar_id, bars[4].bar_id, bars[5].bar_id),
        )
        self.assertEqual(unlinked.reason, "fvg_not_linked_to_displacement")
        touch_only = _verdict(bars, sweep_bar_id=bars[0].bar_id)
        self.assertEqual(touch_only.reason, "sweep_not_taken")
        self.assertNotEqual(touch_only.reason, "ordered_research_sequence")

    def test_boundary_gap_premature_touch_and_failed_threshold(self):
        bars = list(_chain())
        bars[4] = h1(EUR, 4, 13.5, 15, 10.5, 14)
        equal_gap = _verdict(tuple(bars))
        self.assertEqual(equal_gap.reason, "fvg_not_formed")
        self.assertFalse(equal_gap.research_sequence_completed)
        early = _verdict(_chain(wide=True), touch_bar_id=_chain(wide=True)[0].bar_id)
        self.assertEqual(early.reason, "midpoint_before_formation")
        self.assertFalse(early.is_entry)
        from kaito_research.features import make_caller_configuration

        strict = make_caller_configuration("body_over_range", 0.99, "gt", "caller_configuration")
        failed = _verdict(_chain(), caller_configuration=strict)
        self.assertEqual(failed.reason, "displacement_not_established")
        self.assertFalse(failed.displacement_threshold_met)
        self.assertFalse(failed.kaito_policy)
        with self.assertRaises(FeatureRefusal) as caught:
            _verdict(_chain(), baseline_window=10)
        self.assertEqual(caught.exception.reason, "insufficient_prior_bars")

    def test_a_named_bar_after_cutoff_does_not_complete_the_sequence(self):
        bars = _chain()
        hidden = _verdict(bars, touch_bar_id=bars[6].bar_id, cutoff=cutoff_from(bars[5]))
        self.assertEqual(hidden.status, "rejected")
        self.assertEqual(hidden.reason, "known_after_cutoff")
        self.assertEqual(hidden.features, ())
        self.assertFalse(hidden.research_sequence_completed)
        self.assertFalse(hidden.authorizes_order)


class FairValueBoundaryTest(unittest.TestCase):
    def test_bearish_equality_is_not_a_gap_and_high_equals_midpoint_counts(self):
        first = h1(EUR, 0, 21, 22, 20, 21)
        middle = h1(EUR, 1, 21, 21, 16, 17)
        equal = h1(EUR, 2, 17, 20, 15, 16)
        formed = h1(EUR, 2, 17, 17, 15, 16)
        touch = h1(EUR, 3, 16, 18.5, 16, 17)
        self.assertEqual(fvg_at(first, middle, equal, cutoff=None).direction, "none")
        self.assertIsNone(fvg_at(first, middle, equal, cutoff=None).midpoint)
        gap = fvg_at(first, middle, formed, cutoff=None)
        self.assertEqual(gap.direction, "bearish")
        self.assertEqual(gap.midpoint, 18.5)
        seen = midpoint_interactions(
            gap,
            (first, middle, formed, touch),
            timeframe="H1",
            cutoff=None,
        )
        self.assertEqual(tuple(item.bar_id for item in seen), (touch.bar_id,))
        self.assertFalse(seen[0].is_entry)
        self.assertEqual(seen[0].known_at_raw, touch.raw_close_time)

    def test_another_instrument_with_the_same_clock_is_not_the_formation(self):
        first = h1(EUR, 1, 9, 10, 8, 9)
        middle = h1(EUR, 2, 9, 14, 9, 13)
        formed = h1(EUR, 3, 13, 15, 12, 14)
        touch = h1(EUR, 4, 14, 14, 11, 12)
        gap = fvg_at(first, middle, formed, cutoff=None)
        other = (
            h1(GBP, 1, 9, 10, 8, 9, prefix="g"),
            h1(GBP, 2, 9, 14, 9, 13, prefix="g"),
            h1(GBP, 3, 13, 15, 12, 14, prefix="g"),
            h1(GBP, 4, 14, 14, 11, 12, prefix="g"),
        )
        self.assertEqual(formed.raw_close_time, other[2].raw_close_time)
        with self.assertRaises(FeatureRefusal) as caught:
            midpoint_interactions(gap, other, timeframe="H1", cutoff=None)
        self.assertEqual(caught.exception.reason, "provenance_missing")
        forged = FairValueGap(
            direction=gap.direction,
            lower=gap.lower,
            upper=gap.upper,
            size=gap.size,
            midpoint=gap.midpoint + 1,
            bar_ids=gap.bar_ids,
            middle_bar_id=gap.middle_bar_id,
            known_at_raw=gap.known_at_raw,
            annotation_used=False,
            features=gap.features,
        )
        with self.assertRaises(FeatureRefusal) as mismatched:
            midpoint_interactions(forged, (first, middle, formed, touch), timeframe="H1", cutoff=None)
        self.assertEqual(mismatched.exception.reason, "provenance_missing")


class AlignmentAndCutoffTest(unittest.TestCase):
    def test_gbpusd_dxy_inverse_and_disagreement(self):
        gbp = (
            h1(GBP, 0, 10, 11, 10, 11, prefix="gb"),
            h1(GBP, 1, 11, 12, 10, 12, prefix="gb"),
        )
        dxy = (
            h1(DXY, 0, 100, 101, 99, 100, prefix="dx"),
            h1(DXY, 1, 100, 101, 98, 99, prefix="dx"),
        )
        start = gbp[0].open_time
        end = gbp[-1].close_time
        result = evaluate_smt(
            SmtLeg(GBP, gbp, level(GBP, 11, "high", gbp[0], reference_id="gbp-high"), event_window(start, end), "H1"),
            SmtLeg(DXY, dxy, level(DXY, 99, "low", dxy[0], reference_id="dxy-low"), event_window(start, end), "H1"),
            "inverse",
            cutoff=None,
        )
        self.assertEqual(result.relationship, "inverse")
        self.assertEqual(result.status, "aligned")
        self.assertEqual(result.legs[0].normalized_symbol, "GBPUSD")
        self.assertEqual(result.legs[1].symbol_role, "context_not_a_traded_symbol")
        self.assertNotEqual(result.legs[1].raw_symbol, result.legs[1].normalized_symbol)
        window = event_window(start, end)
        diverged = evaluate_smt(
            SmtLeg(EUR, (h1(EUR, 0, 10, 12, 10, 12),), level(EUR, 11, "high", h1(EUR, 0, 10, 12, 10, 12)), window, "H1"),
            SmtLeg(GBP, (h1(GBP, 0, 10, 10, 9, 10, prefix="gb"),), level(GBP, 11, "high", h1(GBP, 0, 10, 10, 9, 10, prefix="gb")), window, "H1"),
            "positive",
            cutoff=None,
        )
        self.assertEqual(diverged.status, "diverged")
        self.assertEqual(diverged.reason, "strict_takes_differ")
        self.assertFalse(diverged.aligned)
        with self.assertRaises(FeatureRefusal) as caught:
            evaluate_smt(
                SmtLeg(EUR, (h1(EUR, 0, 10, 12, 9, 11),), level(EUR, 11, "high", h1(EUR, 0, 10, 12, 9, 11)), window, "H1"),
                SmtLeg(GBP, (h1(GBP, 0, 10, 12, 9, 11, prefix="gb"),), level(GBP, 9, "low", h1(GBP, 0, 10, 12, 9, 11, prefix="gb")), window, "H1"),
                "positive",
                cutoff=None,
            )
        self.assertEqual(caught.exception.reason, "unsupported_relationship")

    def test_no_bars_in_the_window_stays_unknown(self):
        bar = h1(EUR, 0, 10, 12, 9, 11)
        other = h1(GBP, 0, 10, 12, 9, 11, prefix="gb")
        later = event_window(bar.open_time + timedelta(days=1), bar.close_time + timedelta(days=1))
        result = evaluate_smt(
            SmtLeg(EUR, (bar,), level(EUR, 11, "high", bar), later, "H1"),
            SmtLeg(GBP, (other,), level(GBP, 11, "high", other), later, "H1"),
            "positive",
            cutoff=None,
        )
        self.assertEqual(result.status, "unknown")
        self.assertIsNone(result.aligned)
        self.assertEqual(result.reason, "no_bars_in_window")

    def test_duplicate_ids_weekend_gap_and_post_cutoff_silence(self):
        first = h1(EUR, 0, 10, 12, 9, 11)
        second = h1(EUR, 1, 11, 13, 10, 12)
        third = h1(EUR, 2, 12, 14, 11, 13)
        with self.assertRaises(FeatureRefusal) as duplicate:
            validate_series((first, second, _copy(third, bar_id=first.bar_id)), timeframe="H1", cutoff=None)
        self.assertEqual(duplicate.exception.reason, "bar_order_invalid")
        monday_open = first.close_time + timedelta(hours=48)
        monday = _copy(
            second,
            bar_id="monday",
            raw_open_time=monday_open.isoformat(),
            raw_close_time=(monday_open + timedelta(hours=1)).isoformat(),
            open_time=monday_open,
            close_time=monday_open + timedelta(hours=1),
        )
        with self.assertRaises(FeatureRefusal) as weekend:
            validate_series((first, monday), timeframe="H1", cutoff=None)
        self.assertEqual(weekend.exception.reason, "timeframe_continuity")
        skipped = h1(EUR, 3, 13, 15, 12, 14)
        with self.assertRaises(FeatureRefusal) as after:
            validate_series((first, second, skipped), timeframe="H1", cutoff=cutoff_from(second))
        self.assertEqual(after.exception.reason, "timeframe_continuity")
        reference = level(EUR, 10, "high", first)
        self.assertIsNone(sweep_bar(third, reference, cutoff=cutoff_from(second)))
        breaking = h1(EUR, 1, 10, 12, 9, 11)
        self.assertIsNone(structure_bar(breaking, reference, "up", cutoff=cutoff_from(first)))
        later_level = level(EUR, 10, "high", second)
        self.assertIsNone(structure_bar(first, later_level, "up", cutoff=None))

    def test_same_instant_in_another_offset_is_not_relabelled(self):
        bar = h1(EUR, 0, 10, 12, 9, 11)
        plus3 = timezone(timedelta(hours=3))
        raw_open = bar.open_time.astimezone(plus3)
        raw_close = bar.close_time.astimezone(plus3)
        mixed = _copy(
            bar,
            raw_open_time=raw_open.isoformat(),
            raw_close_time=raw_close.isoformat(),
        )
        with self.assertRaises(FeatureRefusal) as caught:
            candle_facts(mixed, cutoff=None)
        self.assertEqual(caught.exception.reason, "mixed_timezones")
        shifted = Cutoff(raw_close.isoformat(), bar.close_time, True)
        with self.assertRaises(FeatureRefusal) as cutoff_error:
            known_by(bar.close_time, shifted)
        self.assertEqual(cutoff_error.exception.reason, "mixed_timezones")

    def test_smt_leg_header_must_match_its_bars(self):
        gbp = h1(GBP, 0, 10, 12, 9, 11, prefix="gb")
        window = event_window(gbp.open_time, gbp.close_time)
        with self.assertRaises(FeatureRefusal) as caught:
            evaluate_smt(
                SmtLeg(EUR, (gbp,), level(GBP, 11, "high", gbp), window, "H1"),
                SmtLeg(GBP, (gbp,), level(GBP, 11, "high", gbp), window, "H1"),
                "positive",
                cutoff=None,
            )
        self.assertEqual(caught.exception.reason, "symbol_mismatch")


if __name__ == "__main__":
    unittest.main()

"""Body-close structure and prior-only displacement. Synthetic bars only."""

from __future__ import annotations

import inspect
import unittest

from tests.feature_fixtures import EUR, cutoff_from, h1, level
from kaito_research.features import (
    FeatureRefusal,
    classify_displacement,
    displacement_descriptor,
    make_caller_configuration,
    structure_bar,
)
from kaito_research.features import displacement as displacement_module


class StructureBreakTest(unittest.TestCase):
    def test_wick_beyond_without_body_close_is_not_a_break(self):
        known = h1(EUR, 0, 1, 1, 1, 1)
        bar = h1(EUR, 1, 9, 11, 8, 10)
        reference = level(EUR, 10, "high", known)
        event = structure_bar(bar, reference, None, cutoff=None)
        self.assertEqual(event.raw_status, "wick_only")
        self.assertFalse(event.body_close_beyond)
        self.assertTrue(event.wick_only)
        self.assertEqual(event.classification, "unclassified")
        self.assertEqual(event.features[0].value, 0.0)

    def test_equal_close_is_not_a_body_break(self):
        known = h1(EUR, 0, 1, 1, 1, 1)
        bar = h1(EUR, 1, 9, 10, 8, 10)
        reference = level(EUR, 10, "high", known)
        event = structure_bar(bar, reference, "up", cutoff=None)
        self.assertEqual(event.raw_status, "touch")
        self.assertFalse(event.body_close_beyond)
        self.assertEqual(event.classification, "unclassified")

    def test_body_close_beyond_uses_caller_direction(self):
        known = h1(EUR, 0, 1, 1, 1, 1)
        high_break = h1(EUR, 1, 10, 12, 9, 11)
        low_break = h1(EUR, 1, 10, 11, 8, 9)
        high_level = level(EUR, 10, "high", known)
        low_level = level(EUR, 10, "low", known)
        bos = structure_bar(high_break, high_level, "up", cutoff=None)
        choch = structure_bar(high_break, high_level, "down", cutoff=None)
        unclassified = structure_bar(high_break, high_level, None, cutoff=None)
        low_bos = structure_bar(low_break, low_level, "down", cutoff=None)
        low_choch = structure_bar(low_break, low_level, "up", cutoff=None)
        self.assertEqual(bos.classification, "bos")
        self.assertTrue(bos.body_close_beyond)
        self.assertEqual(choch.classification, "choch")
        self.assertEqual(unclassified.raw_status, "body_close_beyond")
        self.assertEqual(unclassified.classification, "unclassified")
        self.assertEqual(low_bos.classification, "bos")
        self.assertEqual(low_choch.classification, "choch")
        self.assertEqual(bos.features[0].value, 1.0)
        self.assertNotEqual(bos.features[0].name, bos.features[1].name)

    def test_prior_direction_is_required_and_not_inferred(self):
        signature = inspect.signature(structure_bar)
        self.assertIs(signature.parameters["prior_direction"].default, inspect.Parameter.empty)


class DisplacementTest(unittest.TestCase):
    def _series(self):
        prior = (
            h1(EUR, 0, 0, 2, 0, 0),
            h1(EUR, 1, 0, 4, 0, 0),
            h1(EUR, 2, 0, 6, 0, 0),
        )
        event = h1(EUR, 3, 0, 8, 0, 8)
        future = h1(EUR, 4, 0, 100, 0, 100)
        return prior, event, future

    def test_baseline_excludes_event_and_future_bars(self):
        prior, event, future = self._series()
        described = displacement_descriptor(
            prior + (event, future),
            event.bar_id,
            3,
            timeframe="H1",
            cutoff=cutoff_from(event),
        )
        self.assertEqual(described.prior_bar_ids, tuple(bar.bar_id for bar in prior))
        self.assertNotIn(event.bar_id, described.prior_bar_ids)
        self.assertNotIn(future.bar_id, described.prior_bar_ids)
        self.assertEqual(described.prior_mean_range, 4)
        self.assertEqual(described.range_over_prior_mean, 2)
        self.assertEqual(described.body_over_range, 1)
        self.assertEqual(described.directional_close_location, 1)
        baseline = described.features[0]
        self.assertEqual(baseline.name, "displacement_prior_mean_range")
        self.assertEqual(baseline.known_at, prior[-1].close_time)
        self.assertEqual(baseline.source_bar_ids, described.prior_bar_ids)
        body = next(item for item in described.features if item.name == "displacement_body_over_range")
        self.assertEqual(body.source_bar_ids, (event.bar_id,))
        ratio = next(item for item in described.features if item.name == "displacement_range_over_prior_mean")
        self.assertEqual(ratio.known_at, event.close_time)
        self.assertGreater(ratio.known_at, baseline.known_at)
        without_future = displacement_descriptor(
            prior + (event,),
            event.bar_id,
            3,
            timeframe="H1",
            cutoff=None,
        )
        self.assertEqual(without_future.range_over_prior_mean, described.range_over_prior_mean)

    def test_short_prefix_does_not_shrink_the_window(self):
        _prior, event, _future = self._series()
        with self.assertRaises(FeatureRefusal) as caught:
            displacement_descriptor((event,), event.bar_id, 3, timeframe="H1", cutoff=None)
        self.assertEqual(caught.exception.reason, "insufficient_prior_bars")

    def test_event_after_cutoff_is_refused(self):
        prior, event, future = self._series()
        with self.assertRaises(FeatureRefusal) as caught:
            displacement_descriptor(
                prior + (event, future),
                event.bar_id,
                3,
                timeframe="H1",
                cutoff=cutoff_from(prior[-1]),
            )
        self.assertEqual(caught.exception.reason, "bar_after_cutoff")

    def test_zero_prior_mean_does_not_divide(self):
        prior = (h1(EUR, 0, 5, 5, 5, 5),)
        event = h1(EUR, 1, 5, 7, 5, 7)
        described = displacement_descriptor(prior + (event,), event.bar_id, 1, timeframe="H1", cutoff=None)
        self.assertEqual(described.prior_mean_range, 0)
        self.assertIsNone(described.range_over_prior_mean)
        called = classify_displacement(
            described,
            make_caller_configuration("range_over_prior_mean", 2, "gt", "caller_configuration"),
        )
        self.assertFalse(called.compared)
        self.assertIsNone(called.met)

    def test_threshold_is_caller_configuration_with_no_default(self):
        signature = inspect.signature(displacement_descriptor)
        self.assertNotIn("threshold", signature.parameters)
        self.assertIs(signature.parameters["baseline_window"].default, inspect.Parameter.empty)
        source = inspect.getsource(displacement_module)
        self.assertNotIn("0.70", source)
        self.assertNotIn("1.5", source)
        prior = (h1(EUR, 0, 0, 2, 0, 0),)
        event = h1(EUR, 1, 0, 4, 0, 4)
        described = displacement_descriptor(prior + (event,), event.bar_id, 1, timeframe="H1", cutoff=None)
        config = make_caller_configuration("body_over_range", 0.70, "ge", "caller_configuration")
        called = classify_displacement(described, config)
        self.assertTrue(called.compared)
        self.assertTrue(called.met)
        self.assertTrue(called.caller_configuration)
        self.assertFalse(called.kaito_policy)
        self.assertFalse(hasattr(described, "met"))
        with self.assertRaises(TypeError):
            make_caller_configuration("body_over_range", 0.70, "ge")


if __name__ == "__main__":
    unittest.main()

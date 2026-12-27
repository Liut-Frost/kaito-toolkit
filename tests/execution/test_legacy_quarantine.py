"""Legacy stop routes must not authorize an executable plan."""

from __future__ import annotations

import inspect
import unittest

import ict_engine
import trade_math
from trade_math import LEGACY_PLAN_QUARANTINED, build_trade_plan


class _Block:
    direction = "bullish"
    low = 1.1
    high = 1.2


class LegacyQuarantineTests(unittest.TestCase):
    def test_build_trade_plan_is_not_executable(self) -> None:
        plan = build_trade_plan(_Block(), 1.15, None, [], sl_buffer_pips=0.0004)  # type: ignore[arg-type]
        self.assertFalse(plan.valid)
        self.assertEqual(plan.reason, LEGACY_PLAN_QUARANTINED)
        self.assertIsNone(plan.stop_loss)
        self.assertIsNone(plan.take_profit)
        self.assertNotEqual(plan.stop_loss, _Block.low - 0.0004)
        source = inspect.getsource(build_trade_plan)
        self.assertNotIn("order_block.low", source)
        self.assertNotIn("order_block.high", source)

    def test_compute_structural_sl_does_not_return_a_price(self) -> None:
        with self.assertRaises(ict_engine.LegacyStopQuarantined):
            ict_engine.compute_structural_sl(None, [], None, None)  # type: ignore[arg-type]
        source = inspect.getsource(ict_engine.compute_structural_sl)
        self.assertNotIn("nearby_lows", source)
        self.assertIn("raise LegacyStopQuarantined", source)

    def test_scanner_does_not_call_the_legacy_plan(self) -> None:
        import fractal_engine

        source = inspect.getsource(fractal_engine.fractal_descend)
        self.assertNotIn("build_trade_plan", source)
        self.assertNotIn("compute_structural_sl", source)
        self.assertNotIn("signal confirmed", source)
        self.assertIn("No executable plan is authorized", source)


if __name__ == "__main__":
    unittest.main()

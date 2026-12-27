"""Canonical sweep-extreme protective stop. No broker calls."""

from __future__ import annotations

import ast
import unittest
from decimal import Decimal
from pathlib import Path

from kaito_execution import (
    ENTRY_NOT_AT_CE,
    PIP_METADATA_UNAVAILABLE,
    PROTECTIVE_STOP_VALIDATED,
    STOP_ANCHOR_UNRESOLVED,
    STOP_DISTANCE_EXCEEDS_CAP,
    STOP_DISTANCE_INCONSISTENT,
    STOP_DISTANCE_INVALID,
    STOP_SIDE_MISMATCH,
    TARGET_MISMATCH,
    DEMO_EXECUTION_SCOPE,
    InstrumentPipMetadata,
    ProtectiveStopEvaluation,
    SweepProvenance,
    evaluate_protective_stop,
)
_PIP = InstrumentPipMetadata(symbol="EURUSD", pip_size="0.0001")
_PACKAGE = Path(__file__).resolve().parents[2] / "kaito_execution"


def _provenance(**overrides: object) -> SweepProvenance:
    fields: dict[str, object] = {
        "sweep_id": "sweep-1",
        "pool_side": "sell_side",
        "extreme_kind": "sweep_low",
        "extreme_price": "1.10000",
        "unambiguous": True,
        "fresh": True,
        "candidate_count": 1,
    }
    fields.update(overrides)
    return SweepProvenance(**fields)  # type: ignore[arg-type]


def _buy(**overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "side": "buy",
        "entry": "1.10100",
        "anchor": "1.10000",
        "stop": "1.09950",
        "structural_pips": "10",
        "buffer_pips": "5",
        "total_pips": "15",
        "fvg_low": "1.10050",
        "fvg_high": "1.10150",
        "provenance": _provenance(),
        "pip_metadata": _PIP,
        "target": "1.10550",
    }
    fields.update(overrides)
    return fields


def _sell(**overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "side": "sell",
        "entry": "1.19900",
        "anchor": "1.20000",
        "stop": "1.20050",
        "structural_pips": "10",
        "buffer_pips": "5",
        "total_pips": "15",
        "fvg_low": "1.19850",
        "fvg_high": "1.19950",
        "provenance": _provenance(
            pool_side="buy_side",
            extreme_kind="sweep_high",
            extreme_price="1.20000",
        ),
        "pip_metadata": _PIP,
        "target": "1.19450",
    }
    fields.update(overrides)
    return fields


class SweepAnchorTests(unittest.TestCase):
    def test_buy_uses_sweep_low_and_one_to_three_target(self) -> None:
        result = evaluate_protective_stop(**_buy())  # type: ignore[arg-type]
        self.assertTrue(result.accepted)
        self.assertEqual(result.reason, PROTECTIVE_STOP_VALIDATED)
        self.assertEqual(result.target_price, Decimal("1.10550"))
        self.assertEqual(result.reward_multiple, Decimal(3))
        self.assertNotIn("size", ProtectiveStopEvaluation.__dataclass_fields__)

    def test_sell_uses_sweep_high_and_one_to_three_target(self) -> None:
        result = evaluate_protective_stop(**_sell())  # type: ignore[arg-type]
        self.assertTrue(result.accepted)
        self.assertEqual(result.target_price, Decimal("1.19450"))

    def test_omitted_target_is_the_one_to_three_price(self) -> None:
        fields = _buy()
        fields.pop("target")
        result = evaluate_protective_stop(**fields)  # type: ignore[arg-type]
        self.assertEqual(result.target_price, Decimal("1.10550"))

    def test_wrong_target_is_rejected(self) -> None:
        result = evaluate_protective_stop(**_buy(target="1.11000"))  # type: ignore[arg-type]
        self.assertEqual(result.reason, TARGET_MISMATCH)
        self.assertIsNone(result.target_price)

    def test_wrong_anchor_kinds_fail_closed(self) -> None:
        for kind in (
            "pivot",
            "swing_low",
            "swing_high",
            "displacement_extreme",
            "fvg_boundary",
            "candle_low",
            "candle_high",
        ):
            result = evaluate_protective_stop(
                **_buy(provenance=_provenance(extreme_kind=kind))  # type: ignore[arg-type]
            )
            self.assertEqual(result.reason, STOP_ANCHOR_UNRESOLVED, kind)
            self.assertFalse(result.accepted)

    def test_buy_rejects_sweep_high_and_sell_rejects_sweep_low(self) -> None:
        buy = evaluate_protective_stop(
            **_buy(provenance=_provenance(pool_side="buy_side", extreme_kind="sweep_high"))  # type: ignore[arg-type]
        )
        sell = evaluate_protective_stop(
            **_sell(  # type: ignore[arg-type]
                provenance=_provenance(pool_side="sell_side", extreme_kind="sweep_low", extreme_price="1.20000")
            )
        )
        self.assertEqual(buy.reason, STOP_ANCHOR_UNRESOLVED)
        self.assertEqual(sell.reason, STOP_ANCHOR_UNRESOLVED)

    def test_wrong_stop_side_is_rejected(self) -> None:
        buy = evaluate_protective_stop(**_buy(stop="1.10050"))  # type: ignore[arg-type]
        sell = evaluate_protective_stop(**_sell(stop="1.19950"))  # type: ignore[arg-type]
        self.assertEqual(buy.reason, STOP_SIDE_MISMATCH)
        self.assertEqual(sell.reason, STOP_SIDE_MISMATCH)

    def test_missing_ambiguous_and_stale_provenance_fail_closed(self) -> None:
        missing = evaluate_protective_stop(**_buy(provenance=None))  # type: ignore[arg-type]
        ambiguous = evaluate_protective_stop(
            **_buy(provenance=_provenance(unambiguous=False))  # type: ignore[arg-type]
        )
        stale = evaluate_protective_stop(**_buy(provenance=_provenance(fresh=False)))  # type: ignore[arg-type]
        several = evaluate_protective_stop(
            **_buy(provenance=_provenance(candidate_count=2))  # type: ignore[arg-type]
        )
        blank = evaluate_protective_stop(
            **_buy(provenance=_provenance(sweep_id="  "))  # type: ignore[arg-type]
        )
        mismatched = evaluate_protective_stop(**_buy(anchor="1.10010"))  # type: ignore[arg-type]
        for result in (missing, ambiguous, stale, several, blank, mismatched):
            self.assertEqual(result.reason, STOP_ANCHOR_UNRESOLVED)
            self.assertIsNone(result.target_price)

    def test_distance_boundaries_and_overages(self) -> None:
        self.assertTrue(evaluate_protective_stop(**_buy()).accepted)  # type: ignore[arg-type]
        over_structural = _buy(
            entry="1.10110",
            structural_pips="11",
            total_pips="16",
            fvg_low="1.10060",
            fvg_high="1.10160",
            target="1.10600",
        )
        over_buffer = _buy(stop="1.09940", buffer_pips="6", total_pips="16", target="1.10580")
        over_total = _buy(total_pips="25")
        at_zero = _buy(structural_pips="0", buffer_pips="0", total_pips="0")
        inconsistent = _buy(total_pips="14")
        self.assertEqual(
            evaluate_protective_stop(**over_structural).reason,  # type: ignore[arg-type]
            STOP_DISTANCE_EXCEEDS_CAP,
        )
        self.assertEqual(
            evaluate_protective_stop(**over_buffer).reason,  # type: ignore[arg-type]
            STOP_DISTANCE_EXCEEDS_CAP,
        )
        self.assertEqual(
            evaluate_protective_stop(**over_total).reason,  # type: ignore[arg-type]
            STOP_DISTANCE_EXCEEDS_CAP,
        )
        self.assertEqual(
            evaluate_protective_stop(**at_zero).reason,  # type: ignore[arg-type]
            STOP_DISTANCE_INVALID,
        )
        self.assertEqual(
            evaluate_protective_stop(**inconsistent).reason,  # type: ignore[arg-type]
            STOP_DISTANCE_INCONSISTENT,
        )

    def test_entry_must_be_the_fvg_midpoint(self) -> None:
        result = evaluate_protective_stop(**_buy(entry="1.10110"))  # type: ignore[arg-type]
        self.assertEqual(result.reason, ENTRY_NOT_AT_CE)

    def test_missing_pip_metadata_fails_closed(self) -> None:
        missing = evaluate_protective_stop(**_buy(pip_metadata=None))  # type: ignore[arg-type]
        zero = evaluate_protective_stop(
            **_buy(pip_metadata=InstrumentPipMetadata(symbol="EURUSD", pip_size="0"))  # type: ignore[arg-type]
        )
        self.assertEqual(missing.reason, PIP_METADATA_UNAVAILABLE)
        self.assertEqual(zero.reason, PIP_METADATA_UNAVAILABLE)
        source = "\n".join(path.read_text(encoding="utf-8") for path in _PACKAGE.glob("*.py"))
        self.assertNotIn("0.0001", source)

    def test_validated_quote_does_not_submit_an_order(self) -> None:
        quote = evaluate_protective_stop(**_buy())  # type: ignore[arg-type]
        self.assertTrue(quote.accepted)
        from tests.execution.test_demo_gateway import RecordingTransport, _gateway

        live, transport = _gateway(transport=RecordingTransport())
        decision = live.submit("order", scope=DEMO_EXECUTION_SCOPE, execution_requested=True)
        self.assertEqual(decision.reason, STOP_ANCHOR_UNRESOLVED)
        self.assertEqual(transport.operations, [])
        self.assertFalse(decision.transport_called)
        modify = live.submit("modify", scope=DEMO_EXECUTION_SCOPE)
        self.assertEqual(modify.reason, STOP_ANCHOR_UNRESOLVED)
        self.assertEqual(transport.operations, [])

    def test_gateway_has_no_position_size_calculator(self) -> None:
        tree = ast.parse((_PACKAGE / "gateway.py").read_text(encoding="utf-8"))
        names = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        for banned in ("position_size", "order_size", "stop_price", "target_price"):
            self.assertNotIn(banned, names)
        self.assertIn("evaluate_protective_stop", names)


if __name__ == "__main__":
    unittest.main()

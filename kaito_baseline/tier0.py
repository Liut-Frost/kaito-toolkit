"""Vertical Tier 0 assessment. A pending displacement cannot accept a setup.

Session clocks, rollover bounds, and dollar-context series are not read here.
No order, size, or transport is produced.
"""

from __future__ import annotations

from dataclasses import dataclass

from .delivery import (
    DeliveryObservation,
    DeliveryVerdict,
    DisplacementEvaluator,
    PendingDisplacementEvaluator,
)
from .gaps import EntryQuote, FillAssessment
from .symbols import analytical_symbol

_TRADED = frozenset({"EURUSD", "GBPUSD"})
_RULES = ("K-INST-01", "K-ENTRY-01", "K-ENTRY-02", "K-ENTRY-03", "K-ENTRY-04")


@dataclass(frozen=True)
class Tier0Assessment:
    rule_ids: tuple[str, ...]
    setup_accepted: bool
    traded_instrument: bool
    reasons: tuple[str, ...]
    delivery: DeliveryVerdict
    entry: EntryQuote | None
    fill: FillAssessment | None


def is_baseline_instrument(symbol: str) -> bool:
    """EURUSD and GBPUSD only. Any other OHLC frame stays unapproved."""
    return analytical_symbol(symbol) in _TRADED


def assess_tier0(
    symbol: str,
    *,
    evaluator: DisplacementEvaluator | None = None,
    observation: DeliveryObservation | None = None,
    entry: EntryQuote | None = None,
    fill: FillAssessment | None = None,
    structure_status: str = "unspecified",
) -> Tier0Assessment:
    """Thread a sweep sequence through the displacement evaluator.

    setup_accepted requires a production-qualified displacement and a discovered
    three-candle zone. This slice can produce neither, so the entry quote may
    exist while the setup stays unaccepted.
    """
    chosen = evaluator if evaluator is not None else PendingDisplacementEvaluator()
    seen = observation if observation is not None else DeliveryObservation("M5")
    delivery = chosen.evaluate(seen)
    traded = is_baseline_instrument(symbol)
    reasons: list[str] = []
    if not traded:
        reasons.append("instrument_not_traded")
    if not delivery.production_qualified:
        reasons.append(delivery.reason)
    if structure_status != "discovered":
        reasons.append("fvg_structure_unspecified")
    if entry is None or entry.status != "ready":
        reasons.append("entry_not_ready")
    accepted = bool(
        traded
        and delivery.production_qualified
        and structure_status == "discovered"
        and entry is not None
        and entry.status == "ready"
    )
    return Tier0Assessment(
        _RULES,
        accepted,
        traded,
        tuple(reasons),
        delivery,
        entry,
        fill,
    )

"""K-ENTRY-02 displacement. Production qualification stays pending.

The 70% body and 1.5× prior Wilder ATR(14) figures are provisional
evaluation baselines. They are not production thresholds. Daily cannot
borrow another timeframe's baselines. A verdict cannot be production-qualified.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from .bars import Candle

RULE_ID = "K-ENTRY-02"
_PROVISIONAL_BODY = Decimal("0.70")
_PROVISIONAL_ATR_MULTIPLE = Decimal("1.5")
_PROVISIONAL_SCOPE = frozenset({"H4", "M15", "M5", "M3"})
_DAILY = frozenset({"D1", "Daily"})
_STATUSES = frozenset({"pending", "indeterminate"})


class DeliveryError(ValueError):
    """A displacement verdict broke the pending-qualification contract."""


@dataclass(frozen=True)
class DeliveryObservation:
    timeframe: str
    body_ratio: Decimal | None = None
    range_over_prior_atr: Decimal | None = None


@dataclass(frozen=True)
class DeliveryVerdict:
    rule_id: str
    status: str
    reason: str
    production_qualified: bool = False
    provisional_baseline_hit: bool | None = None

    def __post_init__(self) -> None:
        if self.rule_id != RULE_ID:
            raise DeliveryError("verdict must cite K-ENTRY-02")
        if self.status not in _STATUSES:
            raise DeliveryError("displacement status is pending or indeterminate")
        if self.production_qualified:
            raise DeliveryError("displacement_qualification_pending")


class DisplacementEvaluator(Protocol):
    """Replaceable evaluator. The default does not qualify a production event."""

    def evaluate(self, observation: DeliveryObservation) -> DeliveryVerdict:
        """Return a pending or indeterminate verdict."""


class PendingDisplacementEvaluator:
    """Authoritative stand-in while production qualification is pending."""

    def evaluate(self, observation: DeliveryObservation) -> DeliveryVerdict:
        del observation
        return DeliveryVerdict(
            rule_id=RULE_ID,
            status="pending",
            reason="displacement_qualification_pending",
            production_qualified=False,
            provisional_baseline_hit=None,
        )


def provisional_ratios(
    candle: Candle, prior_atr: Decimal | None
) -> tuple[Decimal, Decimal] | None:
    """Body share of the range, and range divided by the prior ATR. Not a gate."""
    if prior_atr is None or not isinstance(prior_atr, Decimal) or prior_atr <= 0:
        return None
    span = candle.high - candle.low
    if span <= 0:
        return None
    return abs(candle.close - candle.open) / span, span / prior_atr


def provisional_baseline_report(
    *,
    timeframe: str,
    body_ratio: Decimal | None,
    range_over_prior_atr: Decimal | None,
) -> DeliveryVerdict:
    """Record the provisional screen. The result stays indeterminate."""
    if timeframe in _DAILY:
        return _indeterminate("daily_threshold_not_borrowed", None)
    if timeframe not in _PROVISIONAL_SCOPE:
        return _indeterminate("timeframe_outside_provisional_scope", None)
    if body_ratio is None or range_over_prior_atr is None:
        return _indeterminate("provisional_measurement_missing", None)
    hit = body_ratio >= _PROVISIONAL_BODY and range_over_prior_atr >= _PROVISIONAL_ATR_MULTIPLE
    return _indeterminate("provisional_baseline_only", hit)


def _indeterminate(reason: str, hit: bool | None) -> DeliveryVerdict:
    return DeliveryVerdict(
        rule_id=RULE_ID,
        status="indeterminate",
        reason=reason,
        production_qualified=False,
        provisional_baseline_hit=hit,
    )

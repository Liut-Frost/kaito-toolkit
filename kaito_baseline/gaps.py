"""K-ENTRY-03 discovery limits and K-ENTRY-04 wick-to-wick entry.

Positive width, native timeframe, prior Wilder ATR(14), and a zero minimum
floor are applied to a gap whose wick bounds are already selected. The
three-candle inequality used by the legacy scanner is not applied. Maximum
age stays unresolved. A fill reads Ask for a buy and Bid for a sell.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Sequence

from .bars import Candle, Gap
from .causal import ContinuityResult, assess_composite, assess_gap_pairs
from .clock import ClockError, parse_utc

DISCOVERY_RULE = "K-ENTRY-03"
ENTRY_RULE = "K-ENTRY-04"
_ATR_PERIOD = 14


class GapInputError(ValueError):
    """ATR input is not an ordered single-timeframe series."""


@dataclass(frozen=True)
class GapBounds:
    low: Decimal
    high: Decimal
    timeframe: str
    c3_open_time: datetime
    c3_close_time: datetime

    @property
    def width(self) -> Decimal:
        return self.high - self.low

    @property
    def midpoint(self) -> Decimal:
        return (self.low + self.high) / Decimal(2)


@dataclass(frozen=True)
class BoundsResult:
    ok: bool
    reason: str
    bounds: GapBounds | None


@dataclass(frozen=True)
class EntryQuote:
    rule_id: str
    status: str
    reason: str
    limit: Decimal | None
    available_time: datetime | None


@dataclass(frozen=True)
class FillAssessment:
    rule_id: str
    side: str
    status: str
    reason: str


@dataclass(frozen=True)
class NormalizedSize:
    ok: bool
    reason: str
    width: Decimal | None
    atr: Decimal | None
    normalized: Decimal | None


@dataclass(frozen=True)
class GapAge:
    rule_id: str
    completed_native_candles: int
    expired: bool | None
    status: str
    reason: str


@dataclass(frozen=True)
class AtrAvailability:
    ok: bool
    reason: str
    value: Decimal | None
    available_time: datetime | None
    rule_id: str


@dataclass(frozen=True)
class ThreeCandleAssessment:
    rule_id: str
    structure_status: str
    reason: str
    discovered_bounds: None
    continuity: ContinuityResult
    composite: tuple[ContinuityResult, ...]


@dataclass(frozen=True)
class SelectedGap:
    rule_ids: tuple[str, ...]
    bounds: GapBounds | None
    entry: EntryQuote | None
    normalized: NormalizedSize | None
    fill: FillAssessment | None
    age: GapAge
    reason: str


def gap_bounds(
    *,
    low: Decimal,
    high: Decimal,
    timeframe: str,
    c3_open_time: datetime | str,
    c3_close_time: datetime | str,
) -> BoundsResult:
    """Accept a selected wick-to-wick gap. Width must be strictly positive."""
    try:
        lower = _decimal(low, "low")
        upper = _decimal(high, "high")
        opened = parse_utc(c3_open_time)
        closed = parse_utc(c3_close_time)
    except (GapInputError, ClockError):
        return BoundsResult(False, "bounds_rejected", None)
    if not isinstance(timeframe, str) or not timeframe:
        return BoundsResult(False, "timeframe_missing", None)
    if upper <= lower:
        return BoundsResult(False, "positive_width_required", None)
    if closed <= opened:
        return BoundsResult(False, "c3_close_must_follow_open", None)
    return BoundsResult(
        True,
        "positive_width",
        GapBounds(lower, upper, timeframe, opened, closed),
    )


def gap_age(completed_native_candles: int) -> GapAge:
    """Count native candles. Do not invent a maximum age or a timeout."""
    if isinstance(completed_native_candles, bool) or not isinstance(completed_native_candles, int):
        raise GapInputError("completed candle count must be an integer")
    if completed_native_candles < 0:
        raise GapInputError("completed candle count cannot be negative")
    return GapAge(
        rule_id=DISCOVERY_RULE,
        completed_native_candles=completed_native_candles,
        expired=None,
        status="unresolved",
        reason="fvg_max_age_unresolved",
    )


def entry_limit(bounds: GapBounds, *, as_of: datetime | str) -> EntryQuote:
    """Exact 50% midpoint after C3 has closed. This quote is not an order."""
    horizon = parse_utc(as_of)
    if horizon < bounds.c3_close_time:
        return EntryQuote(ENTRY_RULE, "unavailable", "completing_bar_not_closed", None, None)
    return EntryQuote(
        ENTRY_RULE,
        "ready",
        "wick_to_wick_midpoint",
        bounds.midpoint,
        bounds.c3_close_time,
    )


def assess_limit_fill(
    *,
    side: str,
    limit: Decimal | None,
    bid: Decimal | None,
    ask: Decimal | None,
) -> FillAssessment:
    """Buy uses Ask. Sell uses Bid. An OHLC wick is not an input and is not a fill."""
    if limit is None:
        return FillAssessment(ENTRY_RULE, side, "unavailable", "limit_missing")
    if side == "buy":
        if ask is None:
            return FillAssessment(ENTRY_RULE, side, "quote_missing", "ask_missing")
        if _decimal(ask, "ask") <= limit:
            return FillAssessment(ENTRY_RULE, side, "quote_reaches_limit", "ask_at_or_below_limit")
        return FillAssessment(ENTRY_RULE, side, "quote_short", "ask_above_limit")
    if side == "sell":
        if bid is None:
            return FillAssessment(ENTRY_RULE, side, "quote_missing", "bid_missing")
        if _decimal(bid, "bid") >= limit:
            return FillAssessment(ENTRY_RULE, side, "quote_reaches_limit", "bid_at_or_above_limit")
        return FillAssessment(ENTRY_RULE, side, "quote_short", "bid_below_limit")
    return FillAssessment(ENTRY_RULE, side, "unavailable", "side_invalid")


def normalize_gap(
    bounds: GapBounds,
    *,
    prior_atr: Decimal | None,
    atr_available_time: datetime | str | None,
) -> NormalizedSize:
    """Width divided by the prior ATR. The size floor is zero, so any positive width remains."""
    if prior_atr is None or atr_available_time is None:
        return NormalizedSize(False, "atr_unavailable", bounds.width, None, None)
    try:
        atr = _decimal(prior_atr, "prior_atr")
        available = parse_utc(atr_available_time)
    except (GapInputError, ClockError):
        return NormalizedSize(False, "atr_unavailable", bounds.width, None, None)
    if available > bounds.c3_open_time:
        return NormalizedSize(False, "atr_not_before_c3_open", bounds.width, None, None)
    if atr <= 0:
        return NormalizedSize(False, "atr_not_positive", bounds.width, None, None)
    return NormalizedSize(True, "width_over_prior_atr", bounds.width, atr, bounds.width / atr)


def wilder_atr_14(candles: Sequence[Candle]) -> tuple[Decimal | None, ...]:
    """Prior-close True Range. First value at index 14 is the mean of TR[1]..TR[14].

    Later values use Wilder's recurrence. The series is used as given: gaps are
    not filled. Continuity is a separate gate.
    """
    _require_ordered(candles)
    if not candles:
        return ()
    ranges = _true_ranges(candles)
    values: list[Decimal | None] = [None] * len(candles)
    if len(candles) <= _ATR_PERIOD:
        return tuple(values)
    with localcontext() as ctx:
        ctx.prec = 28
        ctx.rounding = ROUND_HALF_EVEN
        seed = sum(ranges[1 : _ATR_PERIOD + 1], Decimal(0)) / Decimal(_ATR_PERIOD)
        values[_ATR_PERIOD] = seed
        previous = seed
        for index in range(_ATR_PERIOD + 1, len(candles)):
            previous = (previous * Decimal(_ATR_PERIOD - 1) + ranges[index]) / Decimal(_ATR_PERIOD)
            values[index] = previous
    return tuple(values)


def prior_atr_before_c3(candles: Sequence[Candle], c3_index: int) -> AtrAvailability:
    """ATR of the previous bar, available when that bar's close is at or before C3's open.

    The previous bar's range excludes C3. On a continuous series its close equals
    C3's open, which is the prior ATR named by K-ENTRY-03.
    """
    _require_ordered(candles)
    if isinstance(c3_index, bool) or not isinstance(c3_index, int):
        raise GapInputError("c3_index must be an integer")
    if c3_index < 1 or c3_index >= len(candles):
        return AtrAvailability(False, "atr_unavailable", None, None, DISCOVERY_RULE)
    series = wilder_atr_14(candles)
    previous = c3_index - 1
    value = series[previous]
    available = candles[previous].close_time
    if value is None or available > candles[c3_index].open_time:
        reason = "atr_not_before_c3_open" if value is not None else "atr_unavailable"
        return AtrAvailability(False, reason, None, None, DISCOVERY_RULE)
    return AtrAvailability(True, "prior_atr_available", value, available, DISCOVERY_RULE)


def assess_three_candle(
    c1: Candle,
    c2: Candle,
    c3: Candle,
    minutes: Sequence[Candle],
    *,
    as_of: datetime | str,
    gaps: Sequence[Gap] = (),
    markers: Sequence[datetime | str] = (),
    closures: Sequence[tuple[datetime | str, datetime | str]] = (),
) -> ThreeCandleAssessment:
    """Check the specified three-candle constraints. Do not invent the gap zone."""
    continuity = assess_gap_pairs(
        c1,
        c2,
        c3,
        minutes,
        as_of=as_of,
        gaps=gaps,
        markers=markers,
        closures=closures,
    )
    composite = tuple(
        assess_composite(
            candle,
            minutes,
            as_of=as_of,
            gaps=gaps,
            markers=markers,
            closures=closures,
        )
        for candle in (c1, c2, c3)
    )
    return ThreeCandleAssessment(
        rule_id=DISCOVERY_RULE,
        structure_status="unspecified",
        reason="fvg_structure_unspecified",
        discovered_bounds=None,
        continuity=continuity,
        composite=composite,
    )


def selected_gap_quote(
    *,
    low: Decimal,
    high: Decimal,
    timeframe: str,
    c3_open_time: datetime | str,
    c3_close_time: datetime | str,
    as_of: datetime | str,
    prior_atr: Decimal | None = None,
    atr_available_time: datetime | str | None = None,
    side: str | None = None,
    bid: Decimal | None = None,
    ask: Decimal | None = None,
    completed_native_candles: int = 0,
) -> SelectedGap:
    """Quote a gap that was already selected. Discovery of the zone is separate."""
    age = gap_age(completed_native_candles)
    selected = gap_bounds(
        low=low,
        high=high,
        timeframe=timeframe,
        c3_open_time=c3_open_time,
        c3_close_time=c3_close_time,
    )
    if not selected.ok or selected.bounds is None:
        return SelectedGap(
            (DISCOVERY_RULE, ENTRY_RULE),
            None,
            None,
            None,
            None,
            age,
            selected.reason,
        )
    bounds = selected.bounds
    entry = entry_limit(bounds, as_of=as_of)
    normalized = normalize_gap(
        bounds,
        prior_atr=prior_atr,
        atr_available_time=atr_available_time,
    )
    fill = None
    if side is not None:
        fill = assess_limit_fill(side=side, limit=entry.limit, bid=bid, ask=ask)
    return SelectedGap(
        (DISCOVERY_RULE, ENTRY_RULE),
        bounds,
        entry,
        normalized,
        fill,
        age,
        "selected_gap",
    )


def _require_ordered(candles: Sequence[Candle]) -> None:
    timeframe = None
    previous: datetime | None = None
    for candle in candles:
        if timeframe is None:
            timeframe = candle.timeframe
        elif candle.timeframe != timeframe:
            raise GapInputError("ATR series must be one timeframe")
        if previous is not None and candle.open_time <= previous:
            raise GapInputError("ATR series must be strictly ordered")
        previous = candle.open_time


def _true_ranges(candles: Sequence[Candle]) -> list[Decimal]:
    ranges: list[Decimal] = []
    previous_close: Decimal | None = None
    for candle in candles:
        high_low = candle.high - candle.low
        if previous_close is None:
            ranges.append(high_low)
        else:
            ranges.append(
                max(
                    high_low,
                    abs(candle.high - previous_close),
                    abs(candle.low - previous_close),
                )
            )
        previous_close = candle.close
    return ranges


def _decimal(value: Decimal | int, field: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        raise GapInputError(f"{field} must be a decimal")
    number = Decimal(value)
    if not number.is_finite():
        raise GapInputError(f"{field} must be finite")
    return number

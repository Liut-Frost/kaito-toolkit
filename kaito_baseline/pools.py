"""Specified pool, sweep, and swing lifecycle.

Age baselines of 20 completed candles apply only to an M5 external pool and
an M3 internal pool. They are calibration baselines, not optima. M15 external
and M5 internal ages are not invented. LTH/LTL promotion is not invented.
The two-candle body test from the legacy scanner is not applied.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Sequence

from .bars import Candle
from .causal import strict_before
from .clock import ClockError, parse_utc

POOL_RULE = "K-POOL-01"
SWEEP_EVENT_RULE = "K-SWEEP-01"
SWEEP_CONFIRM_RULE = "K-SWEEP-02"
RAID_RULE = "K-RAID-01"
SEQUENCE_RULE = "U-TF-SEQ"
SWING_CONFIRM_RULE = "K-STRUCT-02"
SWING_ANCHOR_RULE = "K-STRUCT-03"
SWING_TIE_RULE = "K-STRUCT-05"
STRUCTURE_RULE = "K-STRUCT-01"
M5_EXTERNAL_AGE_BASELINE = 20
M3_INTERNAL_AGE_BASELINE = 20
_WINNING_TIERS = frozenset({"m15_external", "m5_internal"})
_SIDES = frozenset({"buy_side", "sell_side"})


class PoolsError(ValueError):
    """A pool or swing input is not well formed."""


@dataclass(frozen=True)
class Pool:
    pool_id: str
    source_category: str
    timeframe: str
    tier: str
    side: str
    level: Decimal
    confirmed_index: int
    confirmation_time: datetime


@dataclass(frozen=True)
class Consumption:
    rule_id: str
    consumed: bool
    reason: str
    index: int | None


@dataclass(frozen=True)
class AgeResult:
    rule_id: str
    status: str
    reason: str
    completed_candles: int | None
    baseline: int | None


@dataclass(frozen=True)
class SweepTiming:
    rule_id: str
    event_index: int
    event_time: datetime
    confirmation_index: int
    availability_time: datetime | None
    knowable: bool
    reason: str


@dataclass(frozen=True)
class SweepObservation:
    rule_ids: tuple[str, ...]
    timing: SweepTiming
    raid_through: bool
    status: str
    reason: str


@dataclass(frozen=True)
class Quote:
    time: datetime
    bid: Decimal
    ask: Decimal


@dataclass(frozen=True)
class RaidReference:
    rule_id: str
    ok: bool
    reason: str
    side: str
    price: Decimal | None
    quote_time: datetime | None


@dataclass(frozen=True)
class PoiZone:
    low: Decimal
    high: Decimal


@dataclass(frozen=True)
class PoiInteraction:
    ok: bool
    reason: str
    touch_index: int | None


@dataclass(frozen=True)
class Qualification:
    status: str
    reasons: tuple[str, ...]
    rule_ids: tuple[str, ...]


@dataclass(frozen=True)
class Candidate:
    pool: Pool
    qualification: str
    distance: Decimal | None = None
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class TierSelection:
    rule_id: str
    status: str
    reason: str
    winner_id: str | None
    winning_tier: str | None
    candidates: tuple[Candidate, ...]


@dataclass(frozen=True)
class SwingOrigin:
    kind: str
    anchor_index: int
    pivot_time: datetime
    level: Decimal
    plateau_last_index: int
    rule_id: str


@dataclass(frozen=True)
class ConfirmedSwing:
    origin: SwingOrigin
    confirmation_index: int
    confirmation_time: datetime
    rule_id: str


@dataclass(frozen=True)
class SwingBook:
    swings: tuple[ConfirmedSwing, ...] = ()


@dataclass(frozen=True)
class SwingConfirmation:
    ok: bool
    reason: str
    book: SwingBook
    swing: ConfirmedSwing | None


@dataclass(frozen=True)
class PivotTie:
    ok: bool
    reason: str
    pivot: SwingOrigin | None
    rule_id: str


def make_pool(
    *,
    pool_id: str,
    source_category: str,
    timeframe: str,
    tier: str,
    side: str,
    level: Decimal,
    confirmed_index: int,
    confirmation_time: datetime | str,
) -> Pool:
    if not all(isinstance(item, str) and item for item in (pool_id, source_category, timeframe, tier)):
        raise PoolsError("pool identity fields are required")
    if side not in _SIDES:
        raise PoolsError("pool side is buy_side or sell_side")
    if isinstance(confirmed_index, bool) or not isinstance(confirmed_index, int) or confirmed_index < 0:
        raise PoolsError("confirmed_index must be a non-negative integer")
    try:
        price = _decimal(level, "level")
        confirmed = parse_utc(confirmation_time)
    except (PoolsError, ClockError) as exc:
        raise PoolsError("pool level or confirmation time is invalid") from exc
    return Pool(
        pool_id,
        source_category,
        timeframe,
        tier,
        side,
        price,
        confirmed_index,
        confirmed,
    )


def consumption_before_sweep(
    pool: Pool,
    candles: Sequence[Candle],
    sweep_index: int,
    *,
    as_of: datetime | str,
) -> Consumption:
    """Wick touch strictly after confirmation and strictly before the sweep.

    A completed bar whose range contains the level consumes the pool. Equality
    is a touch. The sweep bar itself is outside this window.
    """
    horizon = parse_utc(as_of)
    if not isinstance(sweep_index, int) or isinstance(sweep_index, bool):
        raise PoolsError("sweep_index must be an integer")
    for index, candle in enumerate(candles):
        if index <= pool.confirmed_index or index >= sweep_index:
            continue
        if candle.close_time > horizon or candle.timeframe != pool.timeframe:
            continue
        if candle.low <= pool.level <= candle.high:
            return Consumption(POOL_RULE, True, "wick_touch", index)
    return Consumption(POOL_RULE, False, "not_consumed", None)


def pool_age(pool: Pool, sweep_index: int) -> AgeResult:
    """Apply a stated age baseline only. Missing baselines stay unresolved."""
    if not isinstance(sweep_index, int) or isinstance(sweep_index, bool):
        raise PoolsError("sweep_index must be an integer")
    if sweep_index <= pool.confirmed_index:
        return AgeResult(POOL_RULE, "not_causal", "pool_not_before_raid", None, None)
    completed = sweep_index - pool.confirmed_index
    baseline = _age_baseline(pool)
    if baseline is None:
        return AgeResult(POOL_RULE, "unresolved", "pool_age_unresolved", completed, None)
    if completed > baseline:
        return AgeResult(POOL_RULE, "expired", "pool_age_expired", completed, baseline)
    return AgeResult(POOL_RULE, "within_baseline", "within_age_baseline", completed, baseline)


def raid_through(pool: Pool, candle: Candle) -> bool:
    """Buy-side raid is a high strictly above the pool. Sell-side is a low strictly below."""
    if pool.side == "buy_side":
        return candle.high > pool.level
    if pool.side == "sell_side":
        return candle.low < pool.level
    raise PoolsError("pool side is buy_side or sell_side")


def sweep_timing(
    candles: Sequence[Candle],
    sweep_index: int,
    *,
    as_of: datetime | str,
) -> SweepTiming:
    """Event time is the wick bar. Availability is the close of sweep_index + 2."""
    horizon = parse_utc(as_of)
    _require_index(sweep_index, len(candles))
    confirmation_index = sweep_index + 2
    wick = candles[sweep_index]
    event_time = wick.open_time
    if wick.close_time > horizon:
        return SweepTiming(
            SWEEP_CONFIRM_RULE,
            sweep_index,
            event_time,
            confirmation_index,
            None,
            False,
            "forming_sweep_bar",
        )
    if confirmation_index >= len(candles):
        return SweepTiming(
            SWEEP_CONFIRM_RULE,
            sweep_index,
            event_time,
            confirmation_index,
            None,
            False,
            "confirmation_bar_absent",
        )
    availability = candles[confirmation_index].close_time
    if availability > horizon:
        return SweepTiming(
            SWEEP_CONFIRM_RULE,
            sweep_index,
            event_time,
            confirmation_index,
            availability,
            False,
            "confirmation_bar_not_closed",
        )
    return SweepTiming(
        SWEEP_CONFIRM_RULE,
        sweep_index,
        event_time,
        confirmation_index,
        availability,
        True,
        "confirmation_closed",
    )


def observe_sweep(
    pool: Pool,
    candles: Sequence[Candle],
    sweep_index: int,
    *,
    as_of: datetime | str,
) -> SweepObservation:
    """Raid-through is separate from confirmation. No body-back-inside test is added."""
    timing = sweep_timing(candles, sweep_index, as_of=as_of)
    rules = (SWEEP_EVENT_RULE, SWEEP_CONFIRM_RULE)
    if timing.reason == "forming_sweep_bar":
        return SweepObservation(rules, timing, False, "pending_confirmation", "forming_sweep_bar")
    pierced = raid_through(pool, candles[sweep_index])
    if not pierced:
        return SweepObservation(rules, timing, False, "no_raid", "raid_through_required")
    if not timing.knowable:
        return SweepObservation(rules, timing, True, "pending_confirmation", timing.reason)
    return SweepObservation(rules, timing, True, "raid_observed", "confirmation_closed")


def pre_raid_reference(
    side: str,
    raid_time: datetime | str,
    quotes: Sequence[Quote],
) -> RaidReference:
    """Sell-side uses Bid. Buy-side uses Ask. The quote timestamp is strictly before the raid."""
    if side not in _SIDES:
        return RaidReference(RAID_RULE, False, "side_invalid", side, None, None)
    try:
        raid = parse_utc(raid_time)
    except ClockError:
        return RaidReference(RAID_RULE, False, "timestamp_rejected", side, None, None)
    earlier = []
    for quote in quotes:
        try:
            stamp = parse_utc(quote.time)
        except ClockError:
            return RaidReference(RAID_RULE, False, "timestamp_rejected", side, None, None)
        if strict_before(stamp, raid):
            earlier.append((stamp, quote))
    if not earlier:
        return RaidReference(RAID_RULE, False, "reference_missing", side, None, None)
    latest = max(stamp for stamp, _quote in earlier)
    same = [quote for stamp, quote in earlier if stamp == latest]
    field = "bid" if side == "sell_side" else "ask"
    prices = []
    for quote in same:
        raw = quote.bid if field == "bid" else quote.ask
        try:
            price = _decimal(raw, field)
        except PoolsError:
            return RaidReference(RAID_RULE, False, "reference_invalid", side, None, None)
        if price <= 0:
            return RaidReference(RAID_RULE, False, "reference_invalid", side, None, None)
        prices.append(price)
    if len(set(prices)) != 1:
        return RaidReference(RAID_RULE, False, "reference_conflict", side, None, latest)
    reason = "pre_raid_bid" if field == "bid" else "pre_raid_ask"
    return RaidReference(RAID_RULE, True, reason, side, prices[0], latest)


def context_side(context: str | None) -> str | None:
    """Demand expects sell-side. Supply expects buy-side. Other labels are unspecified."""
    if context in {"demand", "low_side"}:
        return "sell_side"
    if context in {"supply", "high_side"}:
        return "buy_side"
    return None


def assess_poi_interaction(
    *,
    zone: PoiZone | None,
    context_valid: bool | None,
    candles: Sequence[Candle],
    sweep_index: int,
    as_of: datetime | str,
) -> PoiInteraction:
    """M5 touch must finish at or before the sweep opens. The first touch cannot be the raid bar.

    context_valid is an attestation that the parent M15 zone is already valid in
    Daily, H4, and M15 context. This function does not detect that context.
    """
    if context_valid is None or zone is None:
        return PoiInteraction(False, "poi_context_unresolved", None)
    if context_valid is False:
        return PoiInteraction(False, "poi_context_rejected", None)
    if zone.high < zone.low:
        return PoiInteraction(False, "poi_bounds_invalid", None)
    _require_index(sweep_index, len(candles))
    try:
        horizon = parse_utc(as_of)
    except ClockError:
        return PoiInteraction(False, "timestamp_rejected", None)
    if any(candle.timeframe != "M5" for candle in candles):
        return PoiInteraction(False, "poi_timeframe", None)
    sweep = candles[sweep_index]
    if sweep.close_time > horizon:
        return PoiInteraction(False, "forming_sweep_bar", None)
    overlaps = [
        index
        for index, candle in enumerate(candles)
        if candle.close_time <= horizon and candle.low <= zone.high and candle.high >= zone.low
    ]
    if not overlaps:
        return PoiInteraction(False, "no_poi_touch", None)
    first = overlaps[0]
    if first == sweep_index:
        return PoiInteraction(False, "ambiguous_first_touch", first)
    touch = candles[first]
    if touch.close_time > sweep.open_time:
        return PoiInteraction(False, "poi_touch_after_sweep_open", first)
    return PoiInteraction(True, "poi_touch_before_sweep", first)


def lifecycle_qualification(
    pool: Pool,
    *,
    sweep_index: int,
    consumed: bool,
    context: str | None,
    poi: PoiInteraction | None,
    reference_ok: bool,
) -> Qualification:
    """Separate a known failure from an unresolved age or point-of-interest input."""
    hard: list[str] = []
    soft: list[str] = []
    if sweep_index <= pool.confirmed_index:
        hard.append("pool_not_before_raid")
    if consumed:
        hard.append("pool_consumed")
    expected = context_side(context)
    if expected is None:
        soft.append("context_unspecified")
    elif pool.side != expected:
        hard.append("context_side_mismatch")
    age = pool_age(pool, sweep_index) if sweep_index > pool.confirmed_index else None
    if age is not None and age.status in {"expired", "not_causal"}:
        hard.append(age.reason)
    elif age is not None and age.status == "unresolved":
        soft.append(age.reason)
    if pool.tier == "m5_internal":
        if poi is None or poi.reason == "poi_context_unresolved":
            soft.append("poi_context_unresolved")
        elif not poi.ok:
            hard.append(poi.reason)
    if not reference_ok:
        soft.append("raid_reference_missing")
    if pool.tier not in _WINNING_TIERS:
        hard.append("tier_not_in_sequence")
    if hard:
        status = "no"
        reasons = tuple(hard)
    elif soft:
        status = "unresolved"
        reasons = tuple(soft)
    else:
        status = "yes"
        reasons = ()
    return Qualification(status, reasons, (POOL_RULE, SEQUENCE_RULE, RAID_RULE))


def reference_distance(level: Decimal, reference: RaidReference) -> Decimal | None:
    """Absolute distance from the pool to the pre-raid reference. A midpoint is not accepted."""
    if not reference.ok or reference.price is None:
        return None
    return abs(_decimal(level, "level") - reference.price)


def select_pools(candidates: Sequence[Candidate]) -> TierSelection:
    """M15 external first. M5 internal only when every M15 candidate is a known no.

    An unresolved M15 candidate blocks the fallback. Nearest distance wins inside
    the chosen tier. An equal distance has no winner. Every candidate is kept.
    """
    preserved = tuple(sorted(candidates, key=lambda item: item.pool.pool_id))
    m15 = [item for item in preserved if item.pool.tier == "m15_external"]
    blocked = _unresolved(m15)
    if blocked is not None:
        return _selection("unresolved", "m15_qualification_unresolved", None, None, preserved)
    chosen = [item for item in m15 if item.qualification == "yes"]
    if chosen:
        return _nearest(chosen, "m15_external", preserved)
    m5 = [item for item in preserved if item.pool.tier == "m5_internal"]
    blocked = _unresolved(m5)
    if blocked is not None:
        return _selection("unresolved", "m5_qualification_unresolved", None, None, preserved)
    chosen = [item for item in m5 if item.qualification == "yes"]
    if chosen:
        return _nearest(chosen, "m5_internal", preserved)
    return _selection("none", "no_qualifying_pool", None, None, preserved)


def swing_origins(candles: Sequence[Candle], *, as_of: datetime | str) -> tuple[SwingOrigin, ...]:
    """A higher high or lower low starts one swing. Equal prices keep the first anchor."""
    horizon = parse_utc(as_of)
    indexes = [index for index, candle in enumerate(candles) if candle.close_time <= horizon]
    origins: list[SwingOrigin] = []
    origins.extend(_plateaus(candles, indexes, "swing_high"))
    origins.extend(_plateaus(candles, indexes, "swing_low"))
    origins.sort(key=lambda item: (item.anchor_index, item.kind))
    return tuple(origins)


def confirm_swing(
    book: SwingBook,
    origin: SwingOrigin,
    confirmation_index: int,
    candles: Sequence[Candle],
    *,
    as_of: datetime | str,
) -> SwingConfirmation:
    """Store the confirmation index once. Later bars do not revise it."""
    horizon = parse_utc(as_of)
    if not isinstance(confirmation_index, int) or isinstance(confirmation_index, bool):
        raise PoolsError("confirmation_index must be an integer")
    if confirmation_index <= origin.anchor_index:
        return SwingConfirmation(False, "confirmation_before_pivot", book, None)
    if confirmation_index >= len(candles):
        return SwingConfirmation(False, "confirmation_bar_absent", book, None)
    bar = candles[confirmation_index]
    if bar.close_time > horizon:
        return SwingConfirmation(False, "confirmation_bar_not_closed", book, None)
    if bar.close_time == origin.pivot_time:
        return SwingConfirmation(False, "confirmation_time_not_distinct", book, None)
    existing = _stored(book, origin)
    if existing is not None:
        if existing.confirmation_index != confirmation_index:
            return SwingConfirmation(False, "confirmation_write_once", book, None)
        return SwingConfirmation(True, "confirmation_unchanged", book, existing)
    swing = ConfirmedSwing(origin, confirmation_index, bar.close_time, SWING_CONFIRM_RULE)
    return SwingConfirmation(True, "confirmed", SwingBook(book.swings + (swing,)), swing)


def available_swings(book: SwingBook, as_of: datetime | str) -> tuple[ConfirmedSwing, ...]:
    """Hide a swing until its confirmation bar has closed."""
    horizon = parse_utc(as_of)
    return tuple(swing for swing in book.swings if swing.confirmation_time <= horizon)


def latest_equal_pivot(origins: Sequence[SwingOrigin]) -> PivotTie:
    """An equal-price tie uses the latest pivot and does not move a plateau anchor."""
    if not origins:
        return PivotTie(False, "no_pivots", None, SWING_TIE_RULE)
    kind = origins[0].kind
    level = origins[0].level
    if any(item.kind != kind or item.level != level for item in origins):
        return PivotTie(False, "not_a_price_tie", None, SWING_TIE_RULE)
    latest = max(item.pivot_time for item in origins)
    tied = [item for item in origins if item.pivot_time == latest]
    if len(tied) != 1:
        return PivotTie(False, "pivot_time_tie", None, SWING_TIE_RULE)
    return PivotTie(True, "latest_pivot", tied[0], SWING_TIE_RULE)


def body_break(*, close: Decimal, level: Decimal, direction: str) -> bool:
    """K-STRUCT-01. Only a body close beyond the level is a break."""
    price = _decimal(close, "close")
    barrier = _decimal(level, "level")
    if direction == "up":
        return price > barrier
    if direction == "down":
        return price < barrier
    raise PoolsError("direction must be up or down")


def _age_baseline(pool: Pool) -> int | None:
    if pool.tier == "m5_external" and pool.timeframe == "M5":
        return M5_EXTERNAL_AGE_BASELINE
    if pool.tier == "m3_internal" and pool.timeframe == "M3":
        return M3_INTERNAL_AGE_BASELINE
    return None


def _selection(
    status: str,
    reason: str,
    winner_id: str | None,
    winning_tier: str | None,
    candidates: tuple[Candidate, ...],
) -> TierSelection:
    return TierSelection(SEQUENCE_RULE, status, reason, winner_id, winning_tier, candidates)


def _unresolved(candidates: Sequence[Candidate]) -> str | None:
    if any(item.qualification not in {"yes", "no"} for item in candidates):
        return "unresolved"
    return None


def _nearest(
    chosen: Sequence[Candidate],
    tier: str,
    preserved: tuple[Candidate, ...],
) -> TierSelection:
    if any(item.distance is None for item in chosen):
        return _selection("unresolved", "distance_missing", None, None, preserved)
    best = min(item.distance for item in chosen if item.distance is not None)
    winners = [item for item in chosen if item.distance == best]
    if len(winners) != 1:
        return _selection("tie", "equal_nearest_tie", None, None, preserved)
    return _selection("selected", "nearest_pool", winners[0].pool.pool_id, tier, preserved)


def _plateaus(
    candles: Sequence[Candle], indexes: Sequence[int], kind: str
) -> list[SwingOrigin]:
    origins: list[SwingOrigin] = []
    position = 1
    while position < len(indexes):
        current = indexes[position]
        previous = indexes[position - 1]
        started = _starts_plateau(candles[current], candles[previous], kind)
        if not started:
            position += 1
            continue
        level = candles[current].high if kind == "swing_high" else candles[current].low
        end_position = position
        while end_position + 1 < len(indexes):
            follower = candles[indexes[end_position + 1]]
            follower_level = follower.high if kind == "swing_high" else follower.low
            if follower_level != level:
                break
            end_position += 1
        origins.append(
            SwingOrigin(
                kind,
                current,
                candles[current].open_time,
                level,
                indexes[end_position],
                SWING_ANCHOR_RULE,
            )
        )
        position = end_position + 1
    return origins


def _starts_plateau(current: Candle, previous: Candle, kind: str) -> bool:
    if kind == "swing_high":
        return current.high > previous.high
    return current.low < previous.low


def _stored(book: SwingBook, origin: SwingOrigin) -> ConfirmedSwing | None:
    key = (origin.kind, origin.anchor_index, origin.level)
    for swing in book.swings:
        stored = swing.origin
        if (stored.kind, stored.anchor_index, stored.level) == key:
            return swing
    return None


def _require_index(index: int, length: int) -> None:
    if isinstance(index, bool) or not isinstance(index, int) or index < 0 or index >= length:
        raise PoolsError("index is outside the series")


def _decimal(value: Decimal | int, field: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        raise PoolsError(f"{field} must be a decimal")
    number = Decimal(value)
    if not number.is_finite():
        raise PoolsError(f"{field} must be finite")
    return number

"""K-CAUSAL-01 closed-bar batches, prefix replay, and M1 continuity.

Events that share one canonical UTC close are one batch. The batch is
validated and deduplicated before evaluation. Identity sort is a record key,
not an order inside the timestamp. A strictly-before comparison stays strict.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Callable, Mapping, Sequence

from .bars import Candle, Gap
from .clock import ClockError, parse_utc

RULE_ID = "K-CAUSAL-01"
_MINUTE = timedelta(minutes=1)
_COMPOSITE_BARS = {"M5": 5, "M3": 3}


class CausalError(ValueError):
    """A causal input is not a well-formed event or candle."""


@dataclass(frozen=True)
class Event:
    identity: str
    availability_time: datetime
    kind: str
    payload: tuple[tuple[str, str], ...]
    source_id: str = ""


@dataclass(frozen=True)
class Batch:
    availability_time: datetime
    events: tuple[Event, ...]
    duplicate_count: int


@dataclass(frozen=True)
class Decision:
    batch_time: datetime
    identity: str
    rule_id: str
    status: str
    reason: str


@dataclass(frozen=True)
class Book:
    batches: tuple[Batch, ...] = ()
    decisions: tuple[Decision, ...] = ()


@dataclass(frozen=True)
class ExtendResult:
    ok: bool
    book: Book
    reason: str
    forming_excluded: int = 0
    rejected_identities: tuple[str, ...] = ()


@dataclass(frozen=True)
class ContinuityResult:
    status: str
    rule_id: str
    reason: str


Evaluate = Callable[[Batch, Book], tuple[Decision, ...]]


def empty_book() -> Book:
    return Book()


def strict_before(left: datetime, right: datetime) -> bool:
    """True only when left is strictly earlier than right. Equality is false."""
    return parse_utc(left) < parse_utc(right)


def make_event(
    identity: str,
    availability_time: datetime | str,
    kind: str,
    payload: Mapping[str, str],
    source_id: str = "",
) -> Event:
    if not isinstance(identity, str) or not identity:
        raise CausalError("identity is required")
    if not isinstance(kind, str) or not kind:
        raise CausalError("kind is required")
    if not isinstance(source_id, str):
        raise CausalError("source_id must be a string")
    fields: list[tuple[str, str]] = []
    for key in payload:
        value = payload[key]
        if not isinstance(key, str) or not isinstance(value, str):
            raise CausalError("payload fields must be strings")
        fields.append((key, value))
    return Event(
        identity=identity,
        availability_time=parse_utc(availability_time),
        kind=kind,
        payload=tuple(sorted(fields)),
        source_id=source_id,
    )


def candle_event(candle: Candle) -> Event:
    """One closed candle as a batch event. The slot ignores source_id."""
    identity = "|".join(
        (
            candle.broker_symbol,
            candle.timeframe,
            candle.open_time.isoformat(),
        )
    )
    payload = {
        "open": format(candle.open, "f"),
        "high": format(candle.high, "f"),
        "low": format(candle.low, "f"),
        "close": format(candle.close, "f"),
        "close_time": candle.close_time.isoformat(),
    }
    return make_event(
        identity,
        candle.availability_time,
        "candle",
        payload,
        candle.source_id,
    )


def extend_book(
    book: Book,
    events: Sequence[Event],
    *,
    as_of: datetime | str,
    evaluate: Evaluate | None = None,
) -> ExtendResult:
    """Ingest closed events. Forming bars are excluded. A bad batch adds nothing.

    Every new timestamp in the call is validated before any of them is evaluated.
    A timestamp already sealed, or earlier than the sealed prefix, is refused
    and the book is left unchanged.
    """
    try:
        horizon = parse_utc(as_of)
    except ClockError:
        return ExtendResult(False, book, "timestamp_rejected")

    closed: list[Event] = []
    forming = 0
    for event in events:
        try:
            availability = parse_utc(event.availability_time)
        except ClockError:
            return ExtendResult(False, book, "timestamp_rejected")
        if availability > horizon:
            forming += 1
            continue
        closed.append(
            Event(
                identity=event.identity,
                availability_time=availability,
                kind=event.kind,
                payload=event.payload,
                source_id=event.source_id,
            )
        )
    if not closed:
        reason = "forming_excluded" if forming else "empty"
        return ExtendResult(True, book, reason, forming_excluded=forming)

    grouped: dict[datetime, list[Event]] = {}
    for event in closed:
        grouped.setdefault(event.availability_time, []).append(event)

    last = book.batches[-1].availability_time if book.batches else None
    prepared: list[Batch] = []
    for stamp in sorted(grouped):
        if last is not None and stamp <= last:
            reason = "late_batch_member" if stamp == last else "retrospective_timestamp"
            return ExtendResult(
                False,
                book,
                reason,
                forming_excluded=forming,
                rejected_identities=tuple(sorted(event.identity for event in grouped[stamp])),
            )
        batch, conflict_ids = _build_batch(stamp, grouped[stamp])
        if conflict_ids:
            return ExtendResult(
                False,
                book,
                "identity_conflict",
                forming_excluded=forming,
                rejected_identities=conflict_ids,
            )
        prepared.append(batch)

    decide = evaluate if evaluate is not None else _accept_batch
    decisions = list(book.decisions)
    batches = list(book.batches)
    current = book
    for batch in prepared:
        produced = tuple(decide(batch, current))
        decisions.extend(produced)
        batches.append(batch)
        current = Book(batches=tuple(batches), decisions=tuple(decisions))
    return ExtendResult(True, current, "accepted", forming_excluded=forming)


def decisions_through(book: Book, until: datetime | str) -> tuple[Decision, ...]:
    horizon = parse_utc(until)
    return tuple(item for item in book.decisions if item.batch_time <= horizon)


def assess_composite(
    composite: Candle,
    minutes: Sequence[Candle],
    *,
    as_of: datetime | str,
    gaps: Sequence[Gap] = (),
    markers: Sequence[datetime | str] = (),
    closures: Sequence[tuple[datetime | str, datetime | str]] = (),
) -> ContinuityResult:
    """Require 5 exact M1 bars for M5 and 3 for M3. Other timeframes are not counted."""
    try:
        horizon = parse_utc(as_of)
    except ClockError:
        return ContinuityResult("failed", RULE_ID, "timestamp_rejected")
    if composite.timeframe not in _COMPOSITE_BARS:
        return ContinuityResult("not_applicable", RULE_ID, "composite_count_not_defined")
    if composite.close_time > horizon:
        return ContinuityResult("failed", RULE_ID, "forming_composite")
    required = _COMPOSITE_BARS[composite.timeframe]
    if composite.close_time - composite.open_time != required * _MINUTE:
        return ContinuityResult("failed", RULE_ID, "span_mismatch")
    blocked = _known_block(
        composite.broker_symbol,
        composite.open_time,
        composite.close_time,
        gaps,
        markers,
        closures,
    )
    if blocked is not None:
        return blocked
    visible = [
        bar
        for bar in minutes
        if bar.close_time <= horizon and bar.timeframe == "M1" and bar.broker_symbol == composite.broker_symbol
    ]
    covered = _minute_cover(composite.open_time, composite.close_time, visible)
    if covered.reason != "continuous":
        if len([bar for bar in visible if composite.open_time <= bar.open_time < composite.close_time]) != required:
            return ContinuityResult("failed", RULE_ID, "count_mismatch")
        return covered
    inside = [bar for bar in visible if composite.open_time <= bar.open_time < composite.close_time]
    if not _aggregates(composite, inside):
        return ContinuityResult("failed", RULE_ID, "composite_ohlc_mismatch")
    return ContinuityResult("passed", RULE_ID, "continuous")


def assess_gap_pairs(
    c1: Candle,
    c2: Candle,
    c3: Candle,
    minutes: Sequence[Candle],
    *,
    as_of: datetime | str,
    gaps: Sequence[Gap] = (),
    markers: Sequence[datetime | str] = (),
    closures: Sequence[tuple[datetime | str, datetime | str]] = (),
) -> ContinuityResult:
    """Exact M1 continuity for C1–C2 and for C2–C3. A known hole fails closed."""
    try:
        horizon = parse_utc(as_of)
    except ClockError:
        return ContinuityResult("failed", RULE_ID, "timestamp_rejected")
    if c1.timeframe != c2.timeframe or c2.timeframe != c3.timeframe:
        return ContinuityResult("failed", RULE_ID, "timeframe_mismatch")
    if not (c1.open_time < c2.open_time < c3.open_time):
        return ContinuityResult("failed", RULE_ID, "candle_order")
    if c3.close_time > horizon:
        return ContinuityResult("failed", RULE_ID, "forming_bar")
    symbol = c1.broker_symbol
    if c2.broker_symbol != symbol or c3.broker_symbol != symbol:
        return ContinuityResult("failed", RULE_ID, "symbol_mismatch")
    visible = [
        bar
        for bar in minutes
        if bar.close_time <= horizon and bar.timeframe == "M1" and bar.broker_symbol == symbol
    ]
    for left, right in ((c1, c2), (c2, c3)):
        blocked = _known_block(symbol, left.open_time, right.close_time, gaps, markers, closures)
        if blocked is not None:
            return blocked
        covered = _minute_cover(left.open_time, right.close_time, visible)
        if covered.reason != "continuous":
            return covered
    return ContinuityResult("passed", RULE_ID, "continuous")


def _accept_batch(batch: Batch, _prior: Book) -> tuple[Decision, ...]:
    return tuple(
        Decision(
            batch_time=batch.availability_time,
            identity=event.identity,
            rule_id=RULE_ID,
            status="accepted",
            reason="deduplicated",
        )
        for event in batch.events
    )


def _build_batch(
    stamp: datetime, events: Sequence[Event]
) -> tuple[Batch | None, tuple[str, ...]]:
    grouped: dict[str, list[Event]] = {}
    for event in events:
        if not event.identity:
            return None, ("",)
        grouped.setdefault(event.identity, []).append(event)
    conflicts: list[str] = []
    kept: list[Event] = []
    duplicates = 0
    for identity, group in grouped.items():
        signatures = {(item.kind, item.payload) for item in group}
        if len(signatures) > 1:
            conflicts.append(identity)
            continue
        chosen = min(group, key=lambda item: item.source_id)
        kept.append(chosen)
        duplicates += len(group) - 1
    if conflicts:
        return None, tuple(sorted(conflicts))
    kept.sort(key=lambda item: item.identity)
    return Batch(stamp, tuple(kept), duplicates), ()


def _known_block(
    symbol: str,
    start: datetime,
    end: datetime,
    gaps: Sequence[Gap],
    markers: Sequence[datetime | str],
    closures: Sequence[tuple[datetime | str, datetime | str]],
) -> ContinuityResult | None:
    for gap in gaps:
        if gap.broker_symbol == symbol and gap.start < end and gap.end > start:
            return ContinuityResult("failed", RULE_ID, "known_gap")
    for marker in markers:
        try:
            instant = parse_utc(marker)
        except ClockError:
            return ContinuityResult("failed", RULE_ID, "timestamp_rejected")
        if start <= instant < end:
            return ContinuityResult("failed", RULE_ID, "known_marker")
    for raw_start, raw_end in closures:
        try:
            close_start = parse_utc(raw_start)
            close_end = parse_utc(raw_end)
        except ClockError:
            return ContinuityResult("failed", RULE_ID, "timestamp_rejected")
        if close_start < end and close_end > start:
            return ContinuityResult("failed", RULE_ID, "known_closure")
    return None


def _minute_cover(
    start: datetime, end: datetime, minutes: Sequence[Candle]
) -> ContinuityResult:
    if (end - start) % _MINUTE != timedelta(0):
        return ContinuityResult("failed", RULE_ID, "span_not_minute_aligned")
    inside = [bar for bar in minutes if start <= bar.open_time < end]
    for bar in inside:
        if not _finite_ohlc(bar):
            return ContinuityResult("failed", RULE_ID, "non_finite_or_inconsistent")
        if bar.close_time - bar.open_time != _MINUTE:
            return ContinuityResult("failed", RULE_ID, "minute_discontinuity")
    opens = [bar.open_time for bar in inside]
    if len(opens) != len(set(opens)):
        return ContinuityResult("failed", RULE_ID, "duplicate_minute")
    if opens != sorted(opens):
        return ContinuityResult("failed", RULE_ID, "unordered")
    expected = int((end - start) / _MINUTE)
    if len(inside) != expected:
        return ContinuityResult("failed", RULE_ID, "minute_discontinuity")
    cursor = start
    for bar in inside:
        if bar.open_time != cursor:
            return ContinuityResult("failed", RULE_ID, "minute_discontinuity")
        cursor += _MINUTE
    if cursor != end:
        return ContinuityResult("failed", RULE_ID, "minute_discontinuity")
    return ContinuityResult("passed", RULE_ID, "continuous")


def _finite_ohlc(candle: Candle) -> bool:
    prices = (candle.open, candle.high, candle.low, candle.close)
    if any(not isinstance(price, Decimal) or not price.is_finite() for price in prices):
        return False
    return (
        candle.high >= candle.low
        and candle.high >= candle.open
        and candle.high >= candle.close
        and candle.low <= candle.open
        and candle.low <= candle.close
    )


def _aggregates(composite: Candle, minutes: Sequence[Candle]) -> bool:
    if not minutes or not _finite_ohlc(composite):
        return False
    return (
        composite.open == minutes[0].open
        and composite.close == minutes[-1].close
        and composite.high == max(bar.high for bar in minutes)
        and composite.low == min(bar.low for bar in minutes)
    )

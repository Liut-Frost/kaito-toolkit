"""Closed-candle records, full-field duplicate checks, and gap records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Mapping, Sequence

from .clock import parse_utc
from .symbols import analytical_symbol

_REQUIRED = (
    "broker_symbol",
    "timeframe",
    "open_time",
    "close_time",
    "open",
    "high",
    "low",
    "close",
    "source_id",
)


class BarsError(ValueError):
    """A candle frame cannot be built."""


@dataclass(frozen=True)
class SlotConflict:
    broker_symbol: str
    timeframe: str
    open_time: datetime
    fields: tuple[str, ...]


class DuplicateConflict(BarsError):
    """Two rows share a slot and differ in at least one market field."""

    def __init__(self, conflicts: Sequence[SlotConflict]):
        self.conflicts = tuple(conflicts)
        self.conflict_count = len(self.conflicts)
        super().__init__(
            f"{self.conflict_count} candle slot(s) contain unequal records"
        )


@dataclass(frozen=True)
class Candle:
    broker_symbol: str
    analytical_symbol: str
    timeframe: str
    open_time: datetime
    close_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    source_id: str
    extras: tuple[tuple[str, object], ...] = ()

    @property
    def event_time(self) -> datetime:
        return self.open_time

    @property
    def availability_time(self) -> datetime:
        return self.close_time

    def extra(self, name: str) -> object:
        for key, value in self.extras:
            if key == name:
                return value
        raise KeyError(name)

    def has_extra(self, name: str) -> bool:
        return any(key == name for key, _value in self.extras)


@dataclass(frozen=True)
class Gap:
    broker_symbol: str
    timeframe: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class SeriesCoverage:
    broker_symbol: str
    analytical_symbol: str
    timeframe: str
    closed_count: int
    first_open: datetime | None
    last_close: datetime | None
    gap_count: int
    identical_duplicate_count: int
    conflict_count: int
    forming_count: int


@dataclass(frozen=True)
class Frame:
    candles: tuple[Candle, ...]
    gaps: tuple[Gap, ...]
    series: tuple[SeriesCoverage, ...]
    identical_duplicate_count: int
    forming_count: int

    @property
    def coverage(self) -> SeriesCoverage:
        if len(self.series) != 1:
            raise BarsError("coverage requires exactly one symbol and timeframe")
        return self.series[0]


@dataclass(frozen=True)
class LoadResult:
    ok: bool
    frame: Frame | None
    conflict_count: int
    conflicts: tuple[SlotConflict, ...]


def load_bars(
    rows: Sequence[Mapping[str, object]],
    *,
    duration: timedelta,
    as_of: datetime,
) -> Frame:
    """Build the closed frame visible at as_of.

    Identical full records in one slot collapse to one candle. Any difference
    in OHLC, close time, volume, spread, or another market field raises
    DuplicateConflict and produces no merged candle.
    """
    if duration <= timedelta(0):
        raise BarsError("duration must be positive")
    as_of_utc = parse_utc(as_of)
    parsed = [_parse_row(row) for row in rows]
    kept, duplicate_counts, _conflicts = _resolve_slots(parsed)
    closed: list[_Row] = []
    forming = 0
    for row in kept:
        if row.close_time <= as_of_utc:
            closed.append(row)
        else:
            forming += 1
    candles = tuple(sorted((_candle(row) for row in closed), key=_order_key))
    gaps = _gaps(closed, duration)
    series = _coverage(
        candles,
        gaps,
        duplicate_counts,
        forming_by_slot=_forming_counts(kept, as_of_utc),
    )
    return Frame(
        candles=candles,
        gaps=gaps,
        series=series,
        identical_duplicate_count=sum(duplicate_counts.values()),
        forming_count=forming,
    )


def load_bars_result(
    rows: Sequence[Mapping[str, object]],
    *,
    duration: timedelta,
    as_of: datetime,
) -> LoadResult:
    """Return a failed result when duplicate records disagree."""
    try:
        frame = load_bars(rows, duration=duration, as_of=as_of)
    except DuplicateConflict as exc:
        return LoadResult(
            ok=False,
            frame=None,
            conflict_count=exc.conflict_count,
            conflicts=exc.conflicts,
        )
    return LoadResult(ok=True, frame=frame, conflict_count=0, conflicts=())


@dataclass(frozen=True)
class _Row:
    broker_symbol: str
    timeframe: str
    open_time: datetime
    close_time: datetime
    source_id: str
    market: tuple[tuple[str, object], ...]

    @property
    def slot(self) -> tuple[str, str, datetime]:
        return (self.broker_symbol, self.timeframe, self.open_time)


def _parse_row(row: Mapping[str, object]) -> _Row:
    missing = [key for key in _REQUIRED if key not in row]
    if missing:
        raise BarsError(f"candle is missing {', '.join(missing)}")
    broker = row["broker_symbol"]
    timeframe = row["timeframe"]
    source_id = row["source_id"]
    if not isinstance(broker, str) or not isinstance(timeframe, str):
        raise BarsError("broker_symbol and timeframe must be strings")
    if not isinstance(source_id, str) or not source_id:
        raise BarsError("source_id must be a non-empty string")
    open_time = parse_utc(row["open_time"])  # type: ignore[arg-type]
    close_time = parse_utc(row["close_time"])  # type: ignore[arg-type]
    if close_time <= open_time:
        raise BarsError("close_time must be strictly after open_time")
    open_price = _number(row["open"], "open")
    high = _number(row["high"], "high")
    low = _number(row["low"], "low")
    close = _number(row["close"], "close")
    _require_consistent_ohlc(open_price, high, low, close)
    market: list[tuple[str, object]] = [
        ("broker_symbol", broker),
        ("timeframe", timeframe),
        ("open_time", open_time),
        ("close_time", close_time),
        ("open", open_price),
        ("high", high),
        ("low", low),
        ("close", close),
    ]
    for key in sorted(row):
        if key in _REQUIRED:
            continue
        market.append((key, _extra_value(row[key], key)))
    return _Row(
        broker_symbol=broker,
        timeframe=timeframe,
        open_time=open_time,
        close_time=close_time,
        source_id=source_id,
        market=tuple(market),
    )


def _resolve_slots(
    rows: Sequence[_Row],
) -> tuple[list[_Row], dict[tuple[str, str, datetime], int], tuple[SlotConflict, ...]]:
    grouped: dict[tuple[str, str, datetime], list[_Row]] = {}
    for row in rows:
        grouped.setdefault(row.slot, []).append(row)
    kept: list[_Row] = []
    duplicates: dict[tuple[str, str, datetime], int] = {}
    conflicts: list[SlotConflict] = []
    for slot, group in grouped.items():
        signatures = {item.market for item in group}
        if len(signatures) > 1:
            conflicts.append(
                SlotConflict(
                    broker_symbol=slot[0],
                    timeframe=slot[1],
                    open_time=slot[2],
                    fields=_differing_fields(group),
                )
            )
            continue
        chosen = min(group, key=lambda item: item.source_id)
        kept.append(chosen)
        extras = len(group) - 1
        if extras:
            duplicates[slot] = extras
    if conflicts:
        raise DuplicateConflict(conflicts)
    return kept, duplicates, ()


def _differing_fields(group: Sequence[_Row]) -> tuple[str, ...]:
    keys = sorted({key for row in group for key, _value in row.market})
    differed: list[str] = []
    for key in keys:
        values = []
        present = []
        for row in group:
            found = [value for name, value in row.market if name == key]
            present.append(bool(found))
            values.append(found[0] if found else None)
        if any(not flag for flag in present) or any(item != values[0] for item in values):
            if key != "broker_symbol" and key != "timeframe" and key != "open_time":
                differed.append(key)
            elif any(item != values[0] for item in values):
                differed.append(key)
    return tuple(differed)


def _forming_counts(rows: Sequence[_Row], as_of: datetime) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = {}
    for row in rows:
        if row.close_time > as_of:
            key = (row.broker_symbol, row.timeframe)
            counts[key] = counts.get(key, 0) + 1
    return counts


def _candle(row: _Row) -> Candle:
    values = dict(row.market)
    extras = tuple(
        (key, value)
        for key, value in row.market
        if key
        not in {
            "broker_symbol",
            "timeframe",
            "open_time",
            "close_time",
            "open",
            "high",
            "low",
            "close",
        }
    )
    return Candle(
        broker_symbol=row.broker_symbol,
        analytical_symbol=analytical_symbol(row.broker_symbol),
        timeframe=row.timeframe,
        open_time=row.open_time,
        close_time=row.close_time,
        open=values["open"],  # type: ignore[arg-type]
        high=values["high"],  # type: ignore[arg-type]
        low=values["low"],  # type: ignore[arg-type]
        close=values["close"],  # type: ignore[arg-type]
        source_id=row.source_id,
        extras=extras,
    )


def _order_key(candle: Candle) -> tuple[datetime, datetime, str, str, str]:
    return (
        candle.availability_time,
        candle.event_time,
        candle.broker_symbol,
        candle.timeframe,
        candle.source_id,
    )


def _gaps(rows: Sequence[_Row], duration: timedelta) -> tuple[Gap, ...]:
    grouped: dict[tuple[str, str], list[_Row]] = {}
    for row in rows:
        grouped.setdefault((row.broker_symbol, row.timeframe), []).append(row)
    gaps: list[Gap] = []
    for (broker, timeframe), series in grouped.items():
        ordered = sorted(series, key=lambda item: item.open_time)
        for earlier, later in zip(ordered, ordered[1:]):
            if later.open_time - earlier.open_time > duration:
                gaps.append(
                    Gap(
                        broker_symbol=broker,
                        timeframe=timeframe,
                        start=earlier.open_time + duration,
                        end=later.open_time,
                    )
                )
    return tuple(gaps)


def _coverage(
    candles: Sequence[Candle],
    gaps: Sequence[Gap],
    duplicates: dict[tuple[str, str, datetime], int],
    *,
    forming_by_slot: dict[tuple[str, str], int],
) -> tuple[SeriesCoverage, ...]:
    keys = {(candle.broker_symbol, candle.timeframe) for candle in candles}
    keys.update(forming_by_slot)
    reports: list[SeriesCoverage] = []
    for broker, timeframe in sorted(keys):
        series = [
            candle
            for candle in candles
            if candle.broker_symbol == broker and candle.timeframe == timeframe
        ]
        series_gaps = [
            gap
            for gap in gaps
            if gap.broker_symbol == broker and gap.timeframe == timeframe
        ]
        duplicate_count = sum(
            count
            for (slot_broker, slot_tf, _open), count in duplicates.items()
            if slot_broker == broker and slot_tf == timeframe
        )
        reports.append(
            SeriesCoverage(
                broker_symbol=broker,
                analytical_symbol=analytical_symbol(broker),
                timeframe=timeframe,
                closed_count=len(series),
                first_open=series[0].open_time if series else None,
                last_close=series[-1].close_time if series else None,
                gap_count=len(series_gaps),
                identical_duplicate_count=duplicate_count,
                conflict_count=0,
                forming_count=forming_by_slot.get((broker, timeframe), 0),
            )
        )
    return tuple(reports)


def _number(value: object, field: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise BarsError(f"{field} must be a number")
    number = Decimal(str(value))
    if not number.is_finite():
        raise BarsError(f"{field} must be finite")
    return number


def _require_consistent_ohlc(
    open_price: Decimal, high: Decimal, low: Decimal, close: Decimal
) -> None:
    """Require high to span open and close, and to sit at or above low."""
    if high < low or high < open_price or high < close or low > open_price or low > close:
        raise BarsError("OHLC is inconsistent")


def _extra_value(value: object, key: str) -> object:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float, Decimal)):
        number = Decimal(str(value))
        if not number.is_finite():
            raise BarsError(f"{key} must be finite")
        return number
    if isinstance(value, str):
        return value
    if isinstance(value, datetime):
        return parse_utc(value)
    raise BarsError(f"unsupported market field type: {type(value).__name__}")

"""Timezone-aware clocks. Naive stamps are not read as UTC.

A zone offset on the timestamp is not a broker server offset. Callers must
set server_offset_known True only when that offset was established outside
this package. Mixed offsets are refused. This module does not convert them.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from kaito_research.features.types import (
    TIMEFRAME_SECONDS,
    TIMEFRAMES,
    Bar,
    Cutoff,
    EventWindow,
    FeatureRefusal,
    Instrument,
    ReferenceLevel,
)

_UNKNOWN_TOKENS = frozenset({"", "unknown", "not_shown", "not_tested"})


def parse_timestamp(value: object) -> datetime:
    """Parse one aware timestamp and keep its original offset."""
    if not isinstance(value, str):
        raise FeatureRefusal("timestamp_unknown")
    text = value.strip()
    if text in _UNKNOWN_TOKENS:
        raise FeatureRefusal("timestamp_unknown")
    iso = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(iso)
    except ValueError:
        raise FeatureRefusal("timestamp_unknown") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise FeatureRefusal("timezone_naive_timestamp")
    return parsed


def require_offset(flag: object) -> None:
    if flag is not True:
        raise FeatureRefusal("offset_not_established")


def require_text(value: object, reason: str = "provenance_missing") -> str:
    if not isinstance(value, str) or not value.strip():
        raise FeatureRefusal(reason)
    return value.strip()


def finite_number(value: object, reason: str = "invalid_ohlc") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FeatureRefusal(reason)
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise FeatureRefusal(reason)
    return number


def validate_instrument(instrument: Instrument) -> None:
    raw = require_text(instrument.raw_symbol)
    normalized = require_text(instrument.normalized_symbol)
    feed = require_text(instrument.broker_feed)
    if (
        raw != instrument.raw_symbol
        or normalized != instrument.normalized_symbol
        or feed != instrument.broker_feed
    ):
        raise FeatureRefusal("provenance_missing")
    if normalized == "DXY":
        if instrument.role != "context_not_a_traded_symbol":
            raise FeatureRefusal("dxy_role_invalid")
        return
    if normalized not in {"EURUSD", "GBPUSD"}:
        raise FeatureRefusal("unsupported_symbol")
    if instrument.role != "traded":
        raise FeatureRefusal("symbol_role_invalid")


def validate_ohlc(open_: float, high: float, low: float, close: float) -> None:
    if high < low or high < max(open_, close) or low > min(open_, close):
        raise FeatureRefusal("invalid_ohlc")


def validate_bar(bar: Bar) -> None:
    validate_instrument(bar.instrument)
    require_text(bar.bar_id)
    if bar.timeframe not in TIMEFRAMES:
        raise FeatureRefusal("timeframe_unknown")
    require_offset(bar.server_offset_known)
    if bar.raw_open_time.strip() != bar.raw_open_time or not bar.raw_open_time.strip():
        raise FeatureRefusal("provenance_missing")
    if bar.raw_close_time.strip() != bar.raw_close_time or not bar.raw_close_time.strip():
        raise FeatureRefusal("provenance_missing")
    open_time = parse_timestamp(bar.raw_open_time)
    close_time = parse_timestamp(bar.raw_close_time)
    _bind(open_time, bar.open_time)
    _bind(close_time, bar.close_time)
    _same_offset([open_time, close_time])
    if bar.open_time >= bar.close_time:
        raise FeatureRefusal("bar_order_invalid")
    expected = timedelta(seconds=TIMEFRAME_SECONDS[bar.timeframe])
    if bar.close_time - bar.open_time != expected:
        raise FeatureRefusal("timeframe_continuity")
    open_ = finite_number(bar.open)
    high = finite_number(bar.high)
    low = finite_number(bar.low)
    close = finite_number(bar.close)
    if (open_, high, low, close) != (bar.open, bar.high, bar.low, bar.close):
        raise FeatureRefusal("invalid_ohlc")
    validate_ohlc(open_, high, low, close)


def require_same_offset(moments: list[datetime]) -> None:
    """Refuse differing offsets. Do not convert them to UTC."""
    _same_offset(moments)


def _same_offset(moments: list[datetime]) -> None:
    offsets = []
    for moment in moments:
        offset = moment.utcoffset()
        if offset is None:
            raise FeatureRefusal("timezone_naive_timestamp")
        offsets.append(offset)
    if len(set(offsets)) > 1:
        raise FeatureRefusal("mixed_timezones")


def _bind(parsed: datetime, field: datetime) -> None:
    """The stored clock must carry the raw stamp's offset.

    Aware datetimes compare equal across offsets when the instant matches.
    That comparison is not a conversion. A +03:00 stamp stored as a UTC
    field is refused here.
    """
    parsed_offset = parsed.utcoffset()
    field_offset = field.utcoffset()
    if parsed_offset is None or field_offset is None:
        raise FeatureRefusal("timezone_naive_timestamp")
    if parsed_offset != field_offset:
        raise FeatureRefusal("mixed_timezones")
    if parsed != field:
        raise FeatureRefusal("provenance_missing")


def validate_series(
    bars: list[Bar] | tuple[Bar, ...],
    *,
    timeframe: str,
    cutoff: Cutoff | None,
) -> tuple[Bar, ...]:
    """Validate the whole series, then drop bars that close after cutoff.

    A gap anywhere in the supplied series is refused, including after cutoff.
    The returned prefix is the only bars a feature may read.
    """
    if timeframe not in TIMEFRAMES:
        raise FeatureRefusal("timeframe_unknown")
    if not isinstance(bars, (list, tuple)) or isinstance(bars, (str, bytes)):
        raise FeatureRefusal("invalid_caller_argument")
    if not bars:
        raise FeatureRefusal("bars_missing")
    checked = tuple(bars)
    for bar in checked:
        validate_bar(bar)
        if bar.timeframe != timeframe:
            raise FeatureRefusal("timeframe_continuity")
    first = checked[0]
    for bar in checked[1:]:
        if bar.instrument != first.instrument:
            raise FeatureRefusal("provenance_missing")
    _same_offset([moment for bar in checked for moment in (bar.open_time, bar.close_time)])
    for previous, bar in zip(checked, checked[1:]):
        if bar.open_time <= previous.open_time or bar.open_time < previous.close_time:
            raise FeatureRefusal("bar_order_invalid")
        if bar.open_time != previous.close_time:
            raise FeatureRefusal("timeframe_continuity")
        if bar.bar_id == previous.bar_id:
            raise FeatureRefusal("bar_order_invalid")
    ids = [bar.bar_id for bar in checked]
    if len(ids) != len(set(ids)):
        raise FeatureRefusal("bar_order_invalid")
    if cutoff is None:
        return checked
    ensure_cutoff(cutoff, checked[0])
    return tuple(bar for bar in checked if bar.close_time <= cutoff.at)


def ensure_cutoff(cutoff: Cutoff, bar: Bar) -> None:
    require_offset(cutoff.server_offset_known)
    parsed = parse_timestamp(cutoff.raw)
    _bind(parsed, cutoff.at)
    _same_offset([bar.open_time, bar.close_time, cutoff.at])


def validate_reference(level: ReferenceLevel, bar: Bar) -> None:
    validate_instrument(level.instrument)
    require_text(level.reference_id)
    require_offset(level.server_offset_known)
    if level.side not in ("high", "low"):
        raise FeatureRefusal("invalid_caller_argument")
    if level.timeframe != bar.timeframe:
        raise FeatureRefusal("timeframe_continuity")
    if level.instrument != bar.instrument:
        raise FeatureRefusal("symbol_mismatch")
    price = finite_number(level.price)
    if price != level.price:
        raise FeatureRefusal("invalid_ohlc")
    if level.source_bar_id is not None:
        require_text(level.source_bar_id)
    parsed = parse_timestamp(level.raw_known_at)
    _bind(parsed, level.known_at)
    _same_offset([bar.close_time, level.known_at])


def validate_window(window: EventWindow, bar: Bar) -> None:
    require_offset(window.server_offset_known)
    start = parse_timestamp(window.raw_start)
    end = parse_timestamp(window.raw_end)
    _bind(start, window.start)
    _bind(end, window.end)
    if end < start:
        raise FeatureRefusal("invalid_caller_argument")
    _same_offset([bar.open_time, window.start, window.end])
    if window.screenshot_posted_at_raw is not None:
        parse_timestamp(window.screenshot_posted_at_raw)


def windows_overlap(left: EventWindow, right: EventWindow) -> bool:
    """Closed intervals overlap when the intersection is non-empty."""
    require_same_offset([left.start, left.end, right.start, right.end])
    return left.start <= right.end and right.start <= left.end


def known_by(known_at: datetime, cutoff: Cutoff) -> bool:
    require_offset(cutoff.server_offset_known)
    parsed = parse_timestamp(cutoff.raw)
    _bind(parsed, cutoff.at)
    _same_offset([known_at, cutoff.at])
    return known_at <= cutoff.at

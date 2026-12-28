"""Frozen inputs for the causal OHLC feature engine.

Raw symbol text is stored as supplied. This module does not rewrite a
broker symbol into the normalized symbol, and it does not force a suffix.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


class FeatureRefusal(ValueError):
    """Fail closed. The message is the reason code."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


TIMEFRAMES = frozenset({"M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1"})
TIMEFRAME_SECONDS = {
    "M1": 60,
    "M5": 300,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
    "D1": 86400,
    "W1": 604800,
}


@dataclass(frozen=True)
class Instrument:
    raw_symbol: str
    normalized_symbol: str
    broker_feed: str
    role: str


@dataclass(frozen=True)
class Bar:
    bar_id: str
    instrument: Instrument
    timeframe: str
    raw_open_time: str
    raw_close_time: str
    open_time: datetime
    close_time: datetime
    open: float
    high: float
    low: float
    close: float
    server_offset_known: bool


@dataclass(frozen=True)
class ReferenceLevel:
    """Caller-supplied price. The engine does not choose a swing."""

    reference_id: str
    instrument: Instrument
    timeframe: str
    side: str
    price: float
    raw_known_at: str
    known_at: datetime
    source_bar_id: str | None
    server_offset_known: bool


@dataclass(frozen=True)
class EventWindow:
    """Closed interval. Screenshot time is stored by the caller and not read."""

    raw_start: str
    raw_end: str
    start: datetime
    end: datetime
    server_offset_known: bool
    screenshot_posted_at_raw: str | None


@dataclass(frozen=True)
class Cutoff:
    raw: str
    at: datetime
    server_offset_known: bool


@dataclass(frozen=True)
class CallerConfiguration:
    """A threshold the caller typed in. It is not a Kaito rule."""

    metric: str
    threshold: float
    comparison: str
    origin: str


@dataclass(frozen=True)
class FeatureRecord:
    name: str
    value: float | None
    text_value: str | None
    known_at: datetime
    known_at_raw: str
    raw_symbol: str
    normalized_symbol: str
    broker_feed: str
    timeframe: str
    symbol_role: str
    source_bar_ids: tuple[str, ...]
    bar_open_raw: str
    bar_close_raw: str


def feature_record(
    name: str,
    value: float | None,
    text_value: str | None,
    known_at: datetime,
    known_at_raw: str,
    instrument: Instrument,
    timeframe: str,
    source_bar_ids: tuple[str, ...],
    bar_open_raw: str,
    bar_close_raw: str,
) -> FeatureRecord:
    return FeatureRecord(
        name=name,
        value=value,
        text_value=text_value,
        known_at=known_at,
        known_at_raw=known_at_raw,
        raw_symbol=instrument.raw_symbol,
        normalized_symbol=instrument.normalized_symbol,
        broker_feed=instrument.broker_feed,
        timeframe=timeframe,
        symbol_role=instrument.role,
        source_bar_ids=source_bar_ids,
        bar_open_raw=bar_open_raw,
        bar_close_raw=bar_close_raw,
    )

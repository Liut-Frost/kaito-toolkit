"""Synthetic bar builders. No market files and no broker calls."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from kaito_research.features.types import Bar, Cutoff, EventWindow, Instrument, ReferenceLevel

UTC = timezone.utc

EUR = Instrument("EURUSDm", "EURUSD", "Exness", "traded")
GBP = Instrument("GBPUSDm", "GBPUSD", "Exness", "traded")
DXY = Instrument("DXYm", "DXY", "Exness", "context_not_a_traded_symbol")


def h1(instrument, index, open_, high, low, close, *, day=1, hour0=8, prefix="b"):
    open_at = datetime(2025, 4, day, hour0, tzinfo=UTC) + timedelta(hours=index)
    close_at = open_at + timedelta(hours=1)
    return Bar(
        bar_id=f"{prefix}{index}",
        instrument=instrument,
        timeframe="H1",
        raw_open_time=open_at.isoformat(),
        raw_close_time=close_at.isoformat(),
        open_time=open_at,
        close_time=close_at,
        open=float(open_),
        high=float(high),
        low=float(low),
        close=float(close),
        server_offset_known=True,
    )


def cutoff_from(bar):
    return Cutoff(bar.raw_close_time, bar.close_time, True)


def level(instrument, price, side, known_bar, reference_id="level"):
    return ReferenceLevel(
        reference_id=reference_id,
        instrument=instrument,
        timeframe="H1",
        side=side,
        price=float(price),
        raw_known_at=known_bar.raw_close_time,
        known_at=known_bar.close_time,
        source_bar_id=known_bar.bar_id,
        server_offset_known=True,
    )


def event_window(start, end, screenshot=None):
    return EventWindow(
        start.isoformat(),
        end.isoformat(),
        start,
        end,
        True,
        None if screenshot is None else screenshot.isoformat(),
    )

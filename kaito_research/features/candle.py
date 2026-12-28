"""Candle facts known at that bar's close.

Zero range does not divide. A flat bar stays a flat bar.
"""

from __future__ import annotations

from dataclasses import dataclass

from kaito_research.features.clock import ensure_cutoff, validate_bar
from kaito_research.features.types import Bar, Cutoff, FeatureRecord, FeatureRefusal, feature_record


@dataclass(frozen=True)
class CandleFacts:
    bar_id: str
    direction: str
    body: float
    range: float
    upper_wick: float
    lower_wick: float
    close_location: float | None
    body_over_range: float | None
    return_over_open: float | None
    return_over_range: float | None
    zero_range: bool
    known_at_raw: str
    features: tuple[FeatureRecord, ...]


def candle_facts(bar: Bar, *, cutoff: Cutoff | None) -> CandleFacts:
    """Body, range, wicks, close location, and return ratios for one closed bar.

    close_location = (close - low) / (high - low), null when the range is 0.
    body_over_range = abs(close - open) / (high - low), null when the range is 0.
    return_over_open = (close - open) / open, null when open is 0.
    return_over_range = (close - open) / (high - low), null when the range is 0.
    known_at is the bar close. Direction is up, down, or flat.
    """
    validate_bar(bar)
    if cutoff is not None:
        ensure_cutoff(cutoff, bar)
        if bar.close_time > cutoff.at:
            raise FeatureRefusal("bar_after_cutoff")
    body_signed = bar.close - bar.open
    body = abs(body_signed)
    full_range = bar.high - bar.low
    upper = bar.high - max(bar.open, bar.close)
    lower = min(bar.open, bar.close) - bar.low
    if bar.close > bar.open:
        direction = "up"
    elif bar.close < bar.open:
        direction = "down"
    else:
        direction = "flat"
    zero_range = full_range == 0
    close_location = None if zero_range else (bar.close - bar.low) / full_range
    body_over_range = None if zero_range else body / full_range
    return_over_open = None if bar.open == 0 else body_signed / bar.open
    return_over_range = None if zero_range else body_signed / full_range
    pairs = (
        ("candle_body", body, None),
        ("candle_range", full_range, None),
        ("candle_upper_wick", upper, None),
        ("candle_lower_wick", lower, None),
        ("candle_return", body_signed, None),
        ("candle_close_location", close_location, None),
        ("candle_body_over_range", body_over_range, None),
        ("candle_return_over_open", return_over_open, None),
        ("candle_return_over_range", return_over_range, None),
        ("candle_direction", None, direction),
    )
    features = tuple(
        feature_record(
            name,
            value,
            text,
            bar.close_time,
            bar.raw_close_time,
            bar.instrument,
            bar.timeframe,
            (bar.bar_id,),
            bar.raw_open_time,
            bar.raw_close_time,
        )
        for name, value, text in pairs
    )
    return CandleFacts(
        bar_id=bar.bar_id,
        direction=direction,
        body=body,
        range=full_range,
        upper_wick=upper,
        lower_wick=lower,
        close_location=close_location,
        body_over_range=body_over_range,
        return_over_open=return_over_open,
        return_over_range=return_over_range,
        zero_range=zero_range,
        known_at_raw=bar.raw_close_time,
        features=features,
    )

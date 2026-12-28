"""Body-close break versus a caller-supplied structure level.

A wick past the level is a raw fact. It is not a break. BOS and CHoCH are
assigned only when the caller also supplies the prior direction. This is not
inferred from nearby bars.
"""

from __future__ import annotations

from dataclasses import dataclass

from kaito_research.features.clock import ensure_cutoff, validate_bar, validate_reference
from kaito_research.features.types import Bar, Cutoff, FeatureRecord, FeatureRefusal, ReferenceLevel, feature_record


@dataclass(frozen=True)
class StructureBreak:
    reference_id: str
    side: str
    raw_status: str
    body_close_beyond: bool
    wick_only: bool
    classification: str
    known_at_raw: str
    features: tuple[FeatureRecord, ...]


def _raw_status(side: str, high: float, low: float, close: float, price: float) -> str:
    if side == "high":
        if close > price:
            return "body_close_beyond"
        if high > price and close <= price:
            return "wick_only"
        if high == price:
            return "touch"
        return "inside"
    if side == "low":
        if close < price:
            return "body_close_beyond"
        if low < price and close >= price:
            return "wick_only"
        if low == price:
            return "touch"
        return "inside"
    raise FeatureRefusal("invalid_caller_argument")


def _classification(raw_status: str, side: str, prior_direction: str | None) -> str:
    if raw_status != "body_close_beyond" or prior_direction is None:
        return "unclassified"
    if prior_direction == "up" and side == "high":
        return "bos"
    if prior_direction == "down" and side == "low":
        return "bos"
    if prior_direction == "up" and side == "low":
        return "choch"
    if prior_direction == "down" and side == "high":
        return "choch"
    raise FeatureRefusal("invalid_caller_argument")


def structure_bar(
    bar: Bar,
    level: ReferenceLevel,
    prior_direction: str | None,
    *,
    cutoff: Cutoff | None,
) -> StructureBreak | None:
    """Raw break fact and an optional BOS/CHoCH label.

    prior_direction must be passed. None leaves the break unclassified.
    Accepted directions are up and down. Body close must be strictly beyond
    the level. A wick alone stays wick_only and unclassified.
    """
    if prior_direction not in (None, "up", "down"):
        raise FeatureRefusal("invalid_caller_argument")
    validate_bar(bar)
    validate_reference(level, bar)
    if level.known_at > bar.close_time:
        return None
    if cutoff is not None:
        ensure_cutoff(cutoff, bar)
        if bar.close_time > cutoff.at:
            return None
    raw_status = _raw_status(level.side, bar.high, bar.low, bar.close, level.price)
    body_beyond = raw_status == "body_close_beyond"
    wick_only = raw_status == "wick_only"
    classification = _classification(raw_status, level.side, prior_direction)
    source = (bar.bar_id,) if level.source_bar_id is None else (level.source_bar_id, bar.bar_id)
    features = (
        feature_record(
            "structure_body_close_beyond",
            1.0 if body_beyond else 0.0,
            raw_status,
            bar.close_time,
            bar.raw_close_time,
            bar.instrument,
            bar.timeframe,
            source,
            bar.raw_open_time,
            bar.raw_close_time,
        ),
        feature_record(
            "structure_classification",
            None,
            classification,
            bar.close_time,
            bar.raw_close_time,
            bar.instrument,
            bar.timeframe,
            source,
            bar.raw_open_time,
            bar.raw_close_time,
        ),
    )
    return StructureBreak(
        reference_id=level.reference_id,
        side=level.side,
        raw_status=raw_status,
        body_close_beyond=body_beyond,
        wick_only=wick_only,
        classification=classification,
        known_at_raw=bar.raw_close_time,
        features=features,
    )

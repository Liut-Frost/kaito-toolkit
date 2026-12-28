"""Strict wick comparison against one caller-supplied level.

A high is taken only when high > level. A low is taken only when low < level.
Equality is a touch. The engine does not search for a swing.
"""

from __future__ import annotations

from dataclasses import dataclass

from kaito_research.features.clock import ensure_cutoff, validate_bar, validate_reference, validate_series
from kaito_research.features.types import (
    Bar,
    Cutoff,
    FeatureRecord,
    FeatureRefusal,
    ReferenceLevel,
    feature_record,
)


@dataclass(frozen=True)
class SweepObservation:
    reference_id: str
    side: str
    status: str
    taken: bool
    bar_id: str
    known_at_raw: str
    is_entry: bool
    features: tuple[FeatureRecord, ...]

    def __post_init__(self) -> None:
        if self.is_entry is not False:
            raise FeatureRefusal("invalid_caller_argument")
        if self.taken is not (self.status == "taken"):
            raise FeatureRefusal("invalid_caller_argument")


@dataclass(frozen=True)
class SweepScan:
    observations: tuple[SweepObservation, ...]
    first_taken: SweepObservation | None


def extreme_status(side: str, high: float, low: float, price: float) -> str:
    """Wick versus level. Exact equality is a touch."""
    if side == "high":
        if high > price:
            return "taken"
        if high == price:
            return "touch"
        return "inside"
    if side == "low":
        if low < price:
            return "taken"
        if low == price:
            return "touch"
        return "inside"
    raise FeatureRefusal("invalid_caller_argument")


def _observation(bar: Bar, level: ReferenceLevel) -> SweepObservation:
    status = extreme_status(level.side, bar.high, bar.low, level.price)
    source = (bar.bar_id,) if level.source_bar_id is None else (level.source_bar_id, bar.bar_id)
    taken_value = 1.0 if status == "taken" else 0.0
    features = (
        feature_record(
            "sweep_taken",
            taken_value,
            status,
            bar.close_time,
            bar.raw_close_time,
            bar.instrument,
            bar.timeframe,
            source,
            bar.raw_open_time,
            bar.raw_close_time,
        ),
    )
    return SweepObservation(
        reference_id=level.reference_id,
        side=level.side,
        status=status,
        taken=status == "taken",
        bar_id=bar.bar_id,
        known_at_raw=bar.raw_close_time,
        is_entry=False,
        features=features,
    )


def sweep_bar(bar: Bar, level: ReferenceLevel, *, cutoff: Cutoff | None) -> SweepObservation | None:
    """One bar against one level.

    The level must already be known at or before the bar close. A later level
    does not relabel this bar. A bar after cutoff returns None.
    """
    validate_bar(bar)
    validate_reference(level, bar)
    if level.known_at > bar.close_time:
        return None
    if cutoff is not None:
        ensure_cutoff(cutoff, bar)
        if bar.close_time > cutoff.at:
            return None
    return _observation(bar, level)


def scan_sweeps(
    bars: list[Bar] | tuple[Bar, ...],
    level: ReferenceLevel,
    *,
    timeframe: str,
    cutoff: Cutoff | None,
) -> SweepScan:
    visible = validate_series(bars, timeframe=timeframe, cutoff=cutoff)
    if not visible:
        return SweepScan((), None)
    validate_reference(level, visible[0])
    observations = []
    for bar in visible:
        if level.known_at > bar.close_time:
            continue
        observations.append(_observation(bar, level))
    found = tuple(observations)
    first = next((item for item in found if item.taken), None)
    return SweepScan(found, first)

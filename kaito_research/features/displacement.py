"""Descriptive displacement. No body percentage and no ATR multiple.

The prior baseline is the arithmetic mean of full ranges on the N bars
immediately before the event. The event bar and every later bar are excluded.
N is not shrunk to fit a short prefix.
"""

from __future__ import annotations

from dataclasses import dataclass

from kaito_research.features.clock import validate_series
from kaito_research.features.types import (
    Bar,
    CallerConfiguration,
    Cutoff,
    FeatureRecord,
    FeatureRefusal,
    feature_record,
)


@dataclass(frozen=True)
class DisplacementDescriptor:
    bar_id: str
    body_over_range: float | None
    range_over_prior_mean: float | None
    prior_mean_range: float
    directional_close_location: float | None
    prior_bar_ids: tuple[str, ...]
    known_at_raw: str
    baseline_known_at_raw: str
    features: tuple[FeatureRecord, ...]


@dataclass(frozen=True)
class DisplacementClassification:
    met: bool | None
    compared: bool
    caller_configuration: bool
    kaito_policy: bool

    def __post_init__(self) -> None:
        if self.caller_configuration is not True or self.kaito_policy is not False:
            raise FeatureRefusal("invalid_caller_argument")


def make_caller_configuration(
    metric: str,
    threshold: float,
    comparison: str,
    origin: str,
) -> CallerConfiguration:
    """Require every field. There is no default threshold."""
    if origin != "caller_configuration":
        raise FeatureRefusal("invalid_caller_argument")
    if metric not in ("body_over_range", "range_over_prior_mean"):
        raise FeatureRefusal("invalid_caller_argument")
    if comparison not in ("gt", "ge"):
        raise FeatureRefusal("invalid_caller_argument")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
        raise FeatureRefusal("invalid_caller_argument")
    number = float(threshold)
    if number != number or number in (float("inf"), float("-inf")):
        raise FeatureRefusal("invalid_caller_argument")
    return CallerConfiguration(metric, number, comparison, origin)


def displacement_descriptor(
    bars: list[Bar] | tuple[Bar, ...],
    event_bar_id: str,
    baseline_window: int,
    *,
    timeframe: str,
    cutoff: Cutoff | None,
) -> DisplacementDescriptor:
    """Continuous measurements for one event bar.

    directional_close_location = (close - open) / (high - low), null at zero range.
    range_over_prior_mean = event range / mean(prior ranges), null when that mean is 0.
    The prior-mean feature is known at the last prior bar close. The ratio is
    known at the event close.
    """
    if type(baseline_window) is not int or baseline_window < 1:
        raise FeatureRefusal("invalid_caller_argument")
    visible = validate_series(bars, timeframe=timeframe, cutoff=cutoff)
    index = next((i for i, bar in enumerate(visible) if bar.bar_id == event_bar_id), None)
    if index is None:
        present = any(bar.bar_id == event_bar_id for bar in bars)
        if present:
            raise FeatureRefusal("bar_after_cutoff")
        raise FeatureRefusal("bar_not_in_series")
    start = index - baseline_window
    if start < 0:
        raise FeatureRefusal("insufficient_prior_bars")
    prior = visible[start:index]
    event = visible[index]
    ranges = tuple(bar.high - bar.low for bar in prior)
    prior_mean = sum(ranges) / len(ranges)
    full_range = event.high - event.low
    body = abs(event.close - event.open)
    body_over_range = None if full_range == 0 else body / full_range
    signed = None if full_range == 0 else (event.close - event.open) / full_range
    ratio = None if prior_mean == 0 else full_range / prior_mean
    last_prior = prior[-1]
    prior_ids = tuple(bar.bar_id for bar in prior)
    features = (
        feature_record(
            "displacement_prior_mean_range",
            prior_mean,
            None,
            last_prior.close_time,
            last_prior.raw_close_time,
            event.instrument,
            event.timeframe,
            prior_ids,
            prior[0].raw_open_time,
            last_prior.raw_close_time,
        ),
        feature_record(
            "displacement_body_over_range",
            body_over_range,
            None,
            event.close_time,
            event.raw_close_time,
            event.instrument,
            event.timeframe,
            (event.bar_id,),
            event.raw_open_time,
            event.raw_close_time,
        ),
        feature_record(
            "displacement_range_over_prior_mean",
            ratio,
            None,
            event.close_time,
            event.raw_close_time,
            event.instrument,
            event.timeframe,
            prior_ids + (event.bar_id,),
            prior[0].raw_open_time,
            event.raw_close_time,
        ),
        feature_record(
            "displacement_directional_close_location",
            signed,
            None,
            event.close_time,
            event.raw_close_time,
            event.instrument,
            event.timeframe,
            (event.bar_id,),
            event.raw_open_time,
            event.raw_close_time,
        ),
    )
    return DisplacementDescriptor(
        bar_id=event.bar_id,
        body_over_range=body_over_range,
        range_over_prior_mean=ratio,
        prior_mean_range=prior_mean,
        directional_close_location=signed,
        prior_bar_ids=prior_ids,
        known_at_raw=event.raw_close_time,
        baseline_known_at_raw=last_prior.raw_close_time,
        features=features,
    )


def classify_displacement(
    descriptor: DisplacementDescriptor,
    config: CallerConfiguration,
) -> DisplacementClassification:
    """Apply a caller threshold. A null measurement is not a pass."""
    if not isinstance(config, CallerConfiguration) or config.origin != "caller_configuration":
        raise FeatureRefusal("invalid_caller_argument")
    if config.metric == "body_over_range":
        value = descriptor.body_over_range
    elif config.metric == "range_over_prior_mean":
        value = descriptor.range_over_prior_mean
    else:
        raise FeatureRefusal("invalid_caller_argument")
    if value is None:
        return DisplacementClassification(None, False, True, False)
    if config.comparison == "gt":
        met = value > config.threshold
    elif config.comparison == "ge":
        met = value >= config.threshold
    else:
        raise FeatureRefusal("invalid_caller_argument")
    return DisplacementClassification(met, True, True, False)

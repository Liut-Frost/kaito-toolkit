"""Ordered Tier 0 research classification.

The caller names every step. A missing name stays missing. This module does
not search the series for a sweep, a displacement bar, a gap, or a midpoint
touch, and it does not choose a threshold.

Completion means four named events are present, strictly ordered, and
knowable at the cutoff:

1. A liquidity sweep of the caller's level.
2. A later displacement bar, measured with the caller's comparison.
3. A fair value gap whose middle bar is that displacement bar.
4. A later bar whose range contains that gap's midpoint.

tier0_facts().tier0_sequence_completed stays false. A completed verdict
here is not an entry and does not authorize an order. The caller's
comparison is not Kaito policy.
"""

from __future__ import annotations

from dataclasses import dataclass

from kaito_research.features.clock import ensure_cutoff, require_same_offset, validate_series
from kaito_research.features.displacement import classify_displacement, displacement_descriptor
from kaito_research.features.fvg import fvg_at
from kaito_research.features.sweep import sweep_bar
from kaito_research.features.types import (
    Bar,
    CallerConfiguration,
    Cutoff,
    FeatureRecord,
    FeatureRefusal,
    ReferenceLevel,
    feature_record,
)


@dataclass(frozen=True)
class SequenceStep:
    name: str
    status: str
    event_bar_id: str | None
    source_bar_ids: tuple[str, ...]
    event_time_raw: str | None
    known_at_raw: str | None


@dataclass(frozen=True)
class Tier0SequenceVerdict:
    status: str
    research_sequence_completed: bool
    is_entry: bool
    authorizes_order: bool
    kaito_policy: bool
    reason: str
    displacement_threshold_met: bool | None
    displacement_metric: str | None
    displacement_threshold: float | None
    steps: tuple[SequenceStep, ...]
    features: tuple[FeatureRecord, ...]

    def __post_init__(self) -> None:
        if self.is_entry is not False or self.authorizes_order is not False:
            raise FeatureRefusal("invalid_caller_argument")
        if self.kaito_policy is not False:
            raise FeatureRefusal("invalid_caller_argument")
        if self.status == "completed":
            if self.research_sequence_completed is not True:
                raise FeatureRefusal("invalid_caller_argument")
            if self.reason != "ordered_research_sequence":
                raise FeatureRefusal("invalid_caller_argument")
            if self.displacement_threshold_met is not True:
                raise FeatureRefusal("invalid_caller_argument")
            return
        if self.status not in ("incomplete", "rejected"):
            raise FeatureRefusal("invalid_caller_argument")
        if self.research_sequence_completed is not False:
            raise FeatureRefusal("invalid_caller_argument")


def _incomplete(names: tuple[str, ...]) -> Tier0SequenceVerdict:
    steps = tuple(
        SequenceStep(name, "missing", None, (), None, None)
        for name in names
    )
    return Tier0SequenceVerdict(
        status="incomplete",
        research_sequence_completed=False,
        is_entry=False,
        authorizes_order=False,
        kaito_policy=False,
        reason="missing_" + names[0],
        displacement_threshold_met=None,
        displacement_metric=None,
        displacement_threshold=None,
        steps=steps,
        features=(),
    )


def _rejected(
    reason: str,
    steps: tuple[SequenceStep, ...],
    met: bool | None,
    metric: str | None,
    threshold: float | None,
) -> Tier0SequenceVerdict:
    return Tier0SequenceVerdict(
        status="rejected",
        research_sequence_completed=False,
        is_entry=False,
        authorizes_order=False,
        kaito_policy=False,
        reason=reason,
        displacement_threshold_met=met,
        displacement_metric=metric,
        displacement_threshold=threshold,
        steps=steps,
        features=(),
    )


def _named(full: tuple[Bar, ...], bar_id: str) -> Bar:
    if not isinstance(bar_id, str) or not bar_id.strip() or bar_id != bar_id.strip():
        raise FeatureRefusal("provenance_missing")
    found = [bar for bar in full if bar.bar_id == bar_id]
    if len(found) != 1:
        raise FeatureRefusal("provenance_missing")
    return found[0]


def _step(name: str, bar: Bar, source_bar_ids: tuple[str, ...]) -> SequenceStep:
    return SequenceStep(
        name,
        "established",
        bar.bar_id,
        source_bar_ids,
        bar.raw_close_time,
        bar.raw_close_time,
    )


def _relation(earlier: Bar, later: Bar) -> str | None:
    require_same_offset([earlier.close_time, later.close_time])
    if later.close_time == earlier.close_time:
        return "event_order_ambiguous"
    if later.close_time < earlier.close_time:
        return "event_order_contradicts_sequence"
    return None


def validate_tier0_sequence(
    bars: list[Bar] | tuple[Bar, ...],
    *,
    level: ReferenceLevel | None,
    sweep_bar_id: str | None,
    displacement_bar_id: str | None,
    baseline_window: int | None,
    caller_configuration: CallerConfiguration | None,
    gap_bar_ids: tuple[str, str, str] | None,
    touch_bar_id: str | None,
    timeframe: str,
    cutoff: Cutoff,
) -> Tier0SequenceVerdict:
    """Prove or refuse one named sequence. Do not invent a missing step."""
    if not isinstance(cutoff, Cutoff):
        raise FeatureRefusal("invalid_caller_argument")
    full = validate_series(bars, timeframe=timeframe, cutoff=None)
    ensure_cutoff(cutoff, full[0])
    missing = []
    if level is None or sweep_bar_id is None:
        missing.append("liquidity_sweep")
    if (
        displacement_bar_id is None
        or baseline_window is None
        or caller_configuration is None
    ):
        missing.append("displacement")
    if gap_bar_ids is None:
        missing.append("displacement_fvg")
    if touch_bar_id is None:
        missing.append("fvg_50_percent_interaction")
    if missing:
        return _incomplete(tuple(missing))
    if not isinstance(gap_bar_ids, tuple) or len(gap_bar_ids) != 3:
        raise FeatureRefusal("invalid_caller_argument")
    if not isinstance(caller_configuration, CallerConfiguration):
        raise FeatureRefusal("invalid_caller_argument")
    metric = caller_configuration.metric
    threshold = caller_configuration.threshold
    sweep = _named(full, sweep_bar_id)
    displacement = _named(full, displacement_bar_id)
    gap_bars = tuple(_named(full, bar_id) for bar_id in gap_bar_ids)
    touch = _named(full, touch_bar_id)
    involved = (sweep, displacement, *gap_bars, touch)
    if any(bar.close_time > cutoff.at for bar in involved):
        return _rejected("known_after_cutoff", (), None, metric, threshold)
    positions = [full.index(bar) for bar in gap_bars]
    if positions != [positions[0], positions[0] + 1, positions[0] + 2]:
        return _rejected(
            "fvg_bars_not_consecutive",
            (_step("displacement_fvg", gap_bars[2], gap_bar_ids),),
            None,
            metric,
            threshold,
        )
    order_problem = _relation(sweep, displacement)
    if order_problem is not None:
        return _rejected(order_problem, (), None, metric, threshold)
    if gap_bars[1].bar_id != displacement.bar_id:
        return _rejected(
            "fvg_not_linked_to_displacement",
            (
                _step("displacement", displacement, (displacement.bar_id,)),
                _step("displacement_fvg", gap_bars[2], gap_bar_ids),
            ),
            None,
            metric,
            threshold,
        )
    observed = sweep_bar(sweep, level, cutoff=cutoff)
    if observed is None:
        return _rejected("sweep_not_knowable", (), None, metric, threshold)
    if observed.taken is not True:
        return _rejected("sweep_not_taken", (), None, metric, threshold)
    described = displacement_descriptor(
        bars,
        displacement.bar_id,
        baseline_window,
        timeframe=timeframe,
        cutoff=cutoff,
    )
    called = classify_displacement(described, caller_configuration)
    if called.kaito_policy is not False or called.caller_configuration is not True:
        raise FeatureRefusal("invalid_caller_argument")
    if called.met is None:
        return _rejected("displacement_not_measurable", (), None, metric, threshold)
    if called.met is not True:
        return _rejected("displacement_not_established", (), False, metric, threshold)
    formed = fvg_at(gap_bars[0], gap_bars[1], gap_bars[2], cutoff=cutoff)
    if formed is None or formed.direction == "none" or formed.midpoint is None:
        return _rejected("fvg_not_formed", (), True, metric, threshold)
    if formed.middle_bar_id != displacement.bar_id:
        return _rejected("fvg_not_linked_to_displacement", (), True, metric, threshold)
    formation_problem = _relation(displacement, gap_bars[2])
    if formation_problem is not None:
        return _rejected(formation_problem, (), True, metric, threshold)
    if touch.close_time == gap_bars[2].close_time:
        return _rejected("event_order_ambiguous", (), True, metric, threshold)
    if touch.close_time < gap_bars[2].close_time:
        return _rejected("midpoint_before_formation", (), True, metric, threshold)
    if not (touch.low <= formed.midpoint <= touch.high):
        return _rejected("midpoint_not_interacted", (), True, metric, threshold)
    if observed.features[0].known_at != sweep.close_time:
        raise FeatureRefusal("provenance_missing")
    if described.known_at_raw != displacement.raw_close_time:
        raise FeatureRefusal("provenance_missing")
    if formed.known_at_raw != gap_bars[2].raw_close_time:
        raise FeatureRefusal("provenance_missing")
    interaction = feature_record(
        "fvg_midpoint_interaction",
        1.0,
        "touch",
        touch.close_time,
        touch.raw_close_time,
        touch.instrument,
        touch.timeframe,
        formed.bar_ids + (touch.bar_id,),
        gap_bars[0].raw_open_time,
        touch.raw_close_time,
    )
    features = observed.features + described.features + formed.features + (interaction,)
    for record in features:
        if record.known_at > cutoff.at:
            return _rejected("known_after_cutoff", (), True, metric, threshold)
    steps = (
        _step("liquidity_sweep", sweep, observed.features[0].source_bar_ids),
        _step(
            "displacement",
            displacement,
            described.prior_bar_ids + (displacement.bar_id,),
        ),
        _step("displacement_fvg", gap_bars[2], formed.bar_ids),
        _step(
            "fvg_50_percent_interaction",
            touch,
            formed.bar_ids + (touch.bar_id,),
        ),
    )
    times = [sweep.close_time, displacement.close_time, gap_bars[2].close_time, touch.close_time]
    require_same_offset(times)
    if times != sorted(times) or len(set(times)) != len(times):
        return _rejected("event_order_ambiguous", steps, True, metric, threshold)
    return Tier0SequenceVerdict(
        status="completed",
        research_sequence_completed=True,
        is_entry=False,
        authorizes_order=False,
        kaito_policy=False,
        reason="ordered_research_sequence",
        displacement_threshold_met=True,
        displacement_metric=metric,
        displacement_threshold=threshold,
        steps=steps,
        features=features,
    )

"""SMT leg comparison on overlapping event windows.

EURUSD/GBPUSD is positive. EURUSD/DXY and GBPUSD/DXY are inverse.
The caller passes that relationship. A pair or a side orientation outside
this map is refused. Screenshot posting times are validated as timestamps
when present, then ignored.

A leg observation uses that leg's own window. Alignment uses only bars
fully inside the intersection of the two windows. A take outside that
intersection does not align the pair. One shared take and one shared miss
is diverged. Neither shared take is not_aligned. A missing reference, or a
window with no comparable bar, is unknown. Unknown is not stored as false.
Same calendar date is not a window. Disjoint windows do not align, and the
engine does not widen them.
"""

from __future__ import annotations

from dataclasses import dataclass

from kaito_research.features.clock import (
    parse_timestamp,
    require_same_offset,
    validate_instrument,
    validate_reference,
    validate_series,
    validate_window,
    windows_overlap,
)
from kaito_research.features.sweep import extreme_status
from kaito_research.features.types import (
    Bar,
    Cutoff,
    EventWindow,
    FeatureRecord,
    FeatureRefusal,
    Instrument,
    ReferenceLevel,
    feature_record,
)

_POSITIVE = frozenset({frozenset({"EURUSD", "GBPUSD"})})
_INVERSE = frozenset({frozenset({"EURUSD", "DXY"}), frozenset({"GBPUSD", "DXY"})})


def expected_relationship(left: str, right: str) -> str:
    pair = frozenset({left, right})
    if pair in _POSITIVE:
        return "positive"
    if pair in _INVERSE:
        return "inverse"
    raise FeatureRefusal("unsupported_relationship")


@dataclass(frozen=True)
class SmtLeg:
    instrument: Instrument
    bars: tuple[Bar, ...]
    reference: ReferenceLevel | None
    window: EventWindow
    timeframe: str


@dataclass(frozen=True)
class LegObservation:
    raw_symbol: str
    normalized_symbol: str
    symbol_role: str
    side: str | None
    taken: bool | None
    status: str
    bar_id: str | None
    known_at_raw: str | None
    window_start_raw: str
    window_end_raw: str
    source_bar_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class SmtAlignment:
    relationship: str
    status: str
    reason: str
    aligned: bool | None
    windows_overlap: bool
    screenshot_times_used: bool
    legs: tuple[LegObservation, LegObservation]
    known_at_raw: str | None
    features: tuple[FeatureRecord, ...]

    def __post_init__(self) -> None:
        if self.screenshot_times_used is not False:
            raise FeatureRefusal("invalid_caller_argument")
        if self.status == "unknown" and self.aligned is not None:
            raise FeatureRefusal("invalid_caller_argument")
        if self.status == "aligned" and self.aligned is not True:
            raise FeatureRefusal("invalid_caller_argument")
        if self.status in ("diverged", "not_aligned", "event_windows_do_not_overlap") and self.aligned is not False:
            raise FeatureRefusal("invalid_caller_argument")


def _leg_scan(
    leg: SmtLeg,
    cutoff: Cutoff | None,
) -> LegObservation:
    visible = validate_series(leg.bars, timeframe=leg.timeframe, cutoff=cutoff)
    if not visible:
        raise FeatureRefusal("bar_after_cutoff")
    if visible[0].instrument != leg.instrument:
        raise FeatureRefusal("symbol_mismatch")
    validate_window(leg.window, visible[0])
    if leg.reference is None:
        return LegObservation(
            leg.instrument.raw_symbol,
            leg.instrument.normalized_symbol,
            leg.instrument.role,
            None,
            None,
            "missing_reference",
            None,
            None,
            leg.window.raw_start,
            leg.window.raw_end,
        )
    validate_reference(leg.reference, visible[0])
    comparable = []
    for bar in visible:
        if bar.close_time < leg.reference.known_at:
            continue
        if bar.open_time >= leg.window.start and bar.close_time <= leg.window.end:
            comparable.append(bar)
    if not comparable:
        return LegObservation(
            leg.instrument.raw_symbol,
            leg.instrument.normalized_symbol,
            leg.instrument.role,
            leg.reference.side,
            None,
            "no_bars",
            None,
            None,
            leg.window.raw_start,
            leg.window.raw_end,
        )
    first_take = None
    touch_bar = None
    for bar in comparable:
        status = extreme_status(leg.reference.side, bar.high, bar.low, leg.reference.price)
        if status == "taken" and first_take is None:
            first_take = bar
        elif status == "touch" and touch_bar is None:
            touch_bar = bar
    if first_take is not None:
        return LegObservation(
            leg.instrument.raw_symbol,
            leg.instrument.normalized_symbol,
            leg.instrument.role,
            leg.reference.side,
            True,
            "taken",
            first_take.bar_id,
            first_take.raw_close_time,
            leg.window.raw_start,
            leg.window.raw_end,
            (first_take.bar_id,),
        )
    last = comparable[-1]
    cited = [bar.bar_id for bar in comparable]
    if touch_bar is not None and touch_bar.bar_id not in cited:
        cited.append(touch_bar.bar_id)
    return LegObservation(
        leg.instrument.raw_symbol,
        leg.instrument.normalized_symbol,
        leg.instrument.role,
        leg.reference.side,
        False,
        "touch" if touch_bar is not None else "inside",
        last.bar_id,
        last.raw_close_time,
        leg.window.raw_start,
        leg.window.raw_end,
        tuple(cited),
    )


def _echo_screenshot(window: EventWindow) -> str | None:
    if window.screenshot_posted_at_raw is None:
        return None
    parse_timestamp(window.screenshot_posted_at_raw)
    return window.screenshot_posted_at_raw


def evaluate_smt(left: SmtLeg, right: SmtLeg, relationship: str, *, cutoff: Cutoff | None) -> SmtAlignment:
    """Compare two legs. Screenshot strings are echoed and not compared."""
    validate_instrument(left.instrument)
    validate_instrument(right.instrument)
    if relationship not in ("positive", "inverse"):
        raise FeatureRefusal("unsupported_relationship")
    expected = expected_relationship(left.instrument.normalized_symbol, right.instrument.normalized_symbol)
    if relationship != expected:
        raise FeatureRefusal("unsupported_relationship")
    _echo_screenshot(left.window)
    _echo_screenshot(right.window)
    overlap = windows_overlap(left.window, right.window)
    legs = (_leg_scan(left, cutoff), _leg_scan(right, cutoff))
    features = _leg_features(left, legs[0]) + _leg_features(right, legs[1])
    if left.reference is None or right.reference is None:
        return _result(relationship, "unknown", "missing_paired_swing", None, overlap, legs, None, features)
    if left.reference.side == right.reference.side and relationship == "inverse":
        raise FeatureRefusal("unsupported_relationship")
    if left.reference.side != right.reference.side and relationship == "positive":
        raise FeatureRefusal("unsupported_relationship")
    if not overlap:
        return _result(
            relationship,
            "event_windows_do_not_overlap",
            "event_windows_do_not_overlap",
            False,
            False,
            legs,
            None,
            features,
        )
    if legs[0].taken is None or legs[1].taken is None:
        return _result(relationship, "unknown", "no_bars_in_window", None, overlap, legs, None, features)
    shared_start = max(left.window.start, right.window.start)
    shared_end = min(left.window.end, right.window.end)
    shared = (
        _shared_decision(left, shared_start, shared_end, cutoff),
        _shared_decision(right, shared_start, shared_end, cutoff),
    )
    if shared[0][0] is None or shared[1][0] is None:
        return _result(relationship, "unknown", "no_bars_in_intersection", None, True, legs, None, features)
    known = _later_bar_raw(shared[0][1], shared[1][1])
    if shared[0][0] is True and shared[1][0] is True:
        return _result(relationship, "aligned", "both_legs_taken", True, True, legs, known, features)
    if shared[0][0] is not shared[1][0]:
        return _result(relationship, "diverged", "strict_takes_differ", False, True, legs, known, features)
    outside = legs[0].taken is True or legs[1].taken is True
    if outside:
        reason = "takes_outside_intersection"
        known = _latest_raw(
            known,
            *(obs.known_at_raw for obs in legs if obs.taken is True),
        )
    else:
        reason = "neither_leg_taken"
        known = _latest_raw(known, legs[0].known_at_raw, legs[1].known_at_raw)
    return _result(relationship, "not_aligned", reason, False, True, legs, known, features)


def _shared_decision(leg: SmtLeg, start, end, cutoff: Cutoff | None):
    """Return (taken, decision bar) for bars fully inside the shared interval.

    A take is known at the first strict sweep. A miss is known at the last
    comparable bar in the interval. None means the interval holds no bar.
    """
    visible = validate_series(leg.bars, timeframe=leg.timeframe, cutoff=cutoff)
    if leg.reference is None or not visible:
        return None, None
    comparable = [
        bar
        for bar in visible
        if bar.close_time >= leg.reference.known_at
        and bar.open_time >= start
        and bar.close_time <= end
    ]
    if not comparable:
        return None, None
    for bar in comparable:
        if extreme_status(leg.reference.side, bar.high, bar.low, leg.reference.price) == "taken":
            return True, bar
    return False, comparable[-1]


def _later_bar_raw(left: Bar | None, right: Bar | None) -> str | None:
    if left is None:
        return None if right is None else right.raw_close_time
    if right is None:
        return left.raw_close_time
    require_same_offset([left.close_time, right.close_time])
    if right.close_time > left.close_time:
        return right.raw_close_time
    return left.raw_close_time


def _latest_raw(*raws: str | None) -> str | None:
    parsed = [(parse_timestamp(raw), raw) for raw in raws if raw is not None]
    if not parsed:
        return None
    require_same_offset([moment for moment, _raw in parsed])
    _moment, raw = max(parsed, key=lambda item: item[0])
    return raw


def _leg_features(leg: SmtLeg, observation: LegObservation) -> tuple[FeatureRecord, ...]:
    if observation.known_at_raw is None or observation.bar_id is None:
        return ()
    known_at = parse_timestamp(observation.known_at_raw)
    by_id = {bar.bar_id: bar for bar in leg.bars}
    source_ids = observation.source_bar_ids or (observation.bar_id,)
    ordered = [by_id[bar_id] for bar_id in source_ids]
    value = None if observation.taken is None else (1.0 if observation.taken else 0.0)
    return (
        feature_record(
            "smt_leg_taken",
            value,
            observation.status,
            known_at,
            observation.known_at_raw,
            leg.instrument,
            leg.timeframe,
            tuple(source_ids),
            ordered[0].raw_open_time,
            ordered[-1].raw_close_time,
        ),
    )


def _result(
    relationship: str,
    status: str,
    reason: str,
    aligned: bool | None,
    overlap: bool,
    legs: tuple[LegObservation, LegObservation],
    known_at_raw: str | None,
    features: tuple[FeatureRecord, ...],
) -> SmtAlignment:
    return SmtAlignment(
        relationship=relationship,
        status=status,
        reason=reason,
        aligned=aligned,
        windows_overlap=overlap,
        screenshot_times_used=False,
        legs=legs,
        known_at_raw=known_at_raw,
        features=features,
    )

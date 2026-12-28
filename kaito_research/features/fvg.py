"""Three-candle fair value gap and a later midpoint touch.

Bullish if and only if bar3.low > bar1.high.
Then lower = bar1.high and upper = bar3.low.
Bearish if and only if bar3.high < bar1.low.
Then lower = bar3.high and upper = bar1.low.
Any other geometry, including equality, is no gap.
size = upper - lower. midpoint = (upper + lower) / 2.
Bar2 is only the consecutive middle bar. It is not in the inequality.
known_at is bar3's close. A printed FVG label is not an input.

A midpoint touch is a later bar whose range contains that midpoint:
low <= midpoint <= high. The touch is known at that later close.
A touch is not an entry.
"""

from __future__ import annotations

from dataclasses import dataclass

from kaito_research.features.clock import ensure_cutoff, require_same_offset, validate_bar, validate_series
from kaito_research.features.types import Bar, Cutoff, FeatureRecord, FeatureRefusal, feature_record

BULLISH_RULE = "bar3.low > bar1.high"
BEARISH_RULE = "bar3.high < bar1.low"


@dataclass(frozen=True)
class FairValueGap:
    direction: str
    lower: float | None
    upper: float | None
    size: float | None
    midpoint: float | None
    bar_ids: tuple[str, str, str]
    middle_bar_id: str
    known_at_raw: str | None
    annotation_used: bool
    features: tuple[FeatureRecord, ...]

    def __post_init__(self) -> None:
        if self.annotation_used is not False:
            raise FeatureRefusal("invalid_caller_argument")


@dataclass(frozen=True)
class MidpointTouch:
    bar_id: str
    known_at_raw: str
    is_entry: bool
    features: tuple[FeatureRecord, ...]

    def __post_init__(self) -> None:
        if self.is_entry is not False:
            raise FeatureRefusal("invalid_caller_argument")


def _confirm_gap(gap: FairValueGap, full: tuple[Bar, ...]) -> Bar:
    """Bind the gap to three consecutive bars of the same instrument.

    A matching close timestamp on another feed is not the formation bar.
    """
    if len(gap.bar_ids) != 3 or not gap.middle_bar_id:
        raise FeatureRefusal("provenance_missing")
    index = {bar.bar_id: position for position, bar in enumerate(full)}
    try:
        positions = [index[bar_id] for bar_id in gap.bar_ids]
    except KeyError:
        raise FeatureRefusal("provenance_missing") from None
    if positions != [positions[0], positions[0] + 1, positions[0] + 2]:
        raise FeatureRefusal("provenance_missing")
    bar1 = full[positions[0]]
    bar2 = full[positions[1]]
    bar3 = full[positions[2]]
    if bar2.bar_id != gap.middle_bar_id or bar3.raw_close_time != gap.known_at_raw:
        raise FeatureRefusal("provenance_missing")
    if gap.features:
        record = gap.features[0]
        same_feed = (
            record.raw_symbol == bar3.instrument.raw_symbol
            and record.normalized_symbol == bar3.instrument.normalized_symbol
            and record.broker_feed == bar3.instrument.broker_feed
            and record.timeframe == bar3.timeframe
        )
        if not same_feed:
            raise FeatureRefusal("symbol_mismatch")
    if gap.direction == "bullish":
        matches = bar3.low > bar1.high and gap.lower == bar1.high and gap.upper == bar3.low
    elif gap.direction == "bearish":
        matches = bar3.high < bar1.low and gap.lower == bar3.high and gap.upper == bar1.low
    else:
        matches = False
    if gap.lower is None or gap.upper is None or not matches:
        raise FeatureRefusal("provenance_missing")
    if gap.midpoint != (gap.lower + gap.upper) / 2.0:
        raise FeatureRefusal("provenance_missing")
    return bar3


def _adjacent(left: Bar, right: Bar) -> None:
    if left.instrument != right.instrument or left.timeframe != right.timeframe:
        raise FeatureRefusal("provenance_missing")
    if right.open_time != left.close_time:
        raise FeatureRefusal("timeframe_continuity")


def fvg_at(bar1: Bar, bar2: Bar, bar3: Bar, *, cutoff: Cutoff | None) -> FairValueGap | None:
    """Geometry of three consecutive bars. Returns None when bar3 is past cutoff."""
    validate_bar(bar1)
    validate_bar(bar2)
    validate_bar(bar3)
    moments = [
        bar1.open_time,
        bar1.close_time,
        bar2.open_time,
        bar2.close_time,
        bar3.open_time,
        bar3.close_time,
    ]
    if cutoff is not None:
        moments.append(cutoff.at)
    require_same_offset(moments)
    _adjacent(bar1, bar2)
    _adjacent(bar2, bar3)
    if cutoff is not None:
        ensure_cutoff(cutoff, bar3)
        if bar3.close_time > cutoff.at:
            return None
    bullish = bar3.low > bar1.high
    bearish = bar3.high < bar1.low
    ids = (bar1.bar_id, bar2.bar_id, bar3.bar_id)
    if bullish:
        lower = bar1.high
        upper = bar3.low
        direction = "bullish"
    elif bearish:
        lower = bar3.high
        upper = bar1.low
        direction = "bearish"
    else:
        direction = "none"
        lower = None
        upper = None
    size = None if lower is None or upper is None else upper - lower
    midpoint = None if lower is None or upper is None else (upper + lower) / 2.0
    numeric = ()
    if size is not None and midpoint is not None:
        numeric = (
            feature_record(
                "fvg_size",
                size,
                direction,
                bar3.close_time,
                bar3.raw_close_time,
                bar3.instrument,
                bar3.timeframe,
                ids,
                bar1.raw_open_time,
                bar3.raw_close_time,
            ),
            feature_record(
                "fvg_midpoint",
                midpoint,
                direction,
                bar3.close_time,
                bar3.raw_close_time,
                bar3.instrument,
                bar3.timeframe,
                ids,
                bar1.raw_open_time,
                bar3.raw_close_time,
            ),
        )
    features = numeric + (
        feature_record(
            "fvg_direction",
            None,
            direction,
            bar3.close_time,
            bar3.raw_close_time,
            bar3.instrument,
            bar3.timeframe,
            ids,
            bar1.raw_open_time,
            bar3.raw_close_time,
        ),
    )
    return FairValueGap(
        direction=direction,
        lower=lower,
        upper=upper,
        size=size,
        midpoint=midpoint,
        bar_ids=ids,
        middle_bar_id=bar2.bar_id,
        known_at_raw=bar3.raw_close_time,
        annotation_used=False,
        features=features,
    )


def midpoint_interactions(
    gap: FairValueGap | None,
    bars: list[Bar] | tuple[Bar, ...],
    *,
    timeframe: str,
    cutoff: Cutoff | None,
) -> tuple[MidpointTouch, ...]:
    """Touches strictly after the gap is known. Formation bars are not touches."""
    if gap is None or gap.direction == "none" or gap.midpoint is None or gap.known_at_raw is None:
        return ()
    full = validate_series(bars, timeframe=timeframe, cutoff=None)
    formed = _confirm_gap(gap, full)
    if cutoff is not None:
        ensure_cutoff(cutoff, formed)
        if formed.close_time > cutoff.at:
            return ()
    visible = full if cutoff is None else validate_series(bars, timeframe=timeframe, cutoff=cutoff)
    touches = []
    for bar in visible:
        if bar.close_time <= formed.close_time:
            continue
        if bar.low <= gap.midpoint <= bar.high:
            touches.append(
                MidpointTouch(
                    bar_id=bar.bar_id,
                    known_at_raw=bar.raw_close_time,
                    is_entry=False,
                    features=(
                        feature_record(
                            "fvg_midpoint_touch",
                            1.0,
                            "touch",
                            bar.close_time,
                            bar.raw_close_time,
                            bar.instrument,
                            bar.timeframe,
                            gap.bar_ids + (bar.bar_id,),
                            bar.raw_open_time,
                            bar.raw_close_time,
                        ),
                    ),
                )
            )
    return tuple(touches)

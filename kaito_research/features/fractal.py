"""Caller-supplied swings, plus an optional fractal that waits for confirmation.

A fractal high at index i requires every other high in [i-left, i+right]
to be strictly lower. A fractal low requires every other low in that span
to be strictly higher. Equality does not confirm a pivot. known_at is the
close of bar i+right. The pivot is not emitted at its own close.
"""

from __future__ import annotations

from dataclasses import dataclass

from kaito_research.features.clock import finite_number, parse_timestamp, require_offset, require_text, validate_series
from kaito_research.features.types import Bar, Cutoff, FeatureRecord, FeatureRefusal, feature_record


@dataclass(frozen=True)
class SwingReference:
    swing_id: str
    side: str
    price: float
    source_bar_id: str
    known_at_raw: str
    provenance: str
    features: tuple[FeatureRecord, ...]


def make_swing_reference(
    bars: list[Bar] | tuple[Bar, ...],
    swing_id: str,
    side: str,
    price: float,
    source_bar_id: str,
    known_at_raw: str,
    provenance: str,
    *,
    timeframe: str,
    server_offset_known: bool,
) -> SwingReference:
    """Record a swing the caller already identified.

    The price must be that source bar's high or low. The engine does not
    replace it with another bar's extreme. known_at must be at or after the
    source bar close.
    """
    require_text(swing_id)
    require_text(provenance)
    require_text(source_bar_id)
    require_offset(server_offset_known)
    if side not in ("high", "low"):
        raise FeatureRefusal("invalid_caller_argument")
    number = finite_number(price)
    visible = validate_series(bars, timeframe=timeframe, cutoff=None)
    source = next((bar for bar in visible if bar.bar_id == source_bar_id), None)
    if source is None:
        raise FeatureRefusal("provenance_missing")
    extreme = source.high if side == "high" else source.low
    if number != extreme:
        raise FeatureRefusal("swing_price_not_on_bar")
    known_at = parse_timestamp(known_at_raw)
    if known_at.utcoffset() != source.close_time.utcoffset():
        raise FeatureRefusal("mixed_timezones")
    if known_at < source.close_time:
        raise FeatureRefusal("known_at_before_source_close")
    return SwingReference(
        swing_id=swing_id,
        side=side,
        price=number,
        source_bar_id=source.bar_id,
        known_at_raw=known_at_raw,
        provenance=provenance,
        features=(
            feature_record(
                "swing_reference_price",
                number,
                side,
                known_at,
                known_at_raw,
                source.instrument,
                source.timeframe,
                (source.bar_id,),
                source.raw_open_time,
                source.raw_close_time,
            ),
        ),
    )


def fractal_pivots(
    bars: list[Bar] | tuple[Bar, ...],
    *,
    left: int,
    right: int,
    kind: str,
    timeframe: str,
    cutoff: Cutoff | None,
) -> tuple[SwingReference, ...]:
    """Confirmed fractals inside the cutoff prefix. left and right are required."""
    if type(left) is not int or type(right) is not int or left < 1 or right < 1:
        raise FeatureRefusal("invalid_caller_argument")
    if kind not in ("high", "low"):
        raise FeatureRefusal("invalid_caller_argument")
    visible = validate_series(bars, timeframe=timeframe, cutoff=cutoff)
    found = []
    span = left + right
    for index in range(left, len(visible) - right):
        pivot = visible[index]
        neighbors = visible[index - left : index] + visible[index + 1 : index + right + 1]
        if len(neighbors) != span:
            continue
        if kind == "high":
            confirmed = all(pivot.high > neighbor.high for neighbor in neighbors)
            price = pivot.high
        else:
            confirmed = all(pivot.low < neighbor.low for neighbor in neighbors)
            price = pivot.low
        if not confirmed:
            continue
        confirmation = visible[index + right]
        span_bars = visible[index - left : index + right + 1]
        found.append(
            SwingReference(
                swing_id=f"fractal-{kind}-{pivot.bar_id}",
                side=kind,
                price=price,
                source_bar_id=pivot.bar_id,
                known_at_raw=confirmation.raw_close_time,
                provenance=f"fractal_left_{left}_right_{right}",
                features=(
                    feature_record(
                        "fractal_pivot_price",
                        price,
                        kind,
                        confirmation.close_time,
                        confirmation.raw_close_time,
                        pivot.instrument,
                        pivot.timeframe,
                        tuple(bar.bar_id for bar in span_bars),
                        span_bars[0].raw_open_time,
                        confirmation.raw_close_time,
                    ),
                ),
            )
        )
    return tuple(found)

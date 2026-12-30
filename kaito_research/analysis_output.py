"""Serializable analysis-output records for FVGs and their midpoint touches.

Call this at the boundary where detected FVGs are added to an analysis result
or persisted. The feature primitives remain unchanged; every touch row carries
the exact parent FVG foreign key.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from kaito_research.fvg_lineage import FVGLinkage, build_fvg_linkage
from kaito_research.features.fvg import FairValueGap
from kaito_research.features.types import Bar, Cutoff, feature_record
from kaito_research.features.fvg import MidpointTouch


def build_fvg_analysis_records(
    gap: FairValueGap | None,
    bars: list[Bar] | tuple[Bar, ...],
    *,
    timeframe: str,
    cutoff: Cutoff | None,
    price_semantics: str | None = None,
) -> dict[str, Any]:
    """Build JSON-ready parent/child records for one FVG and all later touches.

    A missing/invalid gap or invalid lineage fails closed through the existing
    feature adapter. Touches are observations, never order fills.
    """
    linkage: FVGLinkage = build_fvg_linkage(
        gap,
        bars,
        timeframe=timeframe,
        cutoff=cutoff,
        price_semantics=price_semantics,
    )
    parent = asdict(linkage.fvg)
    parent["formation_bar_ids"] = list(linkage.fvg.formation_bar_ids)
    children = []
    for touch in linkage.touches:
        row = asdict(touch)
        row["source_bar_ids"] = list(touch.source_bar_ids)
        children.append(row)
    return {
        "schema": "kaito.fvg_analysis_output.v1",
        "fvg": parent,
        "midpoint_touches": children,
    }


def build_fvg_series_analysis_records(
    bars: list[Bar] | tuple[Bar, ...],
    *,
    timeframe: str,
    cutoff: Cutoff | None,
    price_semantics: str | None = None,
) -> dict[str, Any]:
    """Build FVG lineage in one validated pass with range-reported touches.

    A segment tree indexes active FVG midpoints. Each later candle queries only
    midpoint levels inside its low/high range, making the scan proportional to
    candles, index operations, and actual touch records?not every FVG/bar pair.
    """
    from bisect import bisect_left, bisect_right
    from kaito_research.features.clock import validate_series
    from kaito_research.features.fvg import fvg_at
    from kaito_research.fvg_lineage import build_fvg_linkage

    full = validate_series(bars, timeframe=timeframe, cutoff=None)
    visible = validate_series(full, timeframe=timeframe, cutoff=cutoff)
    bars_by_id = {bar.bar_id: bar for bar in full}

    gaps = []
    for index in range(2, len(visible)):
        gap = fvg_at(visible[index - 2], visible[index - 1], visible[index], cutoff=cutoff)
        if gap is not None and gap.direction != "none":
            gaps.append((index, gap))
    if not gaps:
        return {"schema": "kaito.fvg_series_analysis_output.v1", "timeframe": timeframe,
                "cutoff_raw": None if cutoff is None else cutoff.raw,
                "bars_considered": len(visible), "fvg_count": 0, "observations": []}

    levels = sorted({gap.midpoint for _, gap in gaps})
    level_index = {level: i for i, level in enumerate(levels)}
    size = 1
    while size < len(levels):
        size <<= 1
    tree = [[] for _ in range(size * 2)]

    def activate(gap_index: int, midpoint: float) -> None:
        node = level_index[midpoint] + size
        while node:
            tree[node].append(gap_index)
            node >>= 1

    def query(low: float, high: float) -> list[int]:
        left = bisect_left(levels, low) + size
        right = bisect_right(levels, high) + size
        found = []
        while left < right:
            if left & 1:
                found.extend(tree[left]); left += 1
            if right & 1:
                right -= 1; found.extend(tree[right])
            left >>= 1; right >>= 1
        return found

    formed_at = {}
    for gap_index, (formation_index, _) in enumerate(gaps):
        formed_at.setdefault(formation_index, []).append(gap_index)
    touch_rows = [[] for _ in gaps]
    for bar_index, bar in enumerate(visible):
        # Query first: a gap cannot be touched by its own formation candle.
        if bar_index >= 3:
            for gap_index in query(bar.low, bar.high):
                gap = gaps[gap_index][1]
                source_ids = gap.bar_ids + (bar.bar_id,)
                touch_rows[gap_index].append(MidpointTouch(
                    bar_id=bar.bar_id, known_at_raw=bar.raw_close_time, is_entry=False,
                    features=(feature_record(
                        "fvg_midpoint_touch", 1.0, "touch", bar.close_time,
                        bar.raw_close_time, bar.instrument, bar.timeframe,
                        source_ids, bar.raw_open_time, bar.raw_close_time,
                    ),),
                ))
        for gap_index in formed_at.get(bar_index, ()):
            activate(gap_index, gaps[gap_index][1].midpoint)

    observations = []
    for gap_index, (_, gap) in enumerate(gaps):
        linkage = build_fvg_linkage(
            gap, full, timeframe=timeframe, cutoff=cutoff,
            price_semantics=price_semantics,
            _validated_bars_by_id=bars_by_id,
            _precomputed_touches=tuple(touch_rows[gap_index]),
        )
        parent = asdict(linkage.fvg)
        parent["formation_bar_ids"] = list(linkage.fvg.formation_bar_ids)
        children = []
        for touch in linkage.touches:
            row = asdict(touch)
            row["source_bar_ids"] = list(touch.source_bar_ids)
            children.append(row)
        observations.append({"schema": "kaito.fvg_analysis_output.v1", "fvg": parent,
                             "midpoint_touches": children})

    return {"schema": "kaito.fvg_series_analysis_output.v1", "timeframe": timeframe,
            "cutoff_raw": None if cutoff is None else cutoff.raw,
            "bars_considered": len(visible), "fvg_count": len(observations),
            "observations": observations}

"""Stable FVG identity and explicit midpoint-touch lineage.

This adapter sits beside the frozen causal feature primitives. It does not
change FVG geometry or touch semantics; it binds their validated outputs to
stable, feed-specific IDs for downstream Kaito records.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json

from kaito_research.features.fvg import FairValueGap, MidpointTouch, midpoint_interactions
from kaito_research.features.types import Bar, Cutoff, FeatureRefusal


@dataclass(frozen=True)
class FVGIdentity:
    fvg_id: str
    direction: str
    lower: float
    upper: float
    midpoint: float
    raw_symbol: str
    normalized_symbol: str
    broker_feed: str
    symbol_role: str
    timeframe: str
    formation_bar_ids: tuple[str, str, str]
    formation_open_raw: str
    known_at_raw: str
    price_semantics: str | None


@dataclass(frozen=True)
class MidpointTouchLink:
    touch_id: str
    fvg_id: str
    bar_id: str
    touch_bar_open_raw: str
    touch_known_at_raw: str
    source_bar_ids: tuple[str, str, str, str]
    is_entry: bool = False

    def __post_init__(self) -> None:
        if self.is_entry is not False:
            raise FeatureRefusal("invalid_caller_argument")


@dataclass(frozen=True)
class FVGLinkage:
    fvg: FVGIdentity
    touches: tuple[MidpointTouchLink, ...]


def _stable_id(prefix: str, payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return f"{prefix}_{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:24]}"


def _hex(value: float) -> str:
    return float(value).hex()


def _fvg_payload(gap: FairValueGap, record, price_semantics: str | None) -> dict:
    return {
        "schema": "kaito.fvg.lineage.v1",
        "raw_symbol": record.raw_symbol,
        "normalized_symbol": record.normalized_symbol,
        "broker_feed": record.broker_feed,
        "symbol_role": record.symbol_role,
        "timeframe": record.timeframe,
        "direction": gap.direction,
        "lower_hex": _hex(gap.lower),
        "upper_hex": _hex(gap.upper),
        "midpoint_hex": _hex(gap.midpoint),
        "formation_bar_ids": list(gap.bar_ids),
        "formation_open_raw": record.bar_open_raw,
        "known_at_raw": gap.known_at_raw,
        "price_semantics": price_semantics,
    }


def _touch_payload(fvg_id: str, touch: MidpointTouch, record) -> dict:
    return {
        "schema": "kaito.fvg_touch.lineage.v1",
        "fvg_id": fvg_id,
        "raw_symbol": record.raw_symbol,
        "normalized_symbol": record.normalized_symbol,
        "broker_feed": record.broker_feed,
        "symbol_role": record.symbol_role,
        "timeframe": record.timeframe,
        "touch_bar_id": touch.bar_id,
        "touch_bar_open_raw": record.bar_open_raw,
        "touch_known_at_raw": touch.known_at_raw,
    }


def build_fvg_linkage(
    gap: FairValueGap | None,
    bars: list[Bar] | tuple[Bar, ...],
    *,
    timeframe: str,
    cutoff: Cutoff | None,
    price_semantics: str | None = None,
    _validated_bars_by_id: dict[str, Bar] | None = None,
    _precomputed_touches: tuple[MidpointTouch, ...] | None = None,
) -> FVGLinkage:
    """Return one stable FVG identity and explicit IDs for every later CE touch.

    The underlying midpoint_interactions() function remains authoritative for
    source-bar, feed, timeframe, and cutoff validation. This adapter only adds
    stable lineage identifiers to those already-validated results.
    """
    if (
        gap is None or gap.direction == "none" or gap.lower is None
        or gap.upper is None or gap.midpoint is None or gap.known_at_raw is None
    ):
        raise FeatureRefusal("provenance_missing")
    if price_semantics is not None and not price_semantics.strip():
        raise FeatureRefusal("invalid_caller_argument")
    if not gap.features:
        raise FeatureRefusal("provenance_missing")
    source = gap.features[0]
    bars_by_id = _validated_bars_by_id if _validated_bars_by_id is not None else {bar.bar_id: bar for bar in bars}
    try:
        first_bar, middle_bar, formed_bar = (bars_by_id[item] for item in gap.bar_ids)
    except KeyError:
        raise FeatureRefusal("provenance_missing") from None
    instrument = formed_bar.instrument
    if (
        source.source_bar_ids != gap.bar_ids
        or source.known_at_raw != gap.known_at_raw
        or source.timeframe != timeframe
        or source.raw_symbol != instrument.raw_symbol
        or source.normalized_symbol != instrument.normalized_symbol
        or source.broker_feed != instrument.broker_feed
        or source.symbol_role != instrument.role
        or source.bar_open_raw != first_bar.raw_open_time
        or source.bar_close_raw != formed_bar.raw_close_time
        or source.known_at != formed_bar.close_time
        or first_bar.instrument != instrument
        or middle_bar.instrument != instrument
        or first_bar.timeframe != timeframe
        or middle_bar.timeframe != timeframe
        or formed_bar.timeframe != timeframe
    ):
        raise FeatureRefusal("provenance_missing")

    # This validates the FVG against its original three bars and confirms all
    # touches are later than formation and visible by the requested cutoff.
    raw_touches = (
        _precomputed_touches
        if _precomputed_touches is not None
        else midpoint_interactions(gap, bars, timeframe=timeframe, cutoff=cutoff)
    )
    fvg_id = _stable_id("fvg", _fvg_payload(gap, source, price_semantics))
    identity = FVGIdentity(
        fvg_id=fvg_id,
        direction=gap.direction,
        lower=gap.lower,
        upper=gap.upper,
        midpoint=gap.midpoint,
        raw_symbol=source.raw_symbol,
        normalized_symbol=source.normalized_symbol,
        broker_feed=source.broker_feed,
        symbol_role=source.symbol_role,
        timeframe=source.timeframe,
        formation_bar_ids=gap.bar_ids,
        formation_open_raw=source.bar_open_raw,
        known_at_raw=gap.known_at_raw,
        price_semantics=price_semantics,
    )
    links = []
    for touch in raw_touches:
        if touch.is_entry is not False or not touch.features:
            raise FeatureRefusal("invalid_caller_argument")
        touch_record = touch.features[0]
        expected_source_ids = gap.bar_ids + (touch.bar_id,)
        touch_bar = bars_by_id.get(touch.bar_id)
        if touch_bar is None or (
            touch_record.source_bar_ids != expected_source_ids
            or touch_record.raw_symbol != source.raw_symbol
            or touch_record.normalized_symbol != source.normalized_symbol
            or touch_record.broker_feed != source.broker_feed
            or touch_record.symbol_role != source.symbol_role
            or touch_record.timeframe != source.timeframe
            or touch_record.known_at_raw != touch.known_at_raw
            or touch_record.bar_open_raw != touch_bar.raw_open_time
            or touch_record.bar_close_raw != touch_bar.raw_close_time
            or touch_record.known_at != touch_bar.close_time
            or touch_bar.instrument != instrument
            or touch_bar.timeframe != timeframe
        ):
            raise FeatureRefusal("provenance_missing")
        touch_id = _stable_id("touch", _touch_payload(fvg_id, touch, touch_record))
        links.append(MidpointTouchLink(
            touch_id=touch_id,
            fvg_id=fvg_id,
            bar_id=touch.bar_id,
            touch_bar_open_raw=touch_record.bar_open_raw,
            touch_known_at_raw=touch.known_at_raw,
            source_bar_ids=expected_source_ids,
            is_entry=False,
        ))
    if len({item.touch_id for item in links}) != len(links):
        raise FeatureRefusal("provenance_missing")
    return FVGLinkage(fvg=identity, touches=tuple(links))

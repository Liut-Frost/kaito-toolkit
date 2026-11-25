"""Causal UTC SMT divergence comparison between correlated instruments."""

from dataclasses import dataclass
from typing import Literal
import pandas as pd
from ict_engine import Swing

Direction = Literal["bullish", "bearish"]


@dataclass
class SMTResult:
    confirmed: bool
    detail: str


def _utc_timestamp(value) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def _eligible_swings(swings, kind, decision_time, lookback):
    start = decision_time - lookback
    return [
        swing for swing in swings
        if swing.kind == kind
        and _utc_timestamp(swing.confirmed_time) <= decision_time
        and start <= _utc_timestamp(swing.pivot_time) <= decision_time
    ]


def _pair_reference(primary, reference_candidates, used, tolerance):
    candidates = [
        swing for swing in reference_candidates
        if id(swing) not in used
        and abs(_utc_timestamp(primary.pivot_time) - _utc_timestamp(swing.pivot_time)) <= tolerance
    ]
    if not candidates:
        return None
    chosen = min(candidates, key=lambda swing: (
        abs(_utc_timestamp(primary.pivot_time) - _utc_timestamp(swing.pivot_time)),
        -swing.price if swing.kind == "high" else swing.price,
        -_utc_timestamp(swing.pivot_time).timestamp(),
    ))
    used.add(id(chosen))
    return chosen


def check_smt_divergence(
    primary_symbol: str,
    primary_df: pd.DataFrame,
    primary_swings: list[Swing],
    decision_time,
    sweep_direction: Direction,
    other_symbol: str,
    other_df: pd.DataFrame,
    other_swings: list[Swing],
    is_dxy: bool = False,
    smt_lookback_duration: pd.Timedelta = pd.Timedelta(minutes=300),
    smt_pivot_tolerance: pd.Timedelta = pd.Timedelta(minutes=30),
) -> SMTResult:
    """Evaluate two confirmed primary swings against distinct UTC-aligned twins."""
    if not isinstance(smt_lookback_duration, pd.Timedelta) or smt_lookback_duration <= pd.Timedelta(0):
        raise ValueError("smt_lookback_duration must be a positive pandas Timedelta")
    if not isinstance(smt_pivot_tolerance, pd.Timedelta) or smt_pivot_tolerance < pd.Timedelta(0):
        raise ValueError("smt_pivot_tolerance must be a non-negative pandas Timedelta")

    decision = _utc_timestamp(decision_time)
    primary_kind = "high" if sweep_direction == "bearish" else "low"
    reference_kind = ("low" if primary_kind == "high" else "high") if is_dxy else primary_kind

    primary_candidates = _eligible_swings(
        primary_swings, primary_kind, decision, smt_lookback_duration
    )
    primary_candidates.sort(key=lambda swing: (
        _utc_timestamp(swing.pivot_time), _utc_timestamp(swing.confirmed_time)
    ))
    if len(primary_candidates) < 2:
        return SMTResult(False, "Insufficient confirmed primary swings inside the UTC lookback")
    s1_primary, s2_primary = primary_candidates[-2], primary_candidates[-1]
    if not (_utc_timestamp(s1_primary.pivot_time) < _utc_timestamp(s2_primary.pivot_time)):
        return SMTResult(False, "Primary swings are not chronologically ordered")

    reference_candidates = _eligible_swings(
        other_swings, reference_kind, decision, smt_lookback_duration
    )
    used = set()
    s1_reference = _pair_reference(
        s1_primary, reference_candidates, used, smt_pivot_tolerance
    )
    if s1_reference is None:
        return SMTResult(False, "No eligible UTC-aligned reference twin for S1")
    s2_reference = _pair_reference(
        s2_primary, reference_candidates, used, smt_pivot_tolerance
    )
    if s2_reference is None:
        return SMTResult(False, "No distinct eligible UTC-aligned reference twin for S2")
    if not (_utc_timestamp(s1_reference.pivot_time) < _utc_timestamp(s2_reference.pivot_time)):
        return SMTResult(False, "Reference twins violate chronological order; no valid SMT pair")

    primary_made_extreme = (
        s2_primary.price > s1_primary.price
        if primary_kind == "high"
        else s2_primary.price < s1_primary.price
    )
    reference_made_extreme = (
        s2_reference.price < s1_reference.price
        if reference_kind == "low"
        else s2_reference.price > s1_reference.price
    ) if is_dxy else (
        s2_reference.price > s1_reference.price
        if reference_kind == "high"
        else s2_reference.price < s1_reference.price
    )

    confirmed = bool(primary_made_extreme and not reference_made_extreme)
    detail = (
        f"{primary_symbol} {primary_kind} sequence "
        f"{'made a new extreme' if primary_made_extreme else 'did not make a new extreme'}; "
        f"{other_symbol} paired {reference_kind} sequence "
        f"{'also made its expected extreme' if reference_made_extreme else 'failed to make its expected extreme'} "
        f"-> SMT {'CONFIRMED' if confirmed else 'not confirmed'}"
    )
    return SMTResult(confirmed=confirmed, detail=detail)

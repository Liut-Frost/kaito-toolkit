"""
fractal_engine.py
Orchestrates the full top-down model:

Monthly/Weekly  -> macro context (can cap/invalidate lower TF bias)
Daily           -> actual trade bias
4H              -> zone + TP liquidity pool
Fractal descent -> at each TF drop: tap PD array -> sweep nearest liquidity
                   -> check SMT -> confirm displacement -> new FVG becomes
                   next PD array -> repeat down to M15
M15             -> Order Block identification + entry trigger

This is v1: a deterministic first pass at highly discretionary ICT logic.
Expect to tune thresholds/rules against your own chart reads (see README).
"""

from dataclasses import dataclass, field
from typing import Optional, Literal
import pandas as pd

import ict_engine as ict
from smt import check_smt_divergence, SMTResult
from trade_math import build_trade_plan, TradePlan
from session_filter import is_in_killzone

Direction = Literal["bullish", "bearish"]


@dataclass
class TFAnalysis:
    timeframe: str
    structure_state: Optional[ict.StructureState]
    dealing_range: Optional[ict.DealingRange]
    bias: Optional[Direction]
    pd_array: Optional[ict.HTFPDArray]
    note: str = ""


@dataclass
class SignalResult:
    symbol: str
    valid: bool
    trade_plan: Optional[TradePlan]
    reasoning_trail: list[str] = field(default_factory=list)
    order_block: Optional[ict.OrderBlock] = None
    entry_price: Optional[float] = None
    sweep_time: Optional[pd.Timestamp] = None


def select_relevant_htf_array(
    provider: ict.HTFPDArrayProvider,
    timeframe: str,
    dealing_range: Optional[ict.DealingRange],
    bias: Direction,
    decision_time: Optional[pd.Timestamp] = None,
    require_rejection: bool = False,
) -> Optional[ict.HTFPDArray]:
    if dealing_range is None:
        return None
    candidates = []
    for array in provider.strategy_pois(bias, decision_time):
        if array.timeframe != timeframe:
            continue
        if require_rejection and (
            not array.has_rejected
            or array.rejection_confirmed_time is None
            or (decision_time is not None and array.rejection_confirmed_time > decision_time)
        ):
            continue
        center = (array.top + array.bottom) / 2
        if not (dealing_range.low <= center <= dealing_range.high):
            continue
        in_premium = center > dealing_range.midpoint
        if bias == "bearish" and not in_premium:
            continue
        if bias == "bullish" and in_premium:
            continue
        candidates.append(array)
    if not candidates:
        return None
    return max(candidates, key=lambda a: (
        a.formed_time.value if a.formed_time is not None else -1,
        a.formed_index, a.source_id,
    ))



def _analyze_structure_and_range(
    df: pd.DataFrame,
    fvgs: list[ict.FVG],
    provider: ict.HTFPDArrayProvider,
    swings: Optional[list[ict.Swing]] = None,
    sweeps: tuple[ict.LiquiditySweep, ...] | list[ict.LiquiditySweep] = (),
    decision_index: Optional[int] = None,
):
    """Run one timeframe's causal structure-first, dealing-range-second pipeline."""
    if df.empty:
        raise ValueError("Cannot analyze an empty timeframe")
    cutoff = len(df) - 1 if decision_index is None else int(decision_index)
    if cutoff < 0 or cutoff >= len(df):
        raise ValueError("decision_index is outside the timeframe dataframe")
    active_swings = ict.detect_swings(df, fvgs) if swings is None else swings
    structure_state = ict.analyze_market_structure(
        df, active_swings, fvgs, htf_pd_provider=provider, sweeps=sweeps
    )
    legs = ict.detect_displacement_legs(df, active_swings, fvgs)
    dealing_range = ict.build_dealing_range(
        legs, external_trend=structure_state.external_trend,
        decision_index=cutoff,
    )
    return active_swings, structure_state, legs, dealing_range

def analyze_timeframe(df: pd.DataFrame, timeframe: str = "unknown") -> TFAnalysis:
    fvgs = ict.detect_fvgs(df)
    swings = ict.detect_swings(df, fvgs)
    ict.mark_filled_fvgs(fvgs, df)
    pd_provider = ict.build_htf_pd_array_provider({timeframe: (df, fvgs)})

    # Shared timeframe-local contract: structure first, range second.
    swings, structure_state, legs, dealing_range = _analyze_structure_and_range(
        df, fvgs, pd_provider, swings=swings
    )
    decision_index = len(df) - 1

    # Cold start stays unclassified: displacement direction cannot manufacture
    # an external trend when structure has not established one.
    bias = structure_state.external_trend
    pd_array = (
        select_relevant_htf_array(
            pd_provider, timeframe, dealing_range, bias,
            decision_time=df.index[-1],
        )
        if dealing_range and bias else None
    )

    return TFAnalysis(
        timeframe=timeframe, structure_state=structure_state,
        dealing_range=dealing_range, bias=bias, pd_array=pd_array,
    )


def macro_context_check(monthly: TFAnalysis, weekly: TFAnalysis, daily_bias: Direction) -> tuple[bool, str]:
    """
    Monthly/Weekly act as a filter, not a signal source. If price is sitting
    inside a monthly/weekly PD array opposing the daily bias, that caps
    conviction -- v1 treats this as a hard block; loosen this if it's too
    conservative once you've watched it run.
    """
    for label, analysis in [("Monthly", monthly), ("Weekly", weekly)]:
        if analysis.pd_array and analysis.pd_array.direction != daily_bias:
            return False, f"{label} PD array ({analysis.pd_array.direction}) opposes Daily bias ({daily_bias}) -- context blocks trade"
    return True, "Monthly/Weekly context does not oppose Daily bias"


def fractal_descend(
    symbol: str,
    daily_df: pd.DataFrame,
    h4_df: pd.DataFrame,
    m15_df: pd.DataFrame,
    daily_bias: Direction,
    other_symbol: str,
    other_h4_df: pd.DataFrame,
    dxy_h4_df: pd.DataFrame,
    min_rr: float = 3.0,
    require_killzone: bool = True,
    killzone_config: Optional[dict] = None,
) -> SignalResult:
    trail = []
    trail.append(f"Daily bias established: {daily_bias}")

    # --- Session / Killzone filter check ---
    latest_m15_time = m15_df.index[-1]
    in_kz, kz_name = is_in_killzone(latest_m15_time, killzone_config)

    if require_killzone and not in_kz:
        trail.append(f"Session filter: {latest_m15_time} is outside active ICT killzones -- skipping setup")
        return SignalResult(symbol, False, None, trail)
    elif in_kz:
        trail.append(f"Session filter: active inside {kz_name} killzone ({latest_m15_time})")

    # --- 4H: zone identification ---
    h4_fvgs = ict.detect_fvgs(h4_df)
    h4_swings = ict.detect_swings(h4_df, h4_fvgs)
    ict.mark_filled_fvgs(h4_fvgs, h4_df)
    daily_fvgs = ict.detect_fvgs(daily_df)
    ict.mark_filled_fvgs(daily_fvgs, daily_df)
    htf_pd_provider = ict.build_htf_pd_array_provider({
        "daily": (daily_df, daily_fvgs),
        "4h": (h4_df, h4_fvgs),
    })
    h4_swings, h4_structure_state, h4_legs, h4_range = (
        _analyze_structure_and_range(
            h4_df, h4_fvgs, htf_pd_provider, swings=h4_swings
        )
    )

    if not h4_range:
        trail.append("4H: no qualifying dealing range found -- no setup")
        return SignalResult(symbol, False, None, trail)

    h4_pd_array = select_relevant_htf_array(
        htf_pd_provider, "4h", h4_range, daily_bias,
        decision_time=h4_df.index[-1], require_rejection=True,
    )
    if not h4_pd_array:
        trail.append("4H: no valid, causally confirmed rejected HTF PD array in the active range -- no setup")
        return SignalResult(symbol, False, None, trail)

    trail.append(
        f"4H: rejected {h4_pd_array.array_type} identified as zone "
        f"[{h4_pd_array.bottom:.5f} - {h4_pd_array.top:.5f}]"
    )
    zone_touch_idx = h4_pd_array.interaction_index
    if zone_touch_idx is None or h4_pd_array.rejection_confirmed_index is None:
        trail.append("4H: HTF interaction/rejection is not confirmed -- no setup yet")
        return SignalResult(symbol, False, None, trail)

    trail.append(
        f"4H: PD-array interaction at {h4_df.index[zone_touch_idx]} "
        f"rejection confirmed at {h4_pd_array.rejection_confirmed_time}"
    )

    # --- drop to M15: sweep -> SMT -> displacement -> CISD-driven OB ---
    m15_fvgs = ict.detect_fvgs(m15_df)
    m15_swings = ict.detect_swings(m15_df, m15_fvgs)
    sweep_direction: Direction = "bearish" if daily_bias == "bearish" else "bullish"

    range_extreme = h4_range.low if daily_bias == "bullish" else h4_range.high
    range_confirmation_index = None
    formed_by = getattr(h4_range, "formed_by", None)
    if formed_by is not None:
        h4_range_confirmation_time = (
            h4_df.index[formed_by.confirmed_index] + pd.Timedelta(hours=4)
        )
        mapped_index = int(m15_df.index.searchsorted(
            h4_range_confirmation_time, side="left"
        ))
        if mapped_index < len(m15_df):
            range_confirmation_index = mapped_index
    level = ict.find_nearest_liquidity_level(
        m15_df, m15_swings, len(m15_df) - 1, sweep_direction, range_extreme,
        range_confirmed_index=range_confirmation_index,
    )
    if level is None:
        trail.append("M15: no confirmed eligible liquidity pool -- no setup")
        return SignalResult(symbol, False, None, trail)

    sweep = ict.detect_liquidity_sweep(
        m15_df, level, sweep_direction, decision_index=len(m15_df) - 1
    )

    # Feed confirmed typed sweep evidence into structure before constructing
    # the M15 range. Empty collection preserves backwards-compatible behavior.
    m15_sweeps = [sweep] if sweep is not None else []
    m15_swings, m15_structure_state, m15_legs, _m15_dealing_range = (
        _analyze_structure_and_range(
            m15_df, m15_fvgs, htf_pd_provider,
            swings=m15_swings, sweeps=m15_sweeps,
        )
    )

    if not sweep:
        level_price = level.price if isinstance(level, ict.LiquidityPool) else float(level)
        trail.append(f"M15: no liquidity sweep detected yet at level {level_price:.5f} -- no setup yet")
        return SignalResult(symbol, False, None, trail)

    trail.append(f"M15: liquidity sweep confirmed at {sweep.time} (level {sweep.level_swept:.5f})")

    # --- SMT check at the sweep ---
    other_swings = ict.detect_swings(other_h4_df)
    dxy_swings = ict.detect_swings(dxy_h4_df)

    smt_vs_pair: SMTResult = check_smt_divergence(
        symbol, m15_df, m15_swings, m15_df.index[sweep.confirmed_index], sweep_direction,
        other_symbol, other_h4_df, other_swings, is_dxy=False,
    )
    smt_vs_dxy: SMTResult = check_smt_divergence(
        symbol, m15_df, m15_swings, m15_df.index[sweep.confirmed_index], sweep_direction,
        "DXY", dxy_h4_df, dxy_swings, is_dxy=True,
    )
    trail.append(f"SMT vs {other_symbol}: {smt_vs_pair.detail}")
    trail.append(f"SMT vs DXY: {smt_vs_dxy.detail}")

    if not (smt_vs_pair.confirmed or smt_vs_dxy.confirmed):
        trail.append("SMT: no divergence confirmed on either correlated instrument -- setup weakened, skipping")
        return SignalResult(symbol, False, None, trail)

    # --- M15: detect CISD events & Order Blocks after the sweep ---
    ict.mark_filled_fvgs(m15_fvgs, m15_df)

    # Slice post-sweep for CISD detection
    m15_post_sweep = m15_df.iloc[sweep.index:].copy()
    post_sweep_fvgs = [f for f in m15_fvgs if f.start_index >= sweep.index]

    # Run CISD events detection with Domain 3 isolated displacement support
    cisd_events = ict.detect_cisd_events(m15_df, fvgs=m15_fvgs)
    post_sweep_events = [e for e in cisd_events if e.index >= sweep.index]

    if not post_sweep_events:
        trail.append("M15: no CISD delivery flip confirmed yet after the sweep -- no setup yet")
        return SignalResult(symbol, False, None, trail)

    # Identify order blocks from CISD flips (Domain 2 spec), including trap liquidity checks
    obs = ict.identify_order_blocks_from_cisd(
        m15_df, post_sweep_events, m15_fvgs, swings=m15_swings,
        decision_index=len(m15_df) - 1,
    )

    # Filter for OBs that align with daily bias and are currently valid
    qualifying_obs = [
        ob for ob in obs
        if ob.direction == daily_bias and ob.valid and not ob.mitigated
    ]

    # Log any trap invalidations for transparency
    trap_obs = [ob for ob in obs if ob.direction == daily_bias and ob.is_trap]
    for tob in trap_obs:
        trail.append(f"Domain 2 trap filter: {tob.trap_reason} -- setup disqualified")

    if not qualifying_obs:
        trail.append(f"M15: CISD occurred but no fresh, unmitigated {daily_bias} Order Block found")
        return SignalResult(symbol, False, None, trail)

    # Pick the most recent qualifying Order Block
    order_block = qualifying_obs[-1]

    # --- Domain 4: HTF OB validation uses the unified typed provider only ---
    htf_valid = htf_pd_provider.supports_order_block(
        order_block, decision_time=m15_df.index[-1]
    )
    if not htf_valid:
        trail.append(
            "Domain 4 HTF context check: no same-direction, historically interacted "
            "and rejection-confirmed typed HTF array -- skipping setup"
        )
        return SignalResult(symbol, False, None, trail, order_block)

    trail.append(f"M15: CISD-confirmed {order_block.direction.upper()} Order Block at {order_block.time} "
                 f"[{order_block.low:.5f} - {order_block.high:.5f}] (HTF context confirmed)")

    # Entry price selection: alternate entry (CISD candle open) for rapid run, else OB midpoint
    if order_block.alt_entry_price is not None:
        entry_price = order_block.alt_entry_price
        trail.append(f"Entry model: alternate limit @ {entry_price:.5f} (CISD confirming candle open, rapid run)")
        # Structural SL beyond the liquidity sweep
        custom_sl = ict.compute_structural_sl(m15_df, m15_swings, order_block, sweep)
    else:
        entry_price = order_block.mean_threshold
        trail.append(f"Entry model: standard limit @ 50% Mean Threshold {entry_price:.5f}")
        custom_sl = None

    trade_plan = build_trade_plan(order_block, entry_price, h4_df, h4_swings, min_rr=min_rr)

    # Apply custom structural SL if this was an alternate entry path
    if custom_sl is not None:
        trade_plan.stop_loss = custom_sl
        risk = abs(trade_plan.entry - trade_plan.stop_loss)
        reward = abs(trade_plan.take_profit - trade_plan.entry) if trade_plan.take_profit else 0.0
        trade_plan.rr = reward / risk if risk > 0 else 0.0
        trade_plan.valid = trade_plan.rr >= min_rr
        if not trade_plan.valid:
            trade_plan.reason = f"RR {trade_plan.rr:.2f} below minimum {min_rr}"

    trail.append(f"Trade plan: entry {trade_plan.entry:.5f}, SL {trade_plan.stop_loss:.5f}, "
                 f"TP {trade_plan.take_profit if trade_plan.take_profit else 'N/A'}, RR {trade_plan.rr:.2f}")

    if not trade_plan.valid:
        trail.append(f"Filtered out: {trade_plan.reason}")
        return SignalResult(symbol, False, trade_plan, trail, order_block, entry_price, sweep.time)

    trail.append("All conditions met -- signal confirmed")
    return SignalResult(symbol, True, trade_plan, trail, order_block, entry_price, sweep.time)


def run_model(symbol: str, other_symbol: str, dataset: dict, min_rr: float = 3.0,
              require_killzone: bool = True, killzone_config: Optional[dict] = None) -> SignalResult:
    """
    dataset structure: dataset[symbol_label]["monthly"/"weekly"/"daily"/"h4"/"m15"] = df
    """
    monthly = analyze_timeframe(dataset[symbol]["monthly"], "monthly")
    weekly = analyze_timeframe(dataset[symbol]["weekly"], "weekly")
    daily = analyze_timeframe(dataset[symbol]["daily"], "daily")

    if not daily.bias:
        return SignalResult(symbol, False, None, ["Daily: no clear bias established -- no setup"])

    context_ok, context_note = macro_context_check(monthly, weekly, daily.bias)
    if not context_ok:
        return SignalResult(symbol, False, None, [context_note])

    return fractal_descend(
        symbol=symbol,
        daily_df=dataset[symbol]["daily"],
        h4_df=dataset[symbol]["h4"],
        m15_df=dataset[symbol]["m15"],
        daily_bias=daily.bias,
        other_symbol=other_symbol,
        other_h4_df=dataset[other_symbol]["h4"],
        dxy_h4_df=dataset["DXY"]["h4"],
        min_rr=min_rr,
        require_killzone=require_killzone,
        killzone_config=killzone_config,
    )

import sys
from pathlib import Path
from unittest.mock import Mock
from types import ModuleType

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ict_engine as ict
import fractal_engine as fractal
from smt import check_smt_divergence

# main.py imports rendering and Telegram adapters at module load. Replace those
# adapters before importing main so the integration test cannot initialize
# optional plotting/network dependencies or reach external services.
_chart_stub = ModuleType("chart_render")
_chart_stub.render_signal_chart = Mock(name="render_signal_chart")
_telegram_stub = ModuleType("telegram_alert")
_telegram_stub.deliver_signal = Mock(name="deliver_signal")
_telegram_stub.send_telegram_message = Mock(name="send_telegram_message")
sys.modules["chart_render"] = _chart_stub
sys.modules["telegram_alert"] = _telegram_stub
import main as app_main


def make_bars(n, freq, seed, start="2026-01-01", base=1.12):
    rng = np.random.default_rng(seed)
    close = base + np.cumsum(rng.normal(0.00001, 0.00025, n))
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) + rng.uniform(0.00005, 0.00025, n)
    low = np.minimum(open_, close) - rng.uniform(0.00005, 0.00025, n)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close},
        index=pd.date_range(start, periods=n, freq=freq, tz="UTC"),
    )


def swing_snapshot(swings, cutoff):
    result = []
    for swing in swings:
        if swing.confirmed_index > cutoff:
            continue
        visible_tier_promotions = [
            value for value in (
                swing.confirmed_ith_index, swing.confirmed_itl_index,
                swing.confirmed_lth_index, swing.confirmed_ltl_index,
            ) if value is not None and value <= cutoff
        ]
        source_as_of_cutoff = (
            swing.qualification_source if visible_tier_promotions else "three_bar"
        )
        result.append((
            swing.pivot_index, str(swing.pivot_time), swing.confirmed_index,
            str(swing.confirmed_time), float(swing.price), swing.kind, swing.tier,
            swing.confirmed_ith_index if swing.confirmed_ith_index is not None and swing.confirmed_ith_index <= cutoff else None,
            swing.confirmed_itl_index if swing.confirmed_itl_index is not None and swing.confirmed_itl_index <= cutoff else None,
            swing.confirmed_lth_index if swing.confirmed_lth_index is not None and swing.confirmed_lth_index <= cutoff else None,
            swing.confirmed_ltl_index if swing.confirmed_ltl_index is not None and swing.confirmed_ltl_index <= cutoff else None,
            source_as_of_cutoff,
        ))
    return result


def event_snapshot(state, cutoff):
    return [
        (e.kind, e.index, str(e.time), e.direction, e.scope,
         getattr(e.broken_swing, "pivot_index", None),
         getattr(e.structural_origin, "pivot_index", None),
         getattr(e.liquidity_sweep, "sweep_index", None),
         getattr(e.htf_pd_array, "source_id", None),
         e.displacement_status.value if e.displacement_status else None)
        for e in state.events if e.index <= cutoff
    ]


def range_snapshot(value):
    if value is None:
        return None
    return (value.high, value.low, value.midpoint,
            value.formed_by.confirmed_index if value.formed_by else None,
            value.formed_by.direction if value.formed_by else None)


def test_daily_h4_m15_share_structure_first_range_second_pipeline(monkeypatch):
    frames = {
        "daily": make_bars(28, "1D", 11),
        "4h": make_bars(28, "4h", 12),
        "m15": make_bars(28, "15min", 13),
    }
    typed_array = ict.HTFPDArray(
        array_type="fvg", timeframe="4h", direction="bullish",
        top=1.121, bottom=1.119, proximal_edge=1.121,
        distal_edge=1.119, ce_50=1.120, formed_index=2,
        formed_time=frames["4h"].index[2], source_id="shared-e2e-zone",
    )
    provider = ict.HTFPDArrayProvider([typed_array])
    calls = []
    original_analyze = ict.analyze_market_structure
    original_range = ict.build_dealing_range

    def analyze_spy(df, swings, fvgs, **kwargs):
        calls.append(("structure", len(df), kwargs.get("sweeps", ()), kwargs.get("htf_pd_provider")))
        return original_analyze(df, swings, fvgs, **kwargs)

    def range_spy(legs, external_trend=None, decision_index=None):
        calls.append(("range", decision_index, external_trend))
        assert calls[-2][0] == "structure"
        assert calls[-2][1] == decision_index + 1
        return original_range(legs, external_trend=external_trend, decision_index=decision_index)

    monkeypatch.setattr(ict, "analyze_market_structure", analyze_spy)
    monkeypatch.setattr(ict, "build_dealing_range", range_spy)

    sweep = ict.LiquiditySweep(
        sweep_index=20, confirmed_index=22,
        time=frames["m15"].index[20],
        pool=ict.LiquidityPool("e2e-pool", 1.1, "low", 10),
        direction="bullish",
    )
    outputs = {}
    for timeframe in ("daily", "4h", "m15"):
        df = frames[timeframe]
        fvgs = []
        swings = ict.detect_swings(df, fvgs)
        sweeps = [sweep] if timeframe == "m15" else []
        outputs[timeframe] = fractal._analyze_structure_and_range(
            df, fvgs, provider, swings=swings, sweeps=sweeps,
        )
        active_swings, state, legs, dealing_range = outputs[timeframe]
        assert isinstance(state, ict.StructureState)
        assert all(leg.displacement_status is ict.DisplacementStatus.UNAVAILABLE_PENDING for leg in legs)
        assert state.external_trend in (None, "bullish", "bearish")
        assert range_snapshot(dealing_range) == range_snapshot(
            original_range(
                legs, external_trend=state.external_trend,
                decision_index=len(df) - 1,
            )
        )

    assert [item[0] for item in calls] == ["structure", "range"] * 3
    assert calls[4][2] == [sweep]
    assert all(calls[i][3] is provider for i in (0, 2, 4))
    # H4's range receives H4's own structure trend; no Daily-bias argument exists.
    assert calls[3][2] == outputs["4h"][1].external_trend




def test_fractal_descend_runs_h4_to_m15_with_real_typed_pool_sweep_and_utc_smt(monkeypatch):
    h4 = make_bars(18, "4h", 707, start="2026-05-01", base=1.10)
    daily = make_bars(24, "1D", 708, start="2026-05-01", base=1.10)
    m15 = make_bars(283, "15min", 709, start="2026-05-01", base=1.10)
    # Keep all pre-sweep lows above the range pool, then create one complete
    # bullish sweep whose second forward candle confirms at the final index.
    m15.loc[:, "open"] = 1.100
    m15.loc[:, "high"] = 1.101
    m15.loc[:, "low"] = 1.099
    m15.loc[:, "close"] = 1.100
    m15.loc[m15.index[280], ["open", "high", "low", "close"]] = [1.099, 1.101, 0.999, 1.001]
    m15.loc[m15.index[281], ["open", "high", "low", "close"]] = [1.001, 1.003, 1.0005, 1.002]
    m15.loc[m15.index[282], ["open", "high", "low", "close"]] = [1.002, 1.004, 1.001, 1.003]

    origin = ict.Swing(
        pivot_index=15, pivot_time=h4.index[15], confirmed_index=16,
        confirmed_time=h4.index[16], price=1.0, kind="low", tier="STL",
    )
    leg = ict.DisplacementLeg(
        start_index=15, end_index=16, direction="bullish",
        origin_swing=origin, extreme_price=1.2, confirmed_index=16,
        start_pivot_index=15, end_pivot_index=16,
        start_price=1.0, end_price=1.2,
    )
    array = ict.HTFPDArray(
        array_type="fvg", timeframe="4h", direction="bullish",
        top=1.10, bottom=1.00, proximal_edge=1.10, distal_edge=1.00,
        ce_50=1.05, formed_index=0, formed_time=h4.index[0],
        has_interacted=True, interaction_index=1, interaction_time=h4.index[1],
        has_rejected=True, is_mitigated=True,
        rejection_confirmed_index=1, rejection_confirmed_time=h4.index[1],
        source_id="fractal-descend-htf-zone",
    )
    provider = ict.HTFPDArrayProvider([array])
    smt_calls = []

    monkeypatch.setattr(fractal, "is_in_killzone", lambda *args, **kwargs: (True, "test"))
    monkeypatch.setattr(ict, "detect_fvgs", lambda df: [])
    monkeypatch.setattr(ict, "detect_swings", lambda df, fvgs=None: [])
    monkeypatch.setattr(ict, "mark_filled_fvgs", lambda fvgs, df: None)
    monkeypatch.setattr(ict, "build_htf_pd_array_provider", lambda mapping: provider)
    monkeypatch.setattr(ict, "detect_displacement_legs", lambda df, swings, fvgs: [leg])
    monkeypatch.setattr(ict, "detect_cisd_events", lambda df, fvgs=None: [])

    def smt_spy(*args, **kwargs):
        smt_calls.append(args[3])
        return fractal.SMTResult(True, "mock-confirmed SMT")

    monkeypatch.setattr(fractal, "check_smt_divergence", smt_spy)

    result = fractal.fractal_descend(
        symbol="EURUSD", daily_df=daily, h4_df=h4, m15_df=m15,
        daily_bias="bullish", other_symbol="GBPUSD",
        other_h4_df=h4.copy(), dxy_h4_df=h4.copy(),
        require_killzone=True,
    )

    assert result.valid is False
    assert any("no CISD delivery flip" in line for line in result.reasoning_trail)
    assert len(smt_calls) == 2
    assert all(pd.Timestamp(value).tzinfo is not None for value in smt_calls)
    assert all(pd.Timestamp(value).tz_convert("UTC") == m15.index[282] for value in smt_calls)
    assert provider.arrays[0] is array

def test_bearish_mss_preserves_distinct_broken_origin_and_opposing_sweep_references(monkeypatch):
    index = pd.date_range("2026-03-01", periods=10, freq="15min", tz="UTC")
    bullish = pd.DataFrame({
        "open":  [8, 8, 8, 8, 8, 7, 8, 9, 10, 10],
        "high":  [9, 9, 10, 9, 9, 8, 9, 10, 12, 11],
        "low":   [7, 7, 7, 7, 6, 5, 7, 8, 9, 9],
        "close": [8, 8, 8, 8, 8, 7, 8, 9, 11, 10],
    }, index=index)
    bearish = pd.DataFrame(index=index)
    bearish["open"] = 20.0 - bullish["open"]
    bearish["high"] = 20.0 - bullish["low"]
    bearish["low"] = 20.0 - bullish["high"]
    bearish["close"] = 20.0 - bullish["close"]
    broken = ict.Swing(
        pivot_index=2, pivot_time=index[2], confirmed_index=3,
        confirmed_time=index[3], price=10.0, kind="low", tier="STL",
        confirmed_ltl_index=3,
    )
    origin = ict.Swing(
        pivot_index=5, pivot_time=index[5], confirmed_index=7,
        confirmed_time=index[7], price=15.0, kind="high", tier="STH",
        confirmed_ith_index=7,
    )
    sweep = ict.LiquiditySweep(
        sweep_index=5, confirmed_index=7, time=index[5],
        pool=ict.LiquidityPool("buyside-1", 14.0, "high", 4),
        direction="bearish",
    )
    monkeypatch.setattr(
        ict, "check_run_displacement_quality",
        lambda *args, **kwargs: (ict.DisplacementStatus.QUALIFIED, "test qualification"),
    )

    state = ict.analyze_market_structure(
        bearish, [broken, origin], [], sweeps=[sweep]
    )
    event = next(e for e in state.events if e.scope == "external")
    assert event.kind == "EXTERNAL_MSS"
    assert event.broken_swing is broken
    assert event.structural_origin is origin
    assert event.liquidity_sweep is sweep
    assert event.catalyst_ref is sweep
    assert len({id(event.broken_swing), id(event.structural_origin), id(event.catalyst_ref)}) == 3
    assert state.external_trend == "bearish"



def test_mss_selects_latest_eligible_sweep_at_inclusive_origin_boundary(monkeypatch):
    df = make_bars(10, "15min", 606, base=8.0)
    df.loc[:, "open"] = [8, 8, 8, 8, 8, 7, 8, 9, 10, 10]
    df.loc[:, "high"] = [9, 9, 10, 9, 9, 8, 9, 10, 12, 11]
    df.loc[:, "low"] = [7, 7, 7, 7, 6, 5, 7, 8, 9, 9]
    df.loc[:, "close"] = [8, 8, 8, 8, 8, 7, 8, 9, 11, 10]
    index = df.index
    broken = ict.Swing(
        pivot_index=2, pivot_time=index[2], confirmed_index=3,
        confirmed_time=index[3], price=10.0, kind="high", tier="STH",
        confirmed_lth_index=3,
    )
    origin = ict.Swing(
        pivot_index=5, pivot_time=index[5], confirmed_index=7,
        confirmed_time=index[7], price=5.0, kind="low", tier="STL",
        confirmed_itl_index=7,
    )
    earlier = ict.LiquiditySweep(
        sweep_index=5, confirmed_index=7, time=index[5],
        pool=ict.LiquidityPool("earlier", 6.0, "low", 4), direction="bullish",
    )
    latest = ict.LiquiditySweep(
        sweep_index=6, confirmed_index=8, time=index[6],
        pool=ict.LiquidityPool("latest", 6.5, "low", 5), direction="bullish",
    )
    monkeypatch.setattr(
        ict, "check_run_displacement_quality",
        lambda *args, **kwargs: (ict.DisplacementStatus.QUALIFIED, "test qualification"),
    )

    state = ict.analyze_market_structure(
        df, [broken, origin], [], sweeps=[earlier, latest]
    )
    event = next(e for e in state.events if e.scope == "external")
    assert event.kind == "EXTERNAL_MSS"
    assert event.structural_origin is origin
    assert event.liquidity_sweep is latest
    assert event.catalyst_ref is latest


def test_legacy_htf_matrix_and_context_validator_are_not_active_fallbacks():
    assert not hasattr(ict, "build_htf_pd_matrix")
    assert not hasattr(ict, "validate_ob_htf_context")
    assert hasattr(ict, "HTFPDArrayProvider")
    assert hasattr(ict.HTFPDArrayProvider, "supports_order_block")

def test_same_direction_external_continuation_is_bos_after_mss_establishes_trend(monkeypatch):
    index = pd.date_range("2026-04-01", periods=15, freq="15min", tz="UTC")
    df = pd.DataFrame({
        "open":  [8, 8, 8, 8, 8, 7, 8, 9, 10, 11, 11, 11, 11, 12, 13],
        "high":  [9, 9, 10, 9, 9, 8, 9, 10, 12, 12.5, 12, 12, 12, 13.5, 13.5],
        "low":   [7, 7, 7, 7, 6, 5, 7, 8, 9, 10, 10, 10, 10, 12, 12],
        "close": [8, 8, 8, 8, 8, 7, 8, 9, 11, 11, 11, 11, 11, 13, 13],
    }, index=index)
    old_high = ict.Swing(
        pivot_index=2, pivot_time=index[2], confirmed_index=3,
        confirmed_time=index[3], price=10.0, kind="high", tier="STH",
        confirmed_lth_index=3,
    )
    sweep_origin = ict.Swing(
        pivot_index=5, pivot_time=index[5], confirmed_index=7,
        confirmed_time=index[7], price=5.0, kind="low", tier="STL",
        confirmed_itl_index=7,
    )
    new_external_low = ict.Swing(
        pivot_index=6, pivot_time=index[6], confirmed_index=7,
        confirmed_time=index[7], price=6.0, kind="low", tier="STL",
        confirmed_itl_index=7, confirmed_ltl_index=7,
    )
    new_external_high = ict.Swing(
        pivot_index=9, pivot_time=index[9], confirmed_index=11,
        confirmed_time=index[11], price=12.0, kind="high", tier="STH",
        confirmed_ith_index=10, confirmed_lth_index=11,
    )
    sweep = ict.LiquiditySweep(
        sweep_index=5, confirmed_index=7, time=index[5],
        pool=ict.LiquidityPool("bos-setup-pool", 6.0, "low", 4),
        direction="bullish",
    )
    monkeypatch.setattr(
        ict, "check_run_displacement_quality",
        lambda *args, **kwargs: (ict.DisplacementStatus.QUALIFIED, "test qualification"),
    )

    state = ict.analyze_market_structure(
        df, [old_high, sweep_origin, new_external_low, new_external_high],
        [], sweeps=[sweep],
    )
    external_events = [event for event in state.events if event.scope == "external"]
    assert [event.kind for event in external_events] == ["EXTERNAL_MSS", "EXTERNAL_BOS"]
    assert external_events[0].direction == external_events[1].direction == "bullish"
    assert state.external_trend == "bullish"

def test_prefix_invariance_for_structure_swings_ranges_sweeps_smt_and_pd_lifecycle():
    full = make_bars(64, "15min", 202)
    cutoff = 43
    prefix = full.iloc[:cutoff + 1].copy()
    # Deliberately append a future shock so the extended run has additional
    # structural information that must not leak back into the cutoff snapshot.
    full.iloc[cutoff + 1:, full.columns.get_loc("close")] -= np.linspace(0.0, 0.02, len(full) - cutoff - 1)
    full.iloc[cutoff + 1:, full.columns.get_loc("low")] -= np.linspace(0.0, 0.02, len(full) - cutoff - 1)

    prefix_fvgs = ict.detect_fvgs(prefix)
    full_fvgs = ict.detect_fvgs(full)
    prefix_swings = ict.detect_swings(prefix, prefix_fvgs)
    full_swings = ict.detect_swings(full, full_fvgs)

    assert swing_snapshot(prefix_swings, cutoff) == swing_snapshot(full_swings, cutoff)
    prefix_fvg_snapshot = [
        (f.start_index, f.end_index, f.top, f.bottom, f.direction)
        for f in prefix_fvgs if f.end_index <= cutoff
    ]
    full_fvg_snapshot = [
        (f.start_index, f.end_index, f.top, f.bottom, f.direction)
        for f in full_fvgs if f.end_index <= cutoff
    ]
    assert prefix_fvg_snapshot == full_fvg_snapshot

    prefix_state = ict.analyze_market_structure(prefix, prefix_swings, prefix_fvgs)
    full_state = ict.analyze_market_structure(full, full_swings, full_fvgs)
    assert event_snapshot(prefix_state, cutoff) == event_snapshot(full_state, cutoff)

    prefix_legs = ict.detect_displacement_legs(prefix, prefix_swings, prefix_fvgs)
    full_legs = ict.detect_displacement_legs(full, full_swings, full_fvgs)
    prefix_range = ict.build_dealing_range(
        prefix_legs, external_trend=prefix_state.external_trend, decision_index=cutoff
    )
    full_range = ict.build_dealing_range(
        full_legs, external_trend=prefix_state.external_trend, decision_index=cutoff
    )
    assert range_snapshot(prefix_range) == range_snapshot(full_range)

    # Typed pool discovery is also evaluated at T, not from future-confirmed swings.
    anchor = ict.Swing(
        pivot_index=22, pivot_time=prefix.index[22],
        confirmed_index=24, confirmed_time=prefix.index[24],
        price=float(prefix["low"].iloc[22]), kind="low", tier="STL",
    )
    prefix_pool_lookup = ict.find_nearest_liquidity_level(
        prefix, prefix_swings + [anchor], cutoff, "bullish", range_extreme=1.10,
    )
    full_pool_lookup = ict.find_nearest_liquidity_level(
        full, full_swings + [anchor], cutoff, "bullish", range_extreme=1.10,
    )
    assert (prefix_pool_lookup.id, prefix_pool_lookup.price,
            prefix_pool_lookup.confirmed_index) == (
        full_pool_lookup.id, full_pool_lookup.price,
        full_pool_lookup.confirmed_index,
    )

    # A fixed, already-confirmed pool plus an explicit two-candle rejection
    # proves the sweep scanner obeys decision_index on both dataset lengths.
    pool_prefix = ict.LiquidityPool("prefix-pool", 1.10, "low", 30)
    pool_full = ict.LiquidityPool("prefix-pool", 1.10, "low", 30)
    for frame in (prefix, full):
        frame.loc[frame.index[36], ["open", "high", "low", "close"]] = [1.099, 1.101, 1.095, 1.101]
        frame.loc[frame.index[37], ["open", "high", "low", "close"]] = [1.101, 1.103, 1.1005, 1.102]
        frame.loc[frame.index[38], ["open", "high", "low", "close"]] = [1.102, 1.104, 1.101, 1.103]
    prefix_sweep = ict.detect_liquidity_sweep(
        prefix, pool_prefix, "bullish", decision_index=38
    )
    full_sweep = ict.detect_liquidity_sweep(
        full, pool_full, "bullish", decision_index=38
    )
    assert (prefix_sweep.sweep_index, prefix_sweep.confirmed_index) == (
        full_sweep.sweep_index, full_sweep.confirmed_index
    )

    # SMT consumes the same confirmed swings and UTC decision instant even
    # when the reference datasets contain later candles.
    ref_full = make_bars(64, "15min", 303, base=1.30)
    ref_prefix = ref_full.iloc[:cutoff + 1].copy()
    ref_prefix_swings = ict.detect_swings(ref_prefix)
    ref_full_swings = ict.detect_swings(ref_full)
    decision_time = prefix.index[cutoff]
    prefix_smt = check_smt_divergence(
        "EURUSD", prefix, prefix_swings, decision_time, "bullish",
        "GBPUSD", ref_prefix, ref_prefix_swings,
    )
    full_smt = check_smt_divergence(
        "EURUSD", full, full_swings, decision_time, "bullish",
        "GBPUSD", ref_full, ref_full_swings,
    )
    assert (prefix_smt.confirmed, prefix_smt.detail) == (full_smt.confirmed, full_smt.detail)

    # PD-array lifecycle is explicitly evaluated at T, not at the end of the
    # longer dataset. This locks the decision-index contract for replay.
    def lifecycle(frame):
        array = ict.HTFPDArray(
            array_type="fvg", timeframe="4h", direction="bullish",
            top=1.121, bottom=1.119, proximal_edge=1.121,
            distal_edge=1.119, ce_50=1.120,
            formed_index=2, formed_time=frame.index[2], source_id="prefix-zone",
        )
        provider = ict.HTFPDArrayProvider([array])
        provider.update_timeframe("4h", frame, decision_index=cutoff)
        return (
            array.has_interacted, array.interaction_index,
            array.has_rejected, array.rejection_confirmed_index,
            array.is_mitigated, array.invalidated, array.invalidation_index,
            tuple(a.source_id for a in provider.rejected_arrays("bullish", decision_time)),
        )
    assert lifecycle(prefix) == lifecycle(full)


def test_cisd_event_prefix_outputs_do_not_include_future_confirmations():
    full = make_bars(52, "15min", 404)
    cutoff = 35
    prefix = full.iloc[:cutoff + 1].copy()
    prefix_events = ict.detect_cisd_events(prefix, fvgs=ict.detect_fvgs(prefix))
    full_events = ict.detect_cisd_events(full, fvgs=ict.detect_fvgs(full))
    project = lambda events: [
        (event.index, event.direction, event.reference_open,
         event.run_start_index, event.run_end_index)
        for event in events if event.index <= cutoff
    ]
    assert project(prefix_events) == project(full_events)



def test_cisd_order_block_lifecycle_is_prefix_bounded_on_extended_dataset():
    n = 64
    index = pd.date_range("2026-02-01", periods=n, freq="15min", tz="UTC")
    frame = pd.DataFrame({
        "open": [1.204] * n,
        "high": [1.205] * n,
        "low": [1.203] * n,
        "close": [1.204] * n,
    }, index=index)
    # OB candle/run and CISD confirmation are fully knowable by T=43.
    frame.loc[index[38], ["open", "high", "low", "close"]] = [1.200, 1.202, 1.198, 1.201]
    frame.loc[index[39], ["open", "high", "low", "close"]] = [1.201, 1.203, 1.199, 1.202]
    frame.loc[index[40], ["open", "high", "low", "close"]] = [1.202, 1.204, 1.201, 1.203]
    # This future close would invalidate the OB if it leaked into T's state.
    frame.loc[index[52], ["open", "high", "low", "close"]] = [1.190, 1.205, 1.185, 1.190]
    cutoff = 43
    prefix = frame.iloc[:cutoff + 1].copy()
    event = ict.CISDEvent(
        index=40, time=index[40], direction="bullish", reference_open=1.200,
        run_start_index=38, run_end_index=39,
    )

    prefix_ob = ict.identify_order_blocks_from_cisd(
        prefix, [event], [], decision_index=cutoff
    )[0]
    extended_ob = ict.identify_order_blocks_from_cisd(
        frame, [event], [], decision_index=cutoff
    )[0]
    assert (prefix_ob.mitigated, prefix_ob.invalidated,
            prefix_ob.mitigated_index, prefix_ob.invalidated_index) == (
        extended_ob.mitigated, extended_ob.invalidated,
        extended_ob.mitigated_index, extended_ob.invalidated_index,
    )
    assert prefix_ob.invalidated is False
    assert ict.identify_order_blocks_from_cisd(frame, [event], [])[0].invalidated is True

def test_main_run_once_uses_only_mocked_data_model_chart_and_telegram_boundaries(monkeypatch):
    tiny = make_bars(4, "15min", 505)
    fetched = {
        "EURUSD": {"m15": tiny},
        "GBPUSD": {"m15": tiny.copy()},
    }
    monkeypatch.setattr(app_main, "fetch_full_dataset", Mock(return_value=fetched))
    signal = fractal.SignalResult(
        symbol="EURUSD", valid=True, trade_plan=None,
        reasoning_trail=["mocked integration signal"],
    )
    run_model = Mock(return_value=signal)
    render = Mock(return_value="mock-chart.png")
    deliver = Mock(return_value={"ok": True, "mocked": True})
    monkeypatch.setattr(app_main, "run_model", run_model)
    monkeypatch.setattr(app_main, "render_signal_chart", render)
    monkeypatch.setattr(app_main, "deliver_signal", deliver)

    summary = app_main.run_once({
        "telegram_bot_token": "TEST-NOT-A-REAL-TOKEN",
        "telegram_chat_id": "TEST-CHAT",
    })

    app_main.fetch_full_dataset.assert_called_once()
    assert run_model.call_count == 2
    assert render.call_count == 2
    assert deliver.call_count == 2
    assert summary == {
        "EURUSD": "mocked integration signal",
        "GBPUSD": "mocked integration signal",
    }
    assert all(call.args[2] is fetched for call in run_model.call_args_list)


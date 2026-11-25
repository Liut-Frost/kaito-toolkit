import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ict_engine as ict
from smt import check_smt_divergence


def frame(highs, lows, closes=None):
    closes = closes or [(h + l) / 2 for h, l in zip(highs, lows)]
    idx = pd.date_range("2026-01-01", periods=len(highs), freq="15min", tz="UTC")
    return pd.DataFrame({"open": closes, "high": highs, "low": lows, "close": closes}, index=idx)


def swing(pivot, confirmed, price, kind, base="2026-01-01T00:00:00Z"):
    origin = pd.Timestamp(base)
    return ict.Swing(
        pivot_index=pivot, pivot_time=origin + pd.Timedelta(minutes=15 * pivot),
        confirmed_index=confirmed, confirmed_time=origin + pd.Timedelta(minutes=15 * confirmed),
        price=price, kind=kind, tier="STH" if kind == "high" else "STL",
    )


def pool(price=10.0, kind="high", confirmed=1):
    return ict.LiquidityPool(id=f"test:{kind}:{confirmed}", price=price,
                             kind=kind, confirmed_index=confirmed)


def test_liquidity_lookup_returns_typed_pool_and_confirmation_metadata():
    df = frame([9, 9, 9, 9], [8, 8, 8, 8])
    known = swing(0, 2, 9.5, "high")
    future = swing(1, 3, 10.5, "high")
    result = ict.find_nearest_liquidity_level(
        df, [known, future], 3, "bearish", 99.0
    )
    assert isinstance(result, ict.LiquidityPool)
    assert result.price == 9.5
    assert result.confirmed_index == 2
    assert result.id.startswith("swing:high:")


def test_range_extreme_requires_and_carries_its_confirmation_index():
    df = frame([9, 9, 9], [8, 8, 8])
    result = ict.find_nearest_liquidity_level(
        df, [], 2, "bearish", 9.2, range_confirmed_index=1
    )
    assert result.price == 9.2
    assert result.confirmed_index == 1


def test_range_extreme_without_confirmation_is_not_promoted_to_pool():
    df = frame([9, 9, 9], [8, 8, 8])
    assert ict.find_nearest_liquidity_level(df, [], 2, "bearish", 9.2) is None


def test_bearish_sweep_requires_complete_two_candle_forward_rejection():
    df = frame(
        highs=[9.5, 9.5, 9.7, 10.5, 9.8, 9.7],
        lows=[9.0, 9.0, 9.0, 9.5, 9.0, 9.0],
        closes=[9.2, 9.2, 9.3, 10.0, 9.9, 9.8],
    )
    result = ict.detect_liquidity_sweep(df, pool(), "bearish", decision_index=5)
    assert result is not None
    assert result.sweep_index == 3
    assert result.confirmed_index == 5
    assert result.time == df.index[3]
    assert result.pool is not None
    assert result.pool.is_consumed is True


def test_bearish_sweep_rejects_early_close_back_inside_without_both_forward_closes():
    df = frame(
        highs=[9.5, 9.5, 9.7, 10.5, 10.2, 10.1],
        lows=[9.0] * 6,
        closes=[9.2, 9.2, 9.3, 9.9, 10.1, 9.8],
    )
    assert ict.detect_liquidity_sweep(df, pool(), "bearish", 5) is None


def test_bearish_sweep_rejects_incomplete_window_at_decision_index():
    df = frame([9.5, 9.5, 9.5, 10.5, 9.8], [9.0] * 5,
               [9.2, 9.2, 9.2, 10.0, 9.8])
    assert ict.detect_liquidity_sweep(df, pool(), "bearish", 4) is None


def test_bullish_sweep_is_exact_mirror():
    df = frame(
        highs=[11.0] * 6,
        lows=[10.5, 10.5, 10.3, 9.5, 10.2, 10.3],
        closes=[10.8, 10.8, 10.7, 10.0, 10.1, 10.2],
    )
    result = ict.detect_liquidity_sweep(df, pool(10.0, "low"), "bullish", 5)
    assert result is not None
    assert result.sweep_index == 3
    assert result.confirmed_index == 5


def test_pool_confirmed_after_candidate_sweep_cannot_qualify():
    df = frame([9.5, 9.5, 10.5, 9.8, 9.7], [9.0] * 5,
               [9.2, 9.2, 10.0, 9.8, 9.7])
    assert ict.detect_liquidity_sweep(df, pool(10.0, "high", confirmed=3),
                                      "bearish", 4) is None


def test_intermediate_equal_wick_touch_permanently_consumes_buy_side_pool():
    df = frame(
        highs=[9.5, 9.5, 10.0, 10.5, 9.8, 9.7],
        lows=[9.0] * 6,
        closes=[9.2, 9.2, 9.5, 10.0, 9.9, 9.8],
    )
    candidate = pool()
    assert ict.detect_liquidity_sweep(df, candidate, "bearish", 5) is None
    assert candidate.is_consumed is True


def test_intermediate_equal_wick_touch_permanently_consumes_sell_side_pool():
    df = frame(
        highs=[11.0] * 6,
        lows=[10.5, 10.5, 10.0, 9.5, 10.2, 10.3],
        closes=[10.8, 10.8, 10.5, 10.0, 10.1, 10.2],
    )
    candidate = pool(10.0, "low")
    assert ict.detect_liquidity_sweep(df, candidate, "bullish", 5) is None
    assert candidate.is_consumed is True


def test_decision_index_age_window_and_validation():
    df = frame([9.5] * 30, [9.0] * 30)
    candidate = pool(10.0, "high")
    assert ict.detect_liquidity_sweep(df, candidate, "bearish", 29, 2) is None
    with pytest.raises(ValueError):
        ict.detect_liquidity_sweep(df, candidate, "bearish", 29, 1)
    with pytest.raises(ValueError):
        ict.detect_liquidity_sweep(df, candidate, "bearish", True)


def test_max_sweep_age_excludes_old_candidate_even_when_window_is_complete():
    highs = [9.5] * 30
    lows = [9.0] * 30
    closes = [9.2] * 30
    highs[3], closes[3], closes[4], closes[5] = 10.5, 10.0, 9.9, 9.8
    df = frame(highs, lows, closes)
    assert ict.detect_liquidity_sweep(df, pool(), "bearish", 29, 20) is None


def test_sweep_direction_must_match_typed_pool_kind():
    df = frame([9.5] * 6, [9.0] * 6)
    assert ict.detect_liquidity_sweep(
        df, pool(10.0, "low"), "bearish", 5
    ) is None


def test_structural_stop_excludes_swings_confirmed_after_cisd_event():
    df = frame([10.0] * 10, [9.0] * 10)
    event = ict.CISDEvent(index=7, time=df.index[7], direction="bullish",
                          reference_open=9.5, run_start_index=4, run_end_index=6)
    ob = ict.OrderBlock(index=4, time=df.index[4], high=9.8, low=9.2,
                        direction="bullish", cisd_event=event)
    sweep = ict.LiquiditySweep(sweep_index=5, confirmed_index=7,
                               time=df.index[5], pool=pool(9.0, "low"),
                               direction="bullish")
    eligible = swing(5, 6, 8.5, "low")
    future = swing(6, 8, 7.0, "low")
    result = ict.compute_structural_sl(df, [eligible, future], ob, sweep, 0.1)
    assert result == pytest.approx(8.4)


def test_ob_equal_level_trap_ignores_swings_confirmed_after_cisd_event():
    df = frame([10.0] * 10, [9.0] * 10)
    event = ict.CISDEvent(index=5, time=df.index[5], direction="bullish",
                          reference_open=9.5, run_start_index=2, run_end_index=4)
    first = swing(0, 2, 9.0, "low")
    future = swing(1, 7, 9.0, "low")
    ob = ict.identify_order_blocks_from_cisd(df, [event], [], [first, future])[0]
    assert ob.is_trap is False


def test_ob_equal_level_trap_uses_two_swings_confirmed_by_event():
    df = frame([10.0] * 10, [9.0] * 10)
    event = ict.CISDEvent(index=7, time=df.index[7], direction="bullish",
                          reference_open=9.5, run_start_index=2, run_end_index=6)
    first = swing(0, 2, 9.0, "low")
    second = swing(1, 3, 9.0001, "low")
    ob = ict.identify_order_blocks_from_cisd(df, [event], [], [first, second])[0]
    assert ob.is_trap is True


def ts(minutes):
    return pd.Timestamp("2026-01-01T00:00:00Z") + pd.Timedelta(minutes=minutes)


def smt_swing(pivot_minute, confirmed_minute, price, kind):
    return ict.Swing(
        pivot_index=pivot_minute, pivot_time=ts(pivot_minute),
        confirmed_index=confirmed_minute, confirmed_time=ts(confirmed_minute),
        price=price, kind=kind, tier="STH" if kind == "high" else "STL",
    )


def run_smt(primary, reference, direction="bearish", dxy=False, decision=ts(150)):
    return check_smt_divergence(
        "EURUSD", pd.DataFrame(), primary, decision, direction,
        "DXY" if dxy else "GBPUSD", pd.DataFrame(), reference, is_dxy=dxy,
    )


def test_smt_uses_two_most_recent_confirmed_primary_swings_and_pairs_utc_twins():
    primary = [
        smt_swing(0, 1, 1.10, "high"),
        smt_swing(60, 70, 1.11, "high"),
        smt_swing(100, 110, 1.12, "high"),
    ]
    reference = [
        smt_swing(61, 72, 1.20, "high"),
        smt_swing(101, 112, 1.19, "high"),
    ]
    result = run_smt(primary, reference)
    assert result.confirmed is True


def test_smt_rejects_unconfirmed_primary_swing_even_if_pivot_is_inside_window():
    primary = [smt_swing(60, 70, 1.10, "high"), smt_swing(100, 151, 1.12, "high")]
    reference = [smt_swing(61, 72, 1.20, "high")]
    assert run_smt(primary, reference).confirmed is False


def test_smt_requires_two_primary_swings_inclusive_utc_window():
    primary = [smt_swing(-151, -140, 1.10, "high"), smt_swing(100, 110, 1.12, "high")]
    reference = [smt_swing(101, 112, 1.20, "high")]
    assert run_smt(primary, reference).confirmed is False


def test_smt_requires_distinct_reference_swings_and_chronology():
    primary = [smt_swing(60, 70, 1.10, "high"), smt_swing(100, 110, 1.12, "high")]
    only_one = [smt_swing(80, 90, 1.20, "high")]
    assert run_smt(primary, only_one).confirmed is False
    reversed_refs = [smt_swing(80, 90, 1.19, "high"), smt_swing(80, 91, 1.20, "high")]
    assert run_smt(primary, reversed_refs).confirmed is False


def test_smt_dxy_uses_inverse_reference_extreme():
    primary = [smt_swing(60, 70, 1.10, "high"), smt_swing(100, 110, 1.12, "high")]
    dxy = [smt_swing(61, 72, 100.0, "low"), smt_swing(101, 112, 100.2, "low")]
    assert run_smt(primary, dxy, dxy=True).confirmed is True


def test_smt_rejects_reference_confirmation_after_decision_time():
    primary = [smt_swing(60, 70, 1.10, "high"), smt_swing(100, 110, 1.12, "high")]
    reference = [smt_swing(61, 72, 1.20, "high"), smt_swing(101, 151, 1.19, "high")]
    assert run_smt(primary, reference).confirmed is False

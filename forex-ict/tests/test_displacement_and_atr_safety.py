import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ict_engine as ict


def make_true_range_df(true_ranges):
    """Build OHLC bars whose true ranges after bar zero equal the inputs."""
    rows = [{"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}]
    previous_close = 100.0
    for tr in true_ranges:
        rows.append({
            "open": previous_close,
            "high": previous_close + float(tr),
            "low": previous_close,
            "close": previous_close,
        })
    return pd.DataFrame(rows)


def make_structure_df(closes, highs, lows):
    return pd.DataFrame(
        {"open": closes, "high": highs, "low": lows, "close": closes},
        index=pd.RangeIndex(len(closes)),
    )


def make_swing(pivot, confirmed, price, kind, **tiers):
    values = dict(
        pivot_index=pivot,
        pivot_time=pd.Timestamp("2026-01-01") + pd.Timedelta(minutes=pivot),
        confirmed_index=confirmed,
        confirmed_time=pd.Timestamp("2026-01-01") + pd.Timedelta(minutes=confirmed),
        price=price,
        kind=kind,
        tier="STH" if kind == "high" else "STL",
        qualification_source="three_bar",
        confirmed_ith_index=None,
        confirmed_itl_index=None,
        confirmed_lth_index=None,
        confirmed_ltl_index=None,
    )
    values.update(tiers)
    return ict.Swing(**values)


def test_prior_wilder_atr_uses_first_fourteen_true_ranges_and_excludes_evaluation_bar():
    df = make_true_range_df([1.0] * 15)
    # The evaluation candle is deliberately extreme; it must not affect its own benchmark.
    df.loc[15, ["high", "low"]] = [10000.0, -10000.0]

    assert ict.calculate_atr(df, 14, evaluation_index=15) == pytest.approx(1.0)


def test_prior_wilder_atr_is_unavailable_until_fourteen_prior_true_ranges_exist():
    df = make_true_range_df([1.0] * 14)

    assert ict.calculate_atr(df, 14, evaluation_index=14) is None
    assert ict.calculate_atr(df, 14, evaluation_index=15) == pytest.approx(1.0)


def test_prior_wilder_atr_uses_wilder_smoothing_after_initial_sma_seed():
    df = make_true_range_df([1.0] * 14 + [3.0])

    expected = ((1.0 * 13) + 3.0) / 14
    assert ict.calculate_atr(df, 14, evaluation_index=16) == pytest.approx(expected)


def test_prior_wilder_atr_rejects_zero_atr_and_invalid_market_data():
    zero_df = pd.DataFrame({
        "high": [100.0] * 16,
        "low": [100.0] * 16,
        "close": [100.0] * 16,
    })
    assert ict.calculate_atr(zero_df, 14, evaluation_index=15) is None

    invalid_df = make_true_range_df([1.0] * 15)
    invalid_df.loc[4, "high"] = np.nan
    assert ict.calculate_atr(invalid_df, 14, evaluation_index=15) is None


@pytest.mark.parametrize("period,evaluation_index", [(0, 15), (14, -1), (14, 17)])
def test_prior_wilder_atr_rejects_invalid_period_or_evaluation_index(period, evaluation_index):
    df = make_true_range_df([1.0] * 15)
    assert ict.calculate_atr(df, period, evaluation_index) is None


def test_displacement_quality_fails_closed_even_with_valid_atr_and_fvg():
    df = make_true_range_df([1.0] * 15)
    status, reason = ict.check_run_displacement_quality(
        df, 2, 10, "bullish", [], atr=1.0
    )

    assert status is ict.DisplacementStatus.UNAVAILABLE_PENDING
    assert "pending approval" in reason


def test_displacement_quality_fails_closed_for_missing_zero_or_nonfinite_atr():
    df = make_true_range_df([1.0] * 15)
    for atr in (None, 0.0, float("nan"), float("inf"), -1.0):
        status, _ = ict.check_run_displacement_quality(
            df, 2, 10, "bullish", [], atr=atr
        )
        assert status is ict.DisplacementStatus.UNAVAILABLE_PENDING


def test_detected_displacement_leg_carries_pending_quality_status():
    df = make_structure_df(
        closes=[8.5, 9.0, 11.0, 9.0, 9.5, 12.5],
        highs=[9.0, 10.0, 12.0, 10.0, 10.0, 13.0],
        lows=[8.0, 8.0, 9.0, 8.0, 9.0, 10.5],
    )
    origin = make_swing(2, 3, 12.0, "high")
    fvg = ict.FVG(3, 5, 10.5, 10.0, "bullish")

    legs = ict.detect_displacement_legs(df, [origin], [fvg])

    assert len(legs) == 1
    assert legs[0].displacement_status is ict.DisplacementStatus.UNAVAILABLE_PENDING
    assert "ATR" in legs[0].displacement_reason


def test_unavailable_displacement_cannot_be_promoted_to_mss(monkeypatch):
    closes = [8, 8, 8, 8, 8, 8, 8, 8, 10.5, 10.8, 5.8, 5.8]
    highs =  [9, 9, 10, 9, 8, 8, 7, 8, 10.6, 11.0, 6.0, 6.0]
    lows =   [7, 7, 7, 7, 6.5, 6.2, 6.0, 6.4, 8.0, 9.0, 5.5, 5.5]
    df = make_structure_df(closes, highs, lows)

    original_ext_high = make_swing(2, 3, 10, "high", confirmed_lth_index=3)
    first_ltl = make_swing(4, 5, 7, "low", confirmed_itl_index=5, confirmed_ltl_index=5)
    selected_ltl = make_swing(6, 7, 6, "low", confirmed_itl_index=7, confirmed_ltl_index=7)
    reversal_lth = make_swing(8, 10, 12, "high", confirmed_ith_index=9, confirmed_lth_index=10)
    bearish_fvg = ict.FVG(8, 10, 11.0, 9.0, "bearish")

    class Provider:
        called = False

        def claim_mss_catalyst(self, direction, decision_time):
            self.called = True
            return object()

    provider = Provider()
    state = ict.analyze_market_structure(
        df,
        [original_ext_high, first_ltl, selected_ltl, reversal_lth],
        [bearish_fvg],
        htf_pd_provider=provider,
    )

    reversal_event = next(
        event for event in state.events
        if event.scope == "external" and event.direction == "bearish"
    )
    assert reversal_event.kind == "EXTERNAL_CHOCH"
    assert reversal_event.displacement_status is ict.DisplacementStatus.UNAVAILABLE_PENDING
    assert provider.called is False

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ict_engine as ict


def make_df(closes, highs=None, lows=None):
    closes = list(closes)
    n = len(closes)
    highs = list(highs) if highs is not None else [x + 1.0 for x in closes]
    lows = list(lows) if lows is not None else [x - 1.0 for x in closes]
    return pd.DataFrame(
        {"open": closes, "high": highs, "low": lows, "close": closes},
        index=pd.RangeIndex(n),
    )


def swing(pivot, confirmed, price, kind, **tiers):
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


def test_detect_swings_preserves_first_touch_anchor_and_confirmation():
    df = make_df(
        closes=[1, 2, 3, 3, 2, 2, 1],
        highs=[2, 3, 5, 5, 4, 3, 2],
        lows=[0, 1, 2, 2, 1, 1, 0],
    )
    swings = ict.detect_swings(df)
    high = next(s for s in swings if s.kind == "high" and s.price == 5)
    assert high.pivot_index == 2
    assert high.confirmed_index == 4
    assert high.index == high.pivot_index
    assert high.time == high.pivot_time
    assert high.tier == "STH"
    assert high.qualification_source == "three_bar"
    with pytest.raises(AttributeError):
        high.index = 99
    with pytest.raises(AttributeError):
        high.time = pd.Timestamp("2026-01-02")


def test_geometric_ith_requires_strict_adjacent_highs_and_unbroken_close():
    df = make_df([1, 1, 1, 1, 1, 1, 1])
    left = swing(1, 2, 4, "high")
    center = swing(3, 4, 6, "high")
    right = swing(5, 6, 5, "high")
    ict._qualify_geometric_intermediate_tiers(df, [left, center, right], 6)
    assert center.confirmed_ith_index == right.confirmed_index
    assert center.qualification_source == "geometric"


def test_geometric_ith_rejects_equal_neighbor_and_close_through_center():
    df = make_df([1, 1, 1, 7, 1, 1, 1])
    left = swing(1, 2, 4, "high")
    center = swing(3, 4, 6, "high")
    right = swing(5, 6, 6, "high")
    ict._qualify_geometric_intermediate_tiers(df, [left, center, right], 6)
    assert center.confirmed_ith_index is None

    right.price = 5
    df.loc[5, "close"] = 7
    ict._qualify_geometric_intermediate_tiers(df, [left, center, right], 6)
    assert center.confirmed_ith_index is None


def test_geometric_itl_and_ltl_use_adjacent_confirmed_tiers():
    df = make_df([10] * 8)
    left = swing(1, 2, 7, "low")
    center = swing(3, 4, 4, "low")
    right = swing(5, 6, 5, "low")
    ict._qualify_geometric_intermediate_tiers(df, [left, center, right], 6)
    assert center.confirmed_itl_index == 6

    lleft = swing(0, 1, 8, "low", confirmed_itl_index=2)
    lcenter = swing(2, 3, 3, "low", confirmed_itl_index=4)
    lright = swing(4, 5, 6, "low", confirmed_itl_index=6)
    ict._qualify_geometric_long_term_tiers(df, [lleft, lcenter, lright], 6)
    assert lcenter.confirmed_ltl_index == 6


def test_geometric_lth_uses_right_ith_confirmation_and_strict_extreme():
    df = make_df([1] * 8)
    left = swing(0, 1, 4, "high", confirmed_ith_index=2)
    center = swing(2, 3, 7, "high", confirmed_ith_index=4)
    right = swing(4, 5, 6, "high", confirmed_ith_index=6)
    ict._qualify_geometric_long_term_tiers(df, [left, center, right], 6)
    assert center.confirmed_lth_index == right.confirmed_ith_index


def test_tier_confirmation_is_write_once_and_independent_per_tier():
    item = swing(2, 3, 5, "high")
    item.confirmed_ith_index = 4
    with pytest.raises(AttributeError):
        item.confirmed_ith_index = 5
    with pytest.raises(AttributeError):
        item.confirmed_ith_index = 4
    item.confirmed_lth_index = 7
    assert item.confirmed_ith_index == 4
    assert item.confirmed_lth_index == 7


def test_fvg_rebalance_token_is_permanent_and_bool_only():
    fvg = ict.FVG(0, 2, 10.0, 8.0, "bearish")
    assert fvg.rebalance_consumed is False
    fvg.rebalance_consumed = True
    with pytest.raises(AttributeError):
        fvg.rebalance_consumed = False
    with pytest.raises(AttributeError):
        fvg.rebalance_consumed = True
    with pytest.raises(TypeError):
        fvg.rebalance_consumed = 1


def test_fvg_rebalance_mandatorily_promotes_confirmed_rejection_pivot():
    df = make_df(
        closes=[9, 9, 9, 9, 9, 9, 9],
        highs=[10, 10, 10, 9.5, 10, 9.5, 9],
        lows=[8, 8, 8, 8.5, 8.7, 8.5, 8],
    )
    fvg = ict.FVG(0, 2, 10.0, 8.0, "bearish")
    rejection = swing(4, 5, 10, "high")
    ict._apply_fvg_rebalance_promotions(df, [rejection], [fvg], 6)
    assert fvg.rebalance_consumed is True
    assert rejection.confirmed_ith_index == rejection.confirmed_index == 5
    assert rejection.qualification_source == "FVG_REBALANCE"


def test_fvg_rebalance_distal_close_cancels_pending_promotion():
    df = make_df(
        closes=[9, 9, 9, 9, 10.5, 9, 9],
        highs=[10, 10, 10, 9.5, 11, 9.5, 9],
        lows=[8, 8, 8, 8.5, 8.7, 8.5, 8],
    )
    fvg = ict.FVG(0, 2, 10.0, 8.0, "bearish")
    rejection = swing(4, 5, 10, "high")
    ict._apply_fvg_rebalance_promotions(df, [rejection], [fvg], 6)
    assert fvg.rebalance_consumed is True
    assert rejection.confirmed_ith_index is None


def test_c2_equal_price_selects_latest_geometric_anchor_for_both_sides():
    highs = [swing(2, 3, 10, "high"), swing(5, 6, 10, "high")]
    lows = [swing(2, 3, 5, "low"), swing(5, 6, 5, "low")]
    assert ict._select_external_high(highs) is highs[1]
    assert ict._select_external_low(lows) is lows[1]


def test_cold_start_never_promotes_ordinary_swings_to_external_boundaries():
    df = make_df([10] * 8)
    swings = [swing(1, 2, 12, "high"), swing(3, 4, 8, "low")]
    state = ict.analyze_market_structure(df, swings, [])
    assert state.external_high is None
    assert state.external_low is None


def test_external_boundaries_are_lth_ltl_only():
    df = make_df([10] * 8)
    sth = swing(1, 2, 15, "high")
    sth.confirmed_ith_index = 3
    sth.confirmed_lth_index = 4
    ordinary = swing(2, 3, 3, "low")
    ltl = swing(4, 5, 8, "low")
    ltl.confirmed_itl_index = 5
    ltl.confirmed_ltl_index = 6
    state = ict.analyze_market_structure(df, [sth, ordinary, ltl], [])
    assert state.external_high is sth
    assert state.external_low is ltl


def test_external_transition_resets_and_retains_origin_without_duplicate_continuation_event():
    closes = [8, 8, 8, 8, 8, 8, 8, 8, 10.5, 10.8, 5.8, 5.8]
    highs =  [9, 9, 10, 9, 8, 8, 7, 8, 10.6, 11.0, 6.0, 6.0]
    lows =   [7, 7, 7, 7, 6.5, 6.2, 6.0, 6.4, 8.0, 9.0, 5.5, 5.5]
    df = make_df(closes, highs, lows)

    original_ext_high = swing(2, 3, 10, "high", confirmed_lth_index=3)
    first_ltl = swing(4, 5, 7, "low", confirmed_itl_index=5, confirmed_ltl_index=5)
    selected_ltl = swing(6, 7, 6, "low", confirmed_itl_index=7, confirmed_ltl_index=7)
    reversal_lth = swing(8, 10, 12, "high", confirmed_ith_index=9, confirmed_lth_index=10)

    state = ict.analyze_market_structure(
        df, [original_ext_high, first_ltl, selected_ltl, reversal_lth], []
    )

    # Bullish break, one continuation break (no duplicate event), then
    # bearish reversal through the selected opposite LTL.
    assert len([e for e in state.events if e.scope == "external"]) == 2
    assert state.transition_origin_high is None
    assert state.transition_origin_low is selected_ltl
    assert state.external_low is None
    assert state.external_high is reversal_lth


def test_detect_swings_consumes_the_shared_fvg_token():
    df = make_df(
        closes=[9, 9, 9, 9, 9, 9, 9],
        highs=[10, 10, 10, 9.5, 11, 9.5, 9],
        lows=[8, 8, 8, 8.5, 8.7, 8.5, 8],
    )
    fvg = ict.FVG(0, 2, 10.0, 8.0, "bearish")
    swings = ict.detect_swings(df, [fvg])
    rejection = next(s for s in swings if s.kind == "high" and s.pivot_index == 4)
    assert fvg.rebalance_consumed is True
    assert rejection.confirmed_ith_index == 5
    assert rejection.qualification_source == "FVG_REBALANCE"


def test_external_candidate_selection_requires_confirmed_unbroken_higher_tier():
    df = make_df([10, 10, 10, 10, 10, 10, 10, 10, 14, 10])
    valid = swing(2, 3, 16, "high", confirmed_lth_index=4)
    not_yet_lth = swing(3, 4, 20, "high", confirmed_ith_index=5)
    future_confirmation = swing(5, 6, 18, "high", confirmed_lth_index=10)
    broken = swing(6, 7, 12, "high", confirmed_lth_index=7)
    candidates = ict._eligible_external_candidates(
        df, [valid, not_yet_lth, future_confirmation, broken], "high", 0, 8
    )
    assert candidates == [valid]


def test_pending_transition_has_no_timeout_and_keeps_original_origin():
    closes = [8] * 8 + [10.5] + [10.5] * 20
    highs = [9, 9, 10, 9, 8, 8, 7, 8, 10.6] + [10.6] * 20
    lows = [7, 7, 7, 7, 6.5, 6.2, 6, 6.4, 8] + [8] * 20
    df = make_df(closes, highs, lows)
    origin = swing(2, 3, 10, "high", confirmed_lth_index=3)
    candidate = swing(6, 7, 6, "low", confirmed_itl_index=7, confirmed_ltl_index=7)
    state = ict.analyze_market_structure(df, [origin, candidate], [])
    assert state.transition_origin_high is origin
    assert state.external_low is candidate
    assert len([e for e in state.events if e.scope == "external"]) == 1


def test_external_break_rebuilds_internal_pointers_inside_new_range():
    closes = [8, 8, 8, 8, 8, 8, 8, 8, 10.5]
    highs =  [9, 9, 10, 9, 8, 10.55, 7, 8, 10.6]
    lows =   [7, 7, 7, 7, 6.5, 7.5, 6, 6.4, 8]
    df = make_df(closes, highs, lows)
    origin = swing(2, 3, 10, "high", confirmed_lth_index=3)
    first_ltl = swing(4, 5, 7, "low", confirmed_itl_index=5, confirmed_ltl_index=5)
    boundary_ltl = swing(6, 7, 6, "low", confirmed_itl_index=7, confirmed_ltl_index=7)
    internal_high = swing(5, 6, 10.55, "high")
    internal_low = swing(5, 6, 7.5, "low")
    state = ict.analyze_market_structure(
        df, [origin, first_ltl, boundary_ltl, internal_high, internal_low], []
    )
    assert state.transition_origin_high is origin
    assert state.external_low is boundary_ltl
    assert state.internal_high is internal_high
    assert state.internal_low is internal_low
    assert state.external_low.price < state.internal_low.price < state.internal_high.price < highs[-1]
    assert state.internal_low is not state.external_low


def test_transition_completes_when_new_lth_confirms_on_break_candle():
    df = make_df(
        closes=[8, 8, 8, 8, 8, 8, 10.5],
        highs=[9, 9, 10, 8, 12, 11, 11],
        lows=[7, 7, 7, 6, 7, 8, 9],
    )
    old_high = swing(2, 3, 10, "high", confirmed_lth_index=3)
    opposite_low = swing(3, 4, 6, "low", confirmed_itl_index=4, confirmed_ltl_index=4)
    new_high = swing(4, 6, 12, "high", confirmed_ith_index=5, confirmed_lth_index=6)
    state = ict.analyze_market_structure(df, [old_high, opposite_low, new_high], [])
    assert state.transition_origin_high is None
    assert state.external_high is new_high
    assert state.external_low is opposite_low
    assert len([e for e in state.events if e.scope == "external"]) == 1


def test_external_transition_does_not_fallback_when_interval_has_no_eligible_ltl():
    df = make_df(
        closes=[8, 8, 8, 8, 8, 8, 10.5],
        highs=[9, 9, 10, 9, 9, 9, 11],
        lows=[7, 7, 7, 6, 6.5, 6.5, 8],
    )
    origin = swing(2, 3, 10, "high", confirmed_lth_index=3)
    old_ltl_outside_interval = swing(
        1, 2, 4, "low", confirmed_itl_index=2, confirmed_ltl_index=2
    )
    ordinary_internal_low = swing(4, 5, 6, "low")
    state = ict.analyze_market_structure(
        df, [origin, old_ltl_outside_interval, ordinary_internal_low], []
    )
    assert state.transition_origin_high is origin
    assert state.external_low is None
    assert state.internal_low is None

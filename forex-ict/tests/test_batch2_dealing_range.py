import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ict_engine as ict
import fractal_engine


def make_df(closes, highs=None, lows=None):
    closes = list(closes)
    n = len(closes)
    highs = list(highs) if highs is not None else [x + 1.0 for x in closes]
    lows = list(lows) if lows is not None else [x - 1.0 for x in closes]
    return pd.DataFrame(
        {"open": closes, "high": highs, "low": lows, "close": closes},
        index=pd.RangeIndex(n),
    )


def make_swing(pivot=1, confirmed=2, price=10.0, kind="high"):
    return ict.Swing(
        pivot_index=pivot,
        pivot_time=pd.Timestamp("2026-01-01") + pd.Timedelta(minutes=pivot),
        confirmed_index=confirmed,
        confirmed_time=pd.Timestamp("2026-01-01") + pd.Timedelta(minutes=confirmed),
        price=price,
        kind=kind,
        tier="STH" if kind == "high" else "STL",
    )


def make_leg(
    direction="bullish",
    confirmed=5,
    start=2,
    end=7,
    start_price=10.0,
    end_price=12.0,
):
    origin = make_swing(
        pivot=start,
        confirmed=max(0, start + 1),
        price=start_price,
        kind="high" if direction == "bullish" else "low",
    )
    return ict.DisplacementLeg(
        start_index=start,
        end_index=confirmed,
        direction=direction,
        origin_swing=origin,
        extreme_price=end_price,
        confirmed_index=confirmed,
        start_pivot_index=start,
        end_pivot_index=end,
        start_price=start_price,
        end_price=end_price,
    )


def test_displacement_leg_schema_exposes_causal_endpoints_and_magnitude():
    leg = make_leg(direction="bearish", confirmed=9, start=3, end=7,
                   start_price=1.25, end_price=1.20)
    assert leg.confirmed_index == 9
    assert leg.start_pivot_index == 3
    assert leg.end_pivot_index == 7
    assert leg.start_price == 1.25
    assert leg.end_price == 1.20
    assert leg.magnitude == pytest.approx(0.05)


def test_displacement_detection_waits_for_origin_confirmation_and_fvg_completion():
    df = make_df(
        closes=[9, 9, 9, 9, 11, 9, 9, 9],
        highs=[10, 10, 12, 10, 13, 10, 10, 10],
        lows=[8, 8, 8, 8, 8, 8, 8, 8],
    )
    origin = make_swing(pivot=1, confirmed=3, price=10, kind="high")
    fvg = ict.FVG(start_index=2, end_index=4, top=11, bottom=10.5,
                  direction="bullish")
    legs = ict.detect_displacement_legs(df, [origin], [fvg])
    assert len(legs) == 1
    assert legs[0].confirmed_index == 4
    assert legs[0].start_pivot_index == 1
    assert legs[0].end_pivot_index == 4
    assert legs[0].magnitude == pytest.approx(3.0)


def test_displacement_detection_rejects_fvg_not_complete_at_break():
    df = make_df(
        closes=[9, 9, 11, 9, 11, 9, 9, 9],
        highs=[10, 10, 12, 10, 13, 10, 10, 10],
        lows=[8, 8, 8, 8, 8, 8, 8, 8],
    )
    origin = make_swing(pivot=1, confirmed=3, price=10, kind="high")
    future_fvg = ict.FVG(start_index=2, end_index=5, top=11, bottom=10.5,
                         direction="bullish")
    assert ict.detect_displacement_legs(df, [origin], [future_fvg]) == []


def test_mixed_direction_legs_are_selected_by_confirmation_chronology_not_append_order():
    bullish = make_leg("bullish", confirmed=8, start=2, end=6,
                       start_price=10, end_price=14)
    bearish = make_leg("bearish", confirmed=10, start=3, end=9,
                       start_price=14, end_price=8)
    later_bullish = make_leg("bullish", confirmed=9, start=4, end=8,
                             start_price=8, end_price=11)
    result = ict.build_dealing_range(
        [bullish, bearish, later_bullish],
        external_trend="bullish",
        decision_index=10,
    )
    assert result.formed_by is bearish
    assert result.high == 14
    assert result.low == 8


def test_decision_index_excludes_unconfirmed_future_legs():
    old = make_leg("bearish", confirmed=5, start=1, end=4,
                   start_price=12, end_price=9)
    future = make_leg("bullish", confirmed=10, start=3, end=9,
                      start_price=9, end_price=15)
    result = ict.build_dealing_range(
        [old, future], external_trend=None, decision_index=8
    )
    assert result.formed_by is old
    assert ict.build_dealing_range(
        [future], external_trend=None, decision_index=8
    ) is None


def test_five_tuple_prefers_later_confirmation_then_end_anchor():
    early = make_leg("bullish", confirmed=5, start=2, end=7)
    later = make_leg("bearish", confirmed=6, start=1, end=1,
                     start_price=10, end_price=11)
    assert ict.build_dealing_range(
        [later, early], external_trend=None, decision_index=10
    ).formed_by is later

    lower_end = make_leg("bullish", confirmed=6, start=2, end=7)
    higher_end = make_leg("bearish", confirmed=6, start=1, end=8,
                          start_price=10, end_price=11)
    assert ict.build_dealing_range(
        [lower_end, higher_end], external_trend=None, decision_index=10
    ).formed_by is higher_end


def test_five_tuple_uses_magnitude_then_start_anchor():
    smaller = make_leg("bullish", confirmed=6, start=2, end=8,
                       start_price=10, end_price=11)
    larger = make_leg("bearish", confirmed=6, start=1, end=8,
                      start_price=10, end_price=13)
    assert ict.build_dealing_range(
        [larger, smaller], external_trend=None, decision_index=10
    ).formed_by is larger

    earlier_start = make_leg("bearish", confirmed=6, start=2, end=8,
                             start_price=10, end_price=12)
    later_start = make_leg("bullish", confirmed=6, start=3, end=8,
                           start_price=10, end_price=12)
    assert ict.build_dealing_range(
        [earlier_start, later_start], external_trend=None, decision_index=10
    ).formed_by is later_start


def test_direction_rank_matches_external_trend_and_defaults_bullish():
    bull = make_leg("bullish", confirmed=6, start=2, end=8,
                    start_price=10, end_price=12)
    bear = make_leg("bearish", confirmed=6, start=2, end=8,
                    start_price=10, end_price=12)
    assert ict.build_dealing_range(
        [bull, bear], external_trend="bearish", decision_index=10
    ).formed_by is bear
    assert ict.build_dealing_range(
        [bear, bull], external_trend=None, decision_index=10
    ).formed_by is bull


def test_empty_or_future_only_leg_set_returns_none():
    assert ict.build_dealing_range(
        [], external_trend=None, decision_index=0
    ) is None
    future = make_leg(confirmed=5)
    assert ict.build_dealing_range(
        [future], external_trend=None, decision_index=4
    ) is None


@pytest.mark.parametrize("decision_index", [-1, 1.5, True, None])
def test_decision_index_must_be_a_nonnegative_integer(decision_index):
    with pytest.raises(ValueError):
        ict.build_dealing_range(
            [], external_trend=None, decision_index=decision_index
        )


def test_analyze_timeframe_runs_structure_before_range_and_has_no_leg_bias_fallback(monkeypatch):
    df = make_df([10] * 5)
    events = []
    bearish_leg = make_leg("bearish", confirmed=3, start=1, end=2,
                           start_price=10, end_price=8)

    monkeypatch.setattr(ict, "detect_fvgs", lambda frame: [])
    monkeypatch.setattr(ict, "detect_swings", lambda frame, fvgs: [])
    monkeypatch.setattr(ict, "mark_filled_fvgs", lambda fvgs, frame: None)
    monkeypatch.setattr(
        ict, "build_htf_pd_array_provider",
        lambda timeframes: SimpleNamespace(),
    )

    def structure(frame, swings, fvgs, **kwargs):
        events.append("structure")
        return SimpleNamespace(external_trend=None)

    def legs(frame, swings, fvgs):
        events.append("legs")
        return [bearish_leg]

    def dealing(found, *, external_trend, decision_index):
        events.append("range")
        assert external_trend is None
        assert decision_index == len(df) - 1
        return None

    monkeypatch.setattr(ict, "analyze_market_structure", structure)
    monkeypatch.setattr(ict, "detect_displacement_legs", legs)
    monkeypatch.setattr(ict, "build_dealing_range", dealing)

    result = fractal_engine.analyze_timeframe(df)
    assert events == ["structure", "legs", "range"]
    assert result.bias is None
    assert result.dealing_range is None


def test_h4_uses_its_own_structure_trend_and_m15_runs_structure_before_range(monkeypatch):
    h4_df = make_df([5] * 4, highs=[6] * 4, lows=[4] * 4)
    m15_df = make_df([5] * 5, highs=[6] * 5, lows=[4] * 5)
    empty_df = make_df([5] * 4, highs=[6] * 4, lows=[4] * 4)
    h4_fvg = ict.FVG(0, 2, 5.5, 4.5, "bullish")
    events = []
    structure_trends = {id(h4_df): "bearish", id(m15_df): "bullish"}

    monkeypatch.setattr(fractal_engine, "is_in_killzone",
                        lambda timestamp, config: (False, ""))
    monkeypatch.setattr(ict, "detect_fvgs", lambda frame: [h4_fvg] if frame is h4_df else [])
    monkeypatch.setattr(ict, "detect_swings", lambda frame, fvgs: [])
    monkeypatch.setattr(ict, "mark_filled_fvgs", lambda fvgs, frame: None)
    monkeypatch.setattr(
        ict, "build_htf_pd_array_provider",
        lambda timeframes: SimpleNamespace(),
    )

    def structure(frame, swings, fvgs, **kwargs):
        events.append(("structure", frame))
        return SimpleNamespace(external_trend=structure_trends.get(id(frame)))

    def detect_legs(frame, swings, fvgs):
        events.append(("legs", frame))
        return []

    def build_range(legs, *, external_trend, decision_index):
        h4_already_built = any(
            e[0] == "range" and e[1] is h4_df for e in events
        )
        frame = m15_df if h4_already_built else h4_df
        events.append(("range", frame, external_trend, decision_index))
        if frame is h4_df:
            return SimpleNamespace(high=10.0, low=0.0)
        return None

    monkeypatch.setattr(ict, "analyze_market_structure", structure)
    monkeypatch.setattr(ict, "detect_displacement_legs", detect_legs)
    monkeypatch.setattr(ict, "build_dealing_range", build_range)
    h4_array = SimpleNamespace(
        array_type="fvg", direction="bullish", top=5.5, bottom=4.5,
        interaction_index=1, rejection_confirmed_index=2,
        rejection_confirmed_time=h4_df.index[2],
    )
    monkeypatch.setattr(
        fractal_engine, "select_relevant_htf_array",
        lambda *args, **kwargs: h4_array,
    )
    monkeypatch.setattr(ict, "find_nearest_liquidity_level", lambda *args, **kwargs: 1.0)
    monkeypatch.setattr(ict, "detect_liquidity_sweep", lambda *args, **kwargs: None)

    result = fractal_engine.fractal_descend(
        symbol="EURUSD",
        daily_df=empty_df,
        h4_df=h4_df,
        m15_df=m15_df,
        daily_bias="bullish",
        other_symbol="GBPUSD",
        other_h4_df=empty_df,
        dxy_h4_df=empty_df,
        require_killzone=False,
    )

    h4_range_call = next(e for e in events if isinstance(e, tuple) and e[0] == "range" and e[1] is h4_df)
    m15_range_call = next(e for e in events if isinstance(e, tuple) and e[0] == "range" and e[1] is m15_df)
    assert h4_range_call[2:] == ("bearish", len(h4_df) - 1)
    assert m15_range_call[2:] == ("bullish", len(m15_df) - 1)
    h4_structure_i = next(i for i, e in enumerate(events)
                          if e[0] == "structure" and e[1] is h4_df)
    h4_legs_i = next(i for i, e in enumerate(events)
                     if e[0] == "legs" and e[1] is h4_df)
    h4_range_i = next(i for i, e in enumerate(events)
                      if e[0] == "range" and e[1] is h4_df)
    m15_structure_i = next(i for i, e in enumerate(events)
                           if e[0] == "structure" and e[1] is m15_df)
    m15_legs_i = next(i for i, e in enumerate(events)
                      if e[0] == "legs" and e[1] is m15_df)
    m15_range_i = next(i for i, e in enumerate(events)
                       if e[0] == "range" and e[1] is m15_df)
    assert h4_structure_i < h4_legs_i < h4_range_i
    assert m15_structure_i < m15_legs_i < m15_range_i
    assert not result.valid


def test_break_before_origin_confirmation_cannot_be_requalified_later():
    df = make_df(
        closes=[9, 9, 11, 9, 11, 9, 9, 9],
        highs=[10, 10, 12, 10, 13, 10, 10, 10],
        lows=[8, 8, 8, 8, 8, 8, 8, 8],
    )
    origin = make_swing(pivot=1, confirmed=3, price=10, kind="high")
    fvg = ict.FVG(start_index=2, end_index=4, top=11, bottom=10.5,
                  direction="bullish")
    assert ict.detect_displacement_legs(df, [origin], [fvg]) == []


def test_bearish_displacement_detection_uses_confirmed_origin_and_low_extreme():
    df = make_df(
        closes=[11, 11, 11, 11, 9, 11, 11, 11],
        highs=[12, 12, 12, 12, 10, 12, 12, 12],
        lows=[10, 10, 10, 10, 7, 10, 10, 10],
    )
    origin = make_swing(pivot=1, confirmed=3, price=10, kind="low")
    fvg = ict.FVG(start_index=2, end_index=4, top=9.5, bottom=9.0,
                  direction="bearish")
    legs = ict.detect_displacement_legs(df, [origin], [fvg])
    assert len(legs) == 1
    assert legs[0].direction == "bearish"
    assert legs[0].confirmed_index == 4
    assert legs[0].end_pivot_index == 4
    assert legs[0].end_price == 7
    assert legs[0].magnitude == pytest.approx(3.0)

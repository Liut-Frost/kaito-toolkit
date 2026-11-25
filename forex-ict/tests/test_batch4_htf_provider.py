import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ict_engine as ict


def bars(opens, highs, lows, closes):
    idx = pd.date_range("2026-11-01", periods=len(opens), freq="4h", tz="UTC")
    return pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes},
        index=idx,
    )


def make_array(direction="bearish", formed_index=0):
    fvg = ict.FVG(
        start_index=0, end_index=formed_index, top=10.0, bottom=9.0,
        direction=direction,
    )
    return ict.HTFPDArray.from_fvg(fvg, "4h", pd.Timestamp("2026-11-01", tz="UTC"))


def test_bearish_path1_rejection_confirms_on_interaction_candle():
    df = bars(
        [9.5, 9.8, 9.6], [10.0, 10.2, 9.9], [9.0, 9.2, 9.1],
        [9.5, 9.4, 9.3],
    )
    array = make_array("bearish")
    array.update(df, 2)
    assert array.has_interacted
    assert array.interaction_index == 1
    assert array.has_rejected and array.is_mitigated
    assert array.rejection_confirmed_index == 1


def test_bullish_path1_rejection_confirms_on_interaction_candle():
    df = bars(
        [9.5, 9.2, 9.4], [10.0, 10.2, 10.1], [9.0, 9.1, 9.2],
        [9.5, 9.6, 9.7],
    )
    array = make_array("bullish")
    array.update(df, 2)
    assert array.has_rejected
    assert array.rejection_confirmed_index == 1


def test_bearish_path2_rejection_confirms_only_on_t_plus_1():
    df = bars(
        [9.5, 10.1, 9.9], [10.0, 10.2, 10.0], [9.0, 9.4, 9.3],
        [9.5, 9.8, 9.6],
    )
    array = make_array("bearish")
    array.update(df, 2)
    assert array.has_interacted
    assert array.has_rejected and array.is_mitigated
    assert array.rejection_confirmed_index == 2


def test_bullish_path2_rejection_confirms_only_on_t_plus_1():
    df = bars(
        [9.5, 9.1, 9.3], [10.0, 9.7, 9.8], [9.0, 8.9, 9.1],
        [9.5, 9.3, 9.6],
    )
    array = make_array("bullish")
    array.update(df, 2)
    assert array.has_rejected
    assert array.rejection_confirmed_index == 2


@pytest.mark.parametrize(
    "direction,close",
    [("bearish", 10.1), ("bullish", 8.9)],
)
def test_distal_invalidation_takes_priority_over_path1(direction, close):
    df = bars(
        [9.5, 9.8], [10.0, 10.2], [9.0, 8.8], [9.5, close],
    )
    array = make_array(direction)
    array.update(df, 1)
    assert array.has_interacted
    assert array.invalidated and not array.has_rejected
    assert array.invalidation_index == 1


def test_distal_invalidation_on_t_plus_1_takes_priority_over_path2():
    df = bars(
        [9.5, 10.1, 10.0], [10.0, 10.2, 10.5], [9.0, 9.4, 9.3],
        [9.5, 9.8, 10.1],
    )
    array = make_array("bearish")
    array.update(df, 2)
    assert array.invalidated
    assert not array.has_rejected
    assert array.invalidation_index == 2


def test_non_rejected_interaction_expires_after_t_plus_1_without_mitigation():
    df = bars(
        [9.5, 9.8, 9.8], [10.0, 10.2, 10.2], [9.0, 9.4, 9.4],
        [9.5, 9.8, 9.8],
    )
    array = make_array("bearish")
    array.update(df, 2)
    assert array.has_interacted
    assert array.interaction_expired
    assert not array.has_rejected
    assert not array.is_mitigated


def test_provider_preserves_historical_rejection_as_of_time_before_later_invalidation():
    df = bars(
        [9.5, 9.8, 9.6, 9.7], [10.0, 10.2, 9.9, 10.5],
        [9.0, 9.2, 9.1, 9.2], [9.5, 9.4, 9.3, 10.2],
    )
    array = make_array("bearish")
    provider = ict.HTFPDArrayProvider([array])
    provider.update_timeframe("4h", df, 3)
    assert array.has_rejected and array.rejection_confirmed_index == 1
    assert array.invalidation_index == 3
    assert len(provider.confirmed_mss_catalysts("bearish", df.index[2])) == 1
    assert provider.confirmed_mss_catalysts("bearish", df.index[3]) == []


def make_swing(pivot, confirmed, price, kind):
    return ict.Swing(
        pivot_index=pivot,
        pivot_time=pd.Timestamp("2026-11-01", tz="UTC") + pd.Timedelta(hours=4 * pivot),
        confirmed_index=confirmed,
        confirmed_time=pd.Timestamp("2026-11-01", tz="UTC") + pd.Timedelta(hours=4 * confirmed),
        price=price,
        kind=kind,
        tier="STH" if kind == "high" else "STL",
    )


def breaker_fixture(add_intervening=False):
    opens = [9.5] * 11
    highs = [10.0] * 11
    lows = [9.0] * 11
    closes = [9.5] * 11
    # A confirmed sell-side pool is swept before the OB candle.
    opens[4], highs[4], lows[4], closes[4] = 9.0, 9.8, 8.5, 9.1
    # The bearish CISD run begins at the bullish OB candle.
    opens[5], closes[5] = 9.4, 9.3
    opens[6], closes[6] = 9.3, 9.2
    opens[7], closes[7] = 9.2, 9.1
    # Bullish CISD confirmation, then distal-edge inversion.
    opens[8], closes[8] = 9.1, 9.6
    opens[9], closes[9] = 9.0, 8.8
    df = bars(opens, highs, lows, closes)
    event = ict.CISDEvent(
        index=8, time=df.index[8], direction="bullish",
        reference_open=9.4, run_start_index=5, run_end_index=7,
    )
    ob = ict.OrderBlock(
        index=5, time=df.index[5], high=10.0, low=9.0,
        direction="bullish", cisd_event=event,
    )
    swings = [
        make_swing(2, 3, 10.5, "high"),  # prior opposing swing
        make_swing(3, 3, 9.0, "low"),    # swept sell-side pool
        make_swing(6, 8, 8.8, "low"),    # CISD-run origin swing
    ]
    if add_intervening:
        swings.append(make_swing(5, 6, 8.9, "low"))
    return df, ob, swings


def test_cisd_run_origin_swing_and_same_leg_sweep_classify_breaker_without_displacement_leg():
    df, ob, swings = breaker_fixture()
    assert ob.confirmed_index == ob.cisd_event.index == 8
    assert ob.candle_index == ob.index == 5
    breakers, mitigations = ict.classify_order_block_inversions(df, [ob], swings)
    assert len(breakers) == 1
    assert breakers[0].origin_swing.pivot_index == 6
    assert breakers[0].sweep.sweep_index == 4
    assert breakers[0].inversion_index == 9
    assert mitigations == []


def test_intervening_same_side_swing_downgrades_inversion_to_mitigation_block():
    df, ob, swings = breaker_fixture(add_intervening=True)
    breakers, mitigations = ict.classify_order_block_inversions(df, [ob], swings)
    assert breakers == []
    assert len(mitigations) == 1
    assert mitigations[0].inversion_index == 9


def test_htf_provider_registers_all_four_typed_array_categories():
    fvg = ict.FVG(0, 2, 10.0, 9.0, "bullish")
    event = ict.CISDEvent(
        index=4, time=pd.Timestamp("2026-11-01", tz="UTC"),
        direction="bullish", reference_open=9.5,
        run_start_index=2, run_end_index=3,
    )
    ob = ict.OrderBlock(
        index=2, time=event.time, high=10.0, low=9.0,
        direction="bullish", cisd_event=event,
    )
    sweep = ict.LiquiditySweep(
        sweep_index=1, confirmed_index=3, time=event.time,
        pool=ict.LiquidityPool("pool", 9.0, "low", 0), direction="bullish",
    )
    bb = ict.BreakerBlock(ob, 5, make_swing(3, 4, 8.8, "low"), sweep)
    mb = ict.MitigationBlock(ob, 6)
    provider = ict.HTFPDArrayProvider()
    provider.add(ict.HTFPDArray.from_fvg(fvg, "4h", event.time))
    provider.add(ict.HTFPDArray.from_order_block(ob, "4h", event.time))
    provider.add(ict.HTFPDArray.from_breaker(bb, "4h", event.time))
    provider.add(ict.HTFPDArray.from_mitigation(mb, "4h", event.time))
    assert {a.array_type for a in provider.arrays} == {
        "fvg", "order_block", "breaker_block", "mitigation_block"
    }


def test_fvg_rebalance_token_remains_permanently_single_use():
    fvg = ict.FVG(0, 2, 10.0, 9.0, "bullish")
    fvg.rebalance_consumed = True
    with pytest.raises(AttributeError):
        fvg.rebalance_consumed = False


def test_provider_builder_preserves_consumed_fvg_rebalance_token():
    df = bars(
        [9.5, 9.6, 9.7], [10.0, 10.1, 10.2], [9.0, 9.1, 9.2],
        [9.5, 9.6, 9.7],
    )
    fvg = ict.FVG(0, 0, 10.0, 9.0, "bullish", rebalance_consumed=True)
    provider = ict.build_htf_pd_array_provider({"4h": (df, [fvg])})
    assert any(array.array_type == "fvg" for array in provider.arrays)
    assert fvg.rebalance_consumed is True
    with pytest.raises(AttributeError):
        fvg.rebalance_consumed = False


def test_provider_strategy_poi_is_time_bounded_by_formation_and_invalidation():
    df = bars(
        [9.5, 9.8, 9.6, 9.7], [10.0, 10.2, 9.9, 10.5],
        [9.0, 9.2, 9.1, 9.2], [9.5, 9.4, 9.3, 10.2],
    )
    array = make_array("bearish")
    provider = ict.HTFPDArrayProvider([array])
    provider.update_timeframe("4h", df, 3)
    assert array in provider.strategy_pois("bearish", df.index[2])
    assert array not in provider.strategy_pois("bearish", df.index[3])


def test_provider_ob_validation_requires_confirmed_rejection_and_same_direction():
    df = bars(
        [9.5, 9.2, 9.4], [10.0, 10.2, 9.9], [9.0, 9.2, 9.1],
        [9.5, 9.6, 9.7],
    )
    array = make_array("bullish")
    provider = ict.HTFPDArrayProvider([array])
    provider.update_timeframe("4h", df, 2)
    event = ict.CISDEvent(
        index=2, time=df.index[2], direction="bullish",
        reference_open=9.8, run_start_index=1, run_end_index=1,
    )
    ob = ict.OrderBlock(
        index=1, time=df.index[1], high=10.1, low=9.2,
        direction="bullish", cisd_event=event,
    )
    assert provider.supports_order_block(ob, df.index[2])
    assert not provider.supports_order_block(ob, df.index[0])
    bearish_ob = ict.OrderBlock(
        index=1, time=df.index[1], high=10.1, low=9.2,
        direction="bearish", cisd_event=event,
    )
    assert not provider.supports_order_block(bearish_ob, df.index[2])


def test_mss_rejection_catalyst_token_can_be_claimed_only_once():
    df = bars(
        [9.5, 9.8, 9.6], [10.0, 10.2, 9.9], [9.0, 9.2, 9.1],
        [9.5, 9.4, 9.3],
    )
    array = make_array("bearish")
    provider = ict.HTFPDArrayProvider([array])
    provider.update_timeframe("4h", df, 2)
    first = provider.claim_mss_catalyst("bearish", df.index[2])
    assert first is array
    assert array.is_mitigated is True
    assert array.mss_catalyst_used is True
    assert provider.claim_mss_catalyst("bearish", df.index[2]) is None
    assert provider.confirmed_mss_catalysts("bearish", df.index[2]) == []
    # Strategy consumers still observe the historical rejection; only MSS
    # token reuse is blocked by mss_catalyst_used.
    assert provider.rejected_arrays("bearish", df.index[2]) == [array]
    with pytest.raises(AttributeError):
        array.mss_catalyst_used = False


@pytest.mark.parametrize(
    "direction,opens,highs,lows,closes",
    [
        ("bearish", [9.5, 10.2], [10.0, 10.6], [9.0, 10.1], [9.5, 10.2]),
        ("bullish", [9.5, 8.8], [10.0, 8.9], [9.0, 8.4], [9.5, 8.8]),
    ],
)
def test_universal_distal_invalidation_applies_without_zone_overlap(
    direction, opens, highs, lows, closes
):
    df = bars(opens, highs, lows, closes)
    array = make_array(direction)
    array.update(df, 1)
    assert not array.has_interacted
    assert array.invalidated and not array.valid
    assert array.invalidation_index == 1


def test_cisd_order_block_does_not_use_fvg_that_completes_after_confirmation():
    df = bars(
        [9.5, 9.4, 9.3, 9.2, 9.1, 9.0],
        [10.0, 9.9, 9.8, 9.7, 9.6, 9.5],
        [9.0, 8.9, 8.8, 8.7, 8.6, 8.5],
        [9.5, 9.3, 9.2, 9.1, 9.0, 9.4],
    )
    event = ict.CISDEvent(
        index=4, time=df.index[4], direction="bullish",
        reference_open=9.4, run_start_index=1, run_end_index=3,
    )
    future_fvg = ict.FVG(
        start_index=3, end_index=5, top=9.7, bottom=9.5,
        direction="bullish",
    )
    blocks = ict.identify_order_blocks_from_cisd(df, [event], [future_fvg])
    assert len(blocks) == 1
    assert blocks[0].fvg is None
    assert blocks[0].fvg_checked is True

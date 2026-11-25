import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import ict_engine as ict


def fixture():
    index = pd.date_range("2026-01-01 00:00", periods=10, freq="15min", tz="UTC")
    df = pd.DataFrame(
        {
            "open":  [8, 8, 8, 8, 8, 7, 8, 9, 10, 10],
            "high":  [9, 9, 10, 9, 9, 8, 9, 10, 12, 11],
            "low":   [7, 7, 7, 7, 6, 5, 7, 8, 9, 9],
            "close": [8, 8, 8, 8, 8, 7, 8, 9, 11, 10],
        },
        index=index,
    )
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
    sweep = ict.LiquiditySweep(
        sweep_index=5, confirmed_index=7, time=index[5],
        pool=ict.LiquidityPool("sellside-1", 6.0, "low", 4),
        direction="bullish",
    )
    return df, broken, origin, sweep


def force_qualified(monkeypatch):
    monkeypatch.setattr(
        ict, "check_run_displacement_quality",
        lambda *args, **kwargs: (
            ict.DisplacementStatus.QUALIFIED, "test qualification"
        ),
    )


def test_sweep_only_mss_does_not_require_local_fvg_and_records_origin(monkeypatch):
    df, broken, origin, sweep = fixture()
    force_qualified(monkeypatch)

    state = ict.analyze_market_structure(
        df, [broken, origin], [], sweeps=[sweep]
    )

    event = next(e for e in state.events if e.scope == "external")
    assert event.kind == "EXTERNAL_MSS"
    assert event.fvg is None
    assert event.structural_origin is origin
    assert event.liquidity_sweep is sweep
    assert event.htf_pd_array is None
    assert event.catalyst_ref is sweep
    assert state.external_trend == "bullish"


def test_htf_rejection_uses_utc_timestamp_not_cross_timeframe_index(monkeypatch):
    df, broken, origin, sweep = fixture()
    force_qualified(monkeypatch)

    # The HTF index is deliberately unrelated to the M15 index. The timestamp
    # is the authority and is represented in a non-UTC timezone.
    rejection_local = df.index[7].tz_convert("Europe/Athens")
    array = ict.HTFPDArray(
        array_type="fvg", timeframe="4h", direction="bullish",
        top=10.0, bottom=9.0, proximal_edge=10.0, distal_edge=9.0,
        ce_50=9.5, formed_index=0, formed_time=df.index[0],
        has_rejected=True, is_mitigated=True,
        rejection_confirmed_index=1,
        rejection_confirmed_time=rejection_local,
        invalidated=True, valid=False,
        invalidation_index=3, invalidation_time=df.index[9],
    )
    provider = ict.HTFPDArrayProvider([array])

    state = ict.analyze_market_structure(
        df, [broken, origin], [], htf_pd_provider=provider, sweeps=[sweep]
    )

    event = next(e for e in state.events if e.scope == "external")
    assert event.kind == "EXTERNAL_MSS"
    assert event.liquidity_sweep is sweep
    assert event.htf_pd_array is array
    assert event.catalyst_ref is array
    assert array.mss_catalyst_used is True


def test_htf_rejection_outside_lookback_is_not_eligible(monkeypatch):
    df, broken, origin, _ = fixture()
    force_qualified(monkeypatch)
    array = ict.HTFPDArray(
        array_type="fvg", timeframe="daily", direction="bullish",
        top=10.0, bottom=9.0, proximal_edge=10.0, distal_edge=9.0,
        ce_50=9.5, formed_index=0, formed_time=df.index[0],
        has_rejected=True, is_mitigated=True,
        rejection_confirmed_index=1,
        rejection_confirmed_time=df.index[1],
    )
    provider = ict.HTFPDArrayProvider([array])

    state = ict.analyze_market_structure(
        df, [broken, origin], [], htf_pd_provider=provider,
        max_catalyst_lookback=2,
    )

    event = next(e for e in state.events if e.scope == "external")
    assert event.kind == "EXTERNAL_CHOCH"
    assert array.mss_catalyst_used is False


def test_pending_displacement_never_claims_htf_token(monkeypatch):
    df, broken, origin, _ = fixture()
    array = ict.HTFPDArray(
        array_type="order_block", timeframe="4h", direction="bullish",
        top=10.0, bottom=9.0, proximal_edge=10.0, distal_edge=9.0,
        ce_50=9.5, formed_index=0, formed_time=df.index[0],
        has_rejected=True, is_mitigated=True,
        rejection_confirmed_index=1,
        rejection_confirmed_time=df.index[7],
    )
    provider = ict.HTFPDArrayProvider([array])
    monkeypatch.setattr(
        ict, "check_run_displacement_quality",
        lambda *args, **kwargs: (
            ict.DisplacementStatus.UNAVAILABLE_PENDING, "thresholds pending"
        ),
    )

    state = ict.analyze_market_structure(
        df, [broken, origin], [], htf_pd_provider=provider
    )

    event = next(e for e in state.events if e.scope == "external")
    assert event.kind == "EXTERNAL_CHOCH"
    assert event.displacement_status is ict.DisplacementStatus.UNAVAILABLE_PENDING
    assert array.mss_catalyst_used is False


def test_sweep_outside_bounded_window_does_not_qualify(monkeypatch):
    df, broken, origin, sweep = fixture()
    force_qualified(monkeypatch)

    state = ict.analyze_market_structure(
        df, [broken, origin], [], sweeps=[sweep],
        max_catalyst_lookback=2,
    )

    event = next(e for e in state.events if e.scope == "external")
    assert event.kind == "EXTERNAL_CHOCH"
    assert event.liquidity_sweep is None


@pytest.mark.parametrize("lookback", [0, -1, True, 1.5])
def test_catalyst_lookback_rejects_invalid_values(lookback):
    df, broken, origin, _ = fixture()
    with pytest.raises(ValueError):
        ict.analyze_market_structure(
            df, [broken, origin], [], max_catalyst_lookback=lookback
        )


def test_optional_sweep_argument_preserves_existing_callers():
    df, broken, origin, _ = fixture()
    state = ict.analyze_market_structure(df, [broken, origin], [])
    event = next(e for e in state.events if e.scope == "external")
    assert event.kind == "EXTERNAL_CHOCH"


def test_sweep_fallback_preserves_observed_htf_confluence_when_claim_fails(monkeypatch):
    df, broken, origin, sweep = fixture()
    force_qualified(monkeypatch)
    array = ict.HTFPDArray(
        array_type="fvg", timeframe="4h", direction="bullish",
        top=10.0, bottom=9.0, proximal_edge=10.0, distal_edge=9.0,
        ce_50=9.5, formed_index=0, formed_time=df.index[0],
        has_rejected=True, is_mitigated=True,
        rejection_confirmed_index=1, rejection_confirmed_time=df.index[7],
    )
    provider = ict.HTFPDArrayProvider([array])
    monkeypatch.setattr(provider, "claim_mss_catalyst", lambda *args: None)

    state = ict.analyze_market_structure(
        df, [broken, origin], [], htf_pd_provider=provider, sweeps=[sweep]
    )

    event = next(e for e in state.events if e.scope == "external")
    assert event.kind == "EXTERNAL_MSS"
    assert event.liquidity_sweep is sweep
    assert event.htf_pd_array is array
    assert event.htf_catalyst_claimed is False
    assert event.catalyst_ref is sweep
    assert array.mss_catalyst_used is False


def test_provider_rejection_and_claim_normalize_mixed_naive_aware_times():
    df, _, _, _ = fixture()
    array = ict.HTFPDArray(
        array_type="fvg", timeframe="4h", direction="bullish",
        top=10.0, bottom=9.0, proximal_edge=10.0, distal_edge=9.0,
        ce_50=9.5, formed_index=0, formed_time=df.index[0],
        has_rejected=True, is_mitigated=True,
        rejection_confirmed_index=1,
        rejection_confirmed_time=df.index[7].tz_convert("Europe/Athens"),
        invalidation_time=pd.Timestamp("2026-01-01 03:00:00"),
    )
    provider = ict.HTFPDArrayProvider([array])
    decision_time = pd.Timestamp("2026-01-01 02:00:00")

    assert provider.rejected_arrays("bullish", decision_time) == [array]
    assert provider.claim_mss_catalyst("bullish", decision_time) is array
    assert array.mss_catalyst_used is True

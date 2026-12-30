"""Explicit, evidence-backed MT5 feed profiles for research ingestion."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from kaito_research.features.types import FeatureRefusal, Instrument


@dataclass(frozen=True)
class MT5FeedProfile:
    """Immutable identity and data-semantics record for one MT5 research feed."""

    name: str
    broker_feed: str
    broker: str
    server: str
    account_environment: str
    symbol_family: str
    server_utc_offset_minutes: int | None
    server_offset_evidence: str
    price_semantics: str
    price_semantics_evidence: str
    identity_evidence: str
    symbol_map: tuple[tuple[str, str], ...]
    # Each tuple is (inclusive server-local start, exclusive server-local end, UTC offset).
    # A dated schedule is used when a single fixed offset would be unsafe.
    server_utc_offset_windows: tuple[tuple[str, str, int], ...] = ()

    def instrument(self, raw_symbol: str, *, role: str) -> Instrument:
        normalized = dict(self.symbol_map).get(raw_symbol)
        if normalized is None:
            raise FeatureRefusal("unsupported_feed_symbol")
        if not isinstance(role, str) or not role.strip():
            raise FeatureRefusal("invalid_caller_argument")
        return Instrument(
            raw_symbol=raw_symbol,
            normalized_symbol=normalized,
            broker_feed=self.broker_feed,
            role=role.strip(),
        )

    def offset_for_window(self, datetime_from: str, datetime_to: str) -> int:
        """Resolve only a fully covered, evidence-backed server-time window."""
        if self.server_utc_offset_minutes is not None:
            return self.server_utc_offset_minutes
        try:
            start = datetime.fromisoformat(datetime_from)
            end = datetime.fromisoformat(datetime_to)
        except (TypeError, ValueError):
            raise FeatureRefusal("invalid_caller_argument") from None
        if start.tzinfo is not None or end.tzinfo is not None or end <= start:
            raise FeatureRefusal("invalid_caller_argument")
        for window_start, window_end, offset in self.server_utc_offset_windows:
            lower = datetime.fromisoformat(window_start)
            upper = datetime.fromisoformat(window_end)
            if lower <= start and end <= upper:
                return offset
        raise FeatureRefusal("server_offset_unverified_for_window")


EXNESS_KE_STANDARD_DEMO = MT5FeedProfile(
    name="Exness KE MT5 Standard demo research feed",
    broker_feed="Exness (KE) Limited MT5 Standard demo | ExnessKE-MT5Trial10",
    broker="Exness (KE) Limited",
    server="ExnessKE-MT5Trial10",
    account_environment="demo",
    symbol_family="Standard (-m suffix)",
    server_utc_offset_minutes=0,
    server_offset_evidence=(
        "Exness MT5 Help Center specifies GMT+0; live MT5 get_time_information "
        "matched UTC and trade-server time while the terminal was synchronized "
        "on 2026-12-30."
    ),
    price_semantics="Bid OHLC",
    price_semantics_evidence=(
        "Phase 3 terminal acquisition report records Exness (KE) candle OHLC "
        "semantics as first Bid, highest Bid, lowest Bid, last Bid, based on "
        "Exness (KE) General Business Terms; the Phase 11 live server identity "
        "matches that acquisition server."
    ),
    identity_evidence=(
        "Phase 3 sanitized terminal account metadata confirmed Exness (KE) "
        "Limited demo account class on ExnessKE-MT5Trial10; Phase 11 live "
        "get_terminal_info reconfirmed the same synchronized server and MT5 "
        "build 6410. Account identifier is intentionally not retained."
    ),
    symbol_map=(("EURUSDm", "EURUSD"), ("GBPUSDm", "GBPUSD")),
)


JUSTMARKETS_DEMO = MT5FeedProfile(
    name="JustMarkets MT5 demo research feed",
    broker_feed="Just Global Markets Ltd. MT5 demo | JustMarkets-Demo",
    broker="Just Global Markets Ltd.",
    server="JustMarkets-Demo",
    account_environment="demo",
    symbol_family=".s suffix symbol family (account subtype not inferred)",
    server_utc_offset_minutes=None,
    server_offset_evidence=(
        "Live get_time_information on 2026-12-30 showed UTC 16:35:58Z and "
        "last known trade-server time 18:35:58 (GMT+2). Historical alignment "
        "against the independent Exness Phase 11 M1 reference supports GMT+2 "
        "before 2025-03-30 and GMT+3 from 2025-03-30 through 2025-05-15. "
        "The offset is deliberately date-windowed; no fixed year-round offset "
        "is assumed."
    ),
    price_semantics="Bid OHLC",
    price_semantics_evidence=(
        "MT5 symbol metadata for EURUSD.s and GBPUSD.s reports chart_mode=0, "
        "which is SYMBOL_CHART_MODE_BID."
    ),
    identity_evidence=(
        "Live Nanobot MT5 terminal title and get_terminal_info confirmed "
        "Just Global Markets Ltd., server JustMarkets-Demo, synchronized "
        "demo environment, MT5 build 6410. Account login is not retained."
    ),
    symbol_map=(("EURUSD.s", "EURUSD"), ("GBPUSD.s", "GBPUSD")),
    server_utc_offset_windows=(
        ("2025-03-02T00:00:00", "2025-03-30T00:00:00", 120),
        ("2025-03-30T00:00:00", "2025-05-16T00:00:00", 180),
    ),
)


def exness_ke_standard_demo_instrument(raw_symbol: str, *, role: str) -> Instrument:
    """Create a normalized research Instrument for the two approved Exness pairs."""
    return EXNESS_KE_STANDARD_DEMO.instrument(raw_symbol, role=role)


def justmarkets_demo_instrument(raw_symbol: str, *, role: str) -> Instrument:
    """Create a normalized research Instrument for the two validated JM pairs."""
    return JUSTMARKETS_DEMO.instrument(raw_symbol, role=role)

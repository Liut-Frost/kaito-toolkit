"""Read-only MetaTrader 5 MCP ingestion into the causal research Bar model.

Only get_workspace_info and get_chart_history are called. The module never
uses trading/order tools. Broker identity, quote-side semantics, and the
terminal server UTC offset are explicit caller inputs; none are guessed from
the OHLC payload.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from kaito_research.analysis_output import build_fvg_series_analysis_records
from kaito_research.features.clock import validate_bar
from kaito_research.features.types import (
    TIMEFRAME_SECONDS,
    Bar,
    Cutoff,
    FeatureRefusal,
    Instrument,
)


@dataclass(frozen=True)
class MT5IngestionBatch:
    instrument: Instrument
    timeframe: str
    bars: tuple[Bar, ...]
    source_rows: tuple[dict[str, Any], ...]
    server_utc_offset_minutes: int
    server_offset_evidence: str


def _decode_tool_result(result: Mapping[str, Any]) -> dict[str, Any]:
    if result.get("isError") is True:
        raise FeatureRefusal("mt5_mcp_tool_error")
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return structured
    for item in result.get("content", []):
        if item.get("type") == "text" and isinstance(item.get("text"), str):
            try:
                decoded = json.loads(item["text"])
            except json.JSONDecodeError:
                continue
            if isinstance(decoded, dict):
                return decoded
    raise FeatureRefusal("mt5_mcp_response_invalid")


class MT5MCPClient:
    """Minimal session client for read-only MT5 chart-history retrieval."""

    def __init__(
        self,
        *,
        endpoint: str = "http://127.0.0.1:22346/mcp",
        token_env: str = "MT5_MCP_TOKEN",
        timeout_seconds: float = 20.0,
    ) -> None:
        self.endpoint = endpoint
        self.token_env = token_env
        self.timeout_seconds = timeout_seconds

    def _post(self, payload: dict[str, Any], session_id: str | None = None):
        token = os.environ.get(self.token_env)
        if not token:
            raise FeatureRefusal("mt5_mcp_token_missing")
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if session_id:
            headers["Mcp-Session-Id"] = session_id
        request = Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read().decode("utf-8")
                session = response.headers.get("Mcp-Session-Id")
                if not raw:
                    return None, session
                try:
                    return json.loads(raw), session
                except json.JSONDecodeError:
                    raise FeatureRefusal("mt5_mcp_response_invalid") from None
        except HTTPError as exc:
            if exc.code == 401:
                raise FeatureRefusal("mt5_mcp_unauthorized") from None
            raise FeatureRefusal("mt5_mcp_http_error") from None
        except (URLError, TimeoutError, OSError):
            raise FeatureRefusal("mt5_mcp_unavailable") from None

    def _call(
        self,
        name: str,
        arguments: dict[str, Any],
        session_id: str,
        request_id: int,
    ) -> dict[str, Any]:
        response, _ = self._post(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            },
            session_id,
        )
        if not isinstance(response, dict) or "result" not in response:
            raise FeatureRefusal("mt5_mcp_response_invalid")
        return _decode_tool_result(response["result"])

    def get_chart_history(
        self,
        *,
        symbol: str,
        period: str,
        datetime_from: str,
        datetime_to: str,
        limit: int = 100000,
        expected_server: str | None = None,
    ) -> dict[str, Any]:
        if not all(isinstance(x, str) and x.strip() for x in (
            symbol, period, datetime_from, datetime_to
        )):
            raise FeatureRefusal("invalid_caller_argument")
        initialized, session_id = self._post(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {
                        "name": "kaito-research-ingestion",
                        "version": "1.0",
                    },
                },
            }
        )
        if not isinstance(initialized, dict) or "result" not in initialized or not session_id:
            raise FeatureRefusal("mt5_mcp_session_failed")
        self._post(
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            session_id,
        )
        # The MT5 MCP server requires this as the first tool action per session.
        self._call("get_workspace_info", {}, session_id, 2)
        terminal_result = self._call("get_terminal_info", {}, session_id, 3)
        terminal = terminal_result.get("terminal")
        if not isinstance(terminal, dict):
            raise FeatureRefusal("mt5_terminal_identity_unavailable")
        connection = terminal.get("connection")
        if not isinstance(connection, dict):
            raise FeatureRefusal("mt5_terminal_identity_unavailable")
        if expected_server is not None and connection.get("server") != expected_server:
            raise FeatureRefusal("mt5_terminal_identity_mismatch")
        if connection.get("state") != "synchronized":
            raise FeatureRefusal("mt5_terminal_not_synchronized")
        payload = self._call(
            "get_chart_history",
            {
                "symbol": symbol,
                "period": period,
                "datetime_from": datetime_from,
                "datetime_to": datetime_to,
                "limit": limit,
            },
            session_id,
            4,
        )
        # Keep the live terminal identity alongside the raw history response.
        payload["_kaito_terminal_info"] = {
            "server": terminal.get("connection", {}).get("server"),
            "connection_state": terminal.get("connection", {}).get("state"),
            "build": terminal.get("build"),
        }
        return payload


def _parse_mt5_naive_time(raw: object, offset_minutes: int) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise FeatureRefusal("timestamp_unknown")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        raise FeatureRefusal("timestamp_unknown") from None
    if parsed.tzinfo is not None:
        raise FeatureRefusal("invalid_caller_argument")
    return parsed.replace(tzinfo=timezone(timedelta(minutes=offset_minutes)))


def ingest_mt5_chart_history(
    payload: Mapping[str, Any],
    *,
    instrument: Instrument,
    timeframe: str,
    server_utc_offset_minutes: int,
    server_offset_evidence: str,
) -> MT5IngestionBatch:
    """Convert a get_chart_history payload into validated, provenance-bound bars.

    MT5 supplies candle open times but not close times. Close times are derived
    from the requested period duration. The original naive MT5 time string is
    retained separately in source_rows; the Bar clock receives the explicitly
    configured server offset.
    """
    if timeframe not in TIMEFRAME_SECONDS:
        raise FeatureRefusal("timeframe_unknown")
    if isinstance(server_utc_offset_minutes, bool) or not isinstance(server_utc_offset_minutes, int):
        raise FeatureRefusal("invalid_caller_argument")
    if not -840 <= server_utc_offset_minutes <= 840:
        raise FeatureRefusal("invalid_caller_argument")
    if not isinstance(server_offset_evidence, str) or not server_offset_evidence.strip():
        raise FeatureRefusal("offset_not_established")
    if payload.get("ok") is not True:
        raise FeatureRefusal("mt5_history_unavailable")
    if payload.get("symbol") != instrument.raw_symbol or payload.get("period") != timeframe:
        raise FeatureRefusal("provenance_missing")
    rows = payload.get("history")
    if not isinstance(rows, list) or not rows:
        raise FeatureRefusal("bars_missing")

    duration = timedelta(seconds=TIMEFRAME_SECONDS[timeframe])
    bars: list[Bar] = []
    source_rows: list[dict[str, Any]] = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise FeatureRefusal("mt5_response_invalid")
        raw_time = row.get("time")
        open_time = _parse_mt5_naive_time(raw_time, server_utc_offset_minutes)
        close_time = open_time + duration
        if raw_time in seen:
            raise FeatureRefusal("bar_order_invalid")
        seen.add(raw_time)
        try:
            values = [row[key] for key in ("open", "high", "low", "close")]
            if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in values):
                raise ValueError
            open_, high, low, close = (float(value) for value in values)
            if not all(value == value and abs(value) != float("inf") for value in (open_, high, low, close)):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise FeatureRefusal("invalid_ohlc") from None
        identity_payload = {
            "schema": "kaito.mt5.source_bar.v1",
            "broker_feed": instrument.broker_feed,
            "raw_symbol": instrument.raw_symbol,
            "timeframe": timeframe,
            "raw_time": raw_time,
        }
        bar_id = "mt5_" + hashlib.sha256(
            json.dumps(identity_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()[:24]
        bars.append(Bar(
            bar_id=bar_id,
            instrument=instrument,
            timeframe=timeframe,
            raw_open_time=open_time.isoformat(),
            raw_close_time=close_time.isoformat(),
            open_time=open_time,
            close_time=close_time,
            open=open_,
            high=high,
            low=low,
            close=close,
            server_offset_known=True,
        ))
        validate_bar(bars[-1])
        source_rows.append({
            "bar_id": bar_id,
            "raw_mt5_time": raw_time,
            "raw_open_time_with_offset": open_time.isoformat(),
            "derived_close_time_with_offset": close_time.isoformat(),
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "tick_volume": row.get("tick_volume"),
            "spread": row.get("spread"),
        })

    return MT5IngestionBatch(
        instrument=instrument,
        timeframe=timeframe,
        bars=tuple(bars),
        source_rows=tuple(source_rows),
        server_utc_offset_minutes=server_utc_offset_minutes,
        server_offset_evidence=server_offset_evidence.strip(),
    )


def build_mt5_fvg_analysis_records(
    batch: MT5IngestionBatch,
    *,
    cutoff: Cutoff | None,
    price_semantics: str | None,
) -> dict[str, Any]:
    if price_semantics is not None and (not isinstance(price_semantics, str) or not price_semantics.strip()):
        raise FeatureRefusal("invalid_caller_argument")
    output = build_fvg_series_analysis_records(
        batch.bars,
        timeframe=batch.timeframe,
        cutoff=cutoff,
        price_semantics=None if price_semantics is None else price_semantics.strip(),
    )
    return {
        **output,
        "ingestion": {
            "source": "MetaTrader 5 MCP get_chart_history",
            "instrument": {
                "raw_symbol": batch.instrument.raw_symbol,
                "normalized_symbol": batch.instrument.normalized_symbol,
                "broker_feed": batch.instrument.broker_feed,
                "symbol_role": batch.instrument.role,
            },
            "timeframe": batch.timeframe,
            "server_utc_offset_minutes": batch.server_utc_offset_minutes,
            "server_offset_evidence": batch.server_offset_evidence,
            "price_semantics": None if price_semantics is None else price_semantics.strip(),
            "source_bars": list(batch.source_rows),
        },
    }


def fetch_mt5_fvg_analysis(
    *,
    instrument: Instrument,
    timeframe: str,
    datetime_from: str,
    datetime_to: str,
    server_utc_offset_minutes: int,
    server_offset_evidence: str,
    price_semantics: str | None,
    cutoff: Cutoff | None = None,
    limit: int = 100000,
    client: MT5MCPClient | None = None,
) -> dict[str, Any]:
    """Fetch read-only MT5 history, normalize it, and emit linked FVG records."""
    active_client = client or MT5MCPClient()
    payload = active_client.get_chart_history(
        symbol=instrument.raw_symbol,
        period=timeframe,
        datetime_from=datetime_from,
        datetime_to=datetime_to,
        limit=limit,
    )
    batch = ingest_mt5_chart_history(
        payload,
        instrument=instrument,
        timeframe=timeframe,
        server_utc_offset_minutes=server_utc_offset_minutes,
        server_offset_evidence=server_offset_evidence,
    )
    return build_mt5_fvg_analysis_records(
        batch,
        cutoff=cutoff,
        price_semantics=price_semantics,
    )





def build_mt5_fvg_analysis_records_segmented(
    batch: MT5IngestionBatch,
    *,
    cutoff: Cutoff | None,
    price_semantics: str | None,
) -> dict[str, Any]:
    """Analyze each uninterrupted run separately; never bridge market gaps."""
    if price_semantics is not None and (
        not isinstance(price_semantics, str) or not price_semantics.strip()
    ):
        raise FeatureRefusal("invalid_caller_argument")

    runs: list[list[Bar]] = []
    for bar in batch.bars:
        if not runs or bar.open_time != runs[-1][-1].close_time:
            runs.append([bar])
        else:
            runs[-1].append(bar)

    observations: list[dict[str, Any]] = []
    segment_rows: list[dict[str, Any]] = []
    bars_considered = 0
    semantics = None if price_semantics is None else price_semantics.strip()
    for run in runs:
        output = build_fvg_series_analysis_records(
            run,
            timeframe=batch.timeframe,
            cutoff=cutoff,
            price_semantics=semantics,
        )
        observations.extend(output["observations"])
        bars_considered += output["bars_considered"]
        segment_rows.append({
            "first_open_time": run[0].open_time.isoformat(),
            "last_close_time": run[-1].close_time.isoformat(),
            "bar_count": len(run),
            "fvg_count": output["fvg_count"],
        })

    return {
        "schema": "kaito.fvg_series_analysis_output.v1",
        "timeframe": batch.timeframe,
        "cutoff_raw": None if cutoff is None else cutoff.raw,
        "bars_considered": bars_considered,
        "fvg_count": len(observations),
        "observations": observations,
        "market_gap_handling": {
            "policy": "analyze_contiguous_runs_independently; never interpolate or bridge gaps",
            "continuous_run_count": len(runs),
            "inter_run_gap_count": max(0, len(runs) - 1),
            "runs": segment_rows,
        },
        "ingestion": {
            "source": "MetaTrader 5 MCP get_chart_history",
            "instrument": {
                "raw_symbol": batch.instrument.raw_symbol,
                "normalized_symbol": batch.instrument.normalized_symbol,
                "broker_feed": batch.instrument.broker_feed,
                "symbol_role": batch.instrument.role,
            },
            "timeframe": batch.timeframe,
            "server_utc_offset_minutes": batch.server_utc_offset_minutes,
            "server_offset_evidence": batch.server_offset_evidence,
            "price_semantics": semantics,
            "source_bars": list(batch.source_rows),
        },
    }


def fetch_profiled_mt5_fvg_analysis(
    *,
    profile,
    raw_symbol: str,
    role: str,
    timeframe: str,
    datetime_from: str,
    datetime_to: str,
    cutoff: Cutoff | None = None,
    limit: int = 100000,
    client: MT5MCPClient | None = None,
) -> dict[str, Any]:
    """Run any approved MT5 feed profile through the same read-only pipeline.

    Feed-specific facts come only from the immutable profile. The common path
    resolves the evidence-backed offset, fetches raw history, validates bars,
    segments discontinuous market runs, and builds the same FVG lineage output.
    """
    instrument = profile.instrument(raw_symbol, role=role)
    if profile.server_utc_offset_minutes is not None:
        offset = profile.server_utc_offset_minutes
    else:
        offset = profile.offset_for_window(datetime_from, datetime_to)

    active_client = client or MT5MCPClient()
    fetch_arguments = {
        "symbol": instrument.raw_symbol,
        "period": timeframe,
        "datetime_from": datetime_from,
        "datetime_to": datetime_to,
        "limit": limit,
    }
    if isinstance(active_client, MT5MCPClient):
        payload = active_client.get_chart_history(
            **fetch_arguments,
            expected_server=profile.server,
        )
    else:
        payload = active_client.get_chart_history(**fetch_arguments)
    terminal_verification = None
    if isinstance(active_client, MT5MCPClient):
        terminal = payload.get("_kaito_terminal_info")
        if not isinstance(terminal, dict) or not terminal.get("server"):
            raise FeatureRefusal("mt5_terminal_identity_unavailable")
        if terminal["server"] != profile.server:
            raise FeatureRefusal("mt5_terminal_identity_mismatch")
        if terminal.get("connection_state") != "synchronized":
            raise FeatureRefusal("mt5_terminal_not_synchronized")
        terminal_verification = {
            "server": terminal["server"],
            "connection_state": terminal["connection_state"],
            "build": terminal.get("build"),
            "matched_profile_server": True,
        }
    batch = ingest_mt5_chart_history(
        payload,
        instrument=instrument,
        timeframe=timeframe,
        server_utc_offset_minutes=offset,
        server_offset_evidence=profile.server_offset_evidence,
    )
    output = build_mt5_fvg_analysis_records_segmented(
        batch,
        cutoff=cutoff,
        price_semantics=profile.price_semantics,
    )
    if terminal_verification is not None:
        output["ingestion"]["terminal_verification"] = terminal_verification
    return output


def fetch_exness_mt5_fvg_analysis(
    *,
    raw_symbol: str,
    role: str,
    timeframe: str,
    datetime_from: str,
    datetime_to: str,
    cutoff: Cutoff | None = None,
    limit: int = 100000,
    client: MT5MCPClient | None = None,
) -> dict[str, Any]:
    """Fetch Exness research through the shared, profile-driven MT5 pipeline."""
    from kaito_research.mt5_feed_profiles import EXNESS_KE_STANDARD_DEMO

    return fetch_profiled_mt5_fvg_analysis(
        profile=EXNESS_KE_STANDARD_DEMO,
        raw_symbol=raw_symbol,
        role=role,
        timeframe=timeframe,
        datetime_from=datetime_from,
        datetime_to=datetime_to,
        cutoff=cutoff,
        limit=limit,
        client=client,
    )


def fetch_justmarkets_mt5_fvg_analysis(
    *,
    raw_symbol: str,
    role: str,
    timeframe: str,
    datetime_from: str,
    datetime_to: str,
    cutoff: Cutoff | None = None,
    limit: int = 100000,
    client: MT5MCPClient | None = None,
) -> dict[str, Any]:
    """Fetch JustMarkets research through the shared, profile-driven pipeline.

    The profile still rejects dates outside its independently validated
    historical offset windows, including requests crossing a transition.
    """
    from kaito_research.mt5_feed_profiles import JUSTMARKETS_DEMO

    return fetch_profiled_mt5_fvg_analysis(
        profile=JUSTMARKETS_DEMO,
        raw_symbol=raw_symbol,
        role=role,
        timeframe=timeframe,
        datetime_from=datetime_from,
        datetime_to=datetime_to,
        cutoff=cutoff,
        limit=limit,
        client=client,
    )

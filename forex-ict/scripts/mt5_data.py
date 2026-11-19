"""Read-only Exness MetaTrader 5 data foundation for Kaito Toolkit Stage 1.

The module acquires bars and quotes, keeps Unix timestamps canonical in UTC,
reports source defects, constructs M3 strictly from M1, compares native H4 bars
against reconstructed anchor candidates, and constructs New York calendar days.
It contains no strategy or trading operations.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

import pandas as pd

try:
    import MetaTrader5 as mt5
except ImportError:  # Pure helpers and synthetic tests do not require MT5.
    mt5 = None

UTC = dt.timezone.utc
NY = ZoneInfo("America/New_York")
NY_NAME = "America/New_York"

CONFIG = {
    "symbols": {"EURUSD": "EURUSDm", "GBPUSD": "GBPUSDm", "DXY": "DXYm"},
    "reference": "EURUSD",
    "bars": {"m1": 300_000, "h1": 20_000, "h4": 5_000},
    # Only the spot-FX weekly schedule is verified. DXYm intentionally has its
    # own unverified policy; no DXY hours or holidays are inferred from gaps.
    "session_policy": {
        "EURUSD": "fx_new_york_week",
        "GBPUSD": "fx_new_york_week",
        "DXY": "dxy_unverified",
    },
    "h4": {
        "anchors_utc": (0, 1, 2, 3),
        "minimum_matches": 24,
        "minimum_coverage": 0.95,
        "require_dst_coverage": True,
        "price_tolerance_points": 1.0,
    },
    "stale_quote_after_seconds": 300,
    "stale_latest_m1_after_seconds": 900,
}

RATE_COLUMNS = ("open", "high", "low", "close", "tick_volume", "spread", "real_volume")
PRICE_COLUMNS = ("open", "high", "low", "close")
TIMEFRAME_MINUTES = {"m1": 1, "h1": 60, "h4": 240}


@dataclass(frozen=True)
class DataIssue:
    code: str
    severity: str
    message: str
    symbol: str | None = None
    timeframe: str | None = None
    timestamps: tuple[str, ...] = ()
    details: Mapping[str, Any] = field(default_factory=dict)


@dataclass
class ValidationReport:
    issues: list[DataIssue] = field(default_factory=list)

    def add(
        self,
        code: str,
        severity: str,
        message: str,
        *,
        symbol: str | None = None,
        timeframe: str | None = None,
        timestamps: Iterable[Any] = (),
        **details: Any,
    ) -> None:
        self.issues.append(
            DataIssue(
                code=code,
                severity=severity,
                message=message,
                symbol=symbol,
                timeframe=timeframe,
                timestamps=tuple(str(value) for value in timestamps),
                details=details,
            )
        )

    def extend(self, other: "ValidationReport") -> None:
        self.issues.extend(other.issues)

    def by_code(self, code: str) -> list[DataIssue]:
        return [issue for issue in self.issues if issue.code == code]

    @property
    def has_errors(self) -> bool:
        return any(issue.severity == "error" for issue in self.issues)

    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for issue in self.issues:
            counts[issue.severity] = counts.get(issue.severity, 0) + 1
        return counts


@dataclass
class FrameResult:
    raw: pd.DataFrame
    normalized: pd.DataFrame
    report: ValidationReport
    invalid_timestamps: set[pd.Timestamp] = field(default_factory=set)


@dataclass
class AggregationResult:
    frame: pd.DataFrame
    report: ValidationReport
    source: FrameResult | None = None


@dataclass(frozen=True)
class H4VolumeComparison:
    """One like-for-like H4 volume comparison.

    Volume evidence is informational: MT5 native higher-timeframe volume can be
    stored or supplied differently from the sum of lower-timeframe observations.
    A mismatch is therefore reported, never silently converted into an OHLC
    failure. ``tick_volume`` and ``real_volume`` are never interchanged.
    """

    native_field: str
    reconstructed_field: str
    status: str
    compared: int
    matched: int
    mismatches: int
    validation_blocking: bool
    reason: str


@dataclass(frozen=True)
class H4CandidateResult:
    anchor_utc_hour: int
    native_candles: int
    reconstructed_candles: int
    native_aligned: int
    compared: int
    eligible_denominator: int
    verified_closure_exclusions: int
    unknown_session_comparable_candles: int
    unknown_session_missing_candles: int
    unexpected_missing_candles: int
    source_boundary_candles: int
    missing_comparisons: int
    matched: int
    ohlc_mismatches: int
    volume_mismatches: int
    volume_comparison_status: str
    volume_comparisons: tuple[H4VolumeComparison, ...]
    missing_source_candles: int
    coverage: float
    dst_offsets: tuple[str, ...]
    dst_coverage: bool
    valid: bool


@dataclass(frozen=True)
class H4ValidationResult:
    status: str
    resolved_anchor_utc_hour: int | None
    candidates: tuple[H4CandidateResult, ...]
    reason: str


@dataclass
class Stage1Dataset:
    frames: dict[str, dict[str, pd.DataFrame]]
    raw_frames: dict[str, dict[str, pd.DataFrame]]
    h4_validation: dict[str, H4ValidationResult]
    quote_diagnostics: dict[str, dict[str, Any]]
    latest_m1_diagnostics: dict[str, dict[str, Any]]
    cross_symbol_alignment: dict[str, Any]
    report: ValidationReport
    as_of_utc: pd.Timestamp


# --------------------------------------------------------------------------- time helpers

def _empty_rates() -> pd.DataFrame:
    frame = pd.DataFrame(columns=RATE_COLUMNS)
    frame.index = pd.DatetimeIndex([], tz="UTC", name="time_utc")
    return frame


def as_utc_timestamp(value: Any) -> pd.Timestamp:
    """Return a timezone-aware UTC timestamp; reject naive datetime values."""
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware; naive values are not interpreted")
    return timestamp.tz_convert("UTC")


def unix_seconds_to_utc(value: int | float) -> pd.Timestamp:
    return pd.to_datetime(value, unit="s", utc=True)


def unix_milliseconds_to_utc(value: int | float) -> pd.Timestamp:
    return pd.to_datetime(value, unit="ms", utc=True)


def to_new_york(value: Any) -> pd.Timestamp:
    return as_utc_timestamp(value).tz_convert(NY_NAME)


def utc_round_trip(value: Any) -> pd.Timestamp:
    return to_new_york(value).tz_convert("UTC")


def candle_is_complete(open_time: Any, minutes: int, as_of_utc: Any) -> bool:
    opened = as_utc_timestamp(open_time)
    as_of = as_utc_timestamp(as_of_utc)
    return as_of >= opened + pd.Timedelta(minutes=minutes)


def _parse_rate_times(raw: pd.DataFrame) -> pd.DatetimeIndex:
    values: Any
    if "time" in raw.columns:
        values = raw["time"]
    else:
        values = raw.index

    if pd.api.types.is_numeric_dtype(values):
        return pd.DatetimeIndex(pd.to_datetime(values, unit="s", utc=True))

    index = pd.DatetimeIndex(values)
    if index.tz is None:
        raise ValueError("rate timestamps are naive; explicit UTC input is required")
    return index.tz_convert("UTC")


def _gap_classification(previous: pd.Timestamp, current: pd.Timestamp) -> str:
    if previous.weekday() == 4 and current.weekday() in (6, 0):
        return "possible_market_closure"
    return "unknown_missing_source_or_no_tick_interval"


# --------------------------------------------------------------------------- integrity validation

def normalize_rates(
    raw: pd.DataFrame,
    *,
    timeframe_minutes: int,
    as_of_utc: Any,
    symbol: str | None = None,
    timeframe: str | None = None,
) -> FrameResult:
    """Validate a raw rate frame and return a sorted, unique, completed view.

    The raw frame is preserved. Duplicate timestamps, invalid values, and
    incomplete bars are excluded from ``normalized`` and remain visible in the
    report. Gaps are reported without claiming whether they are no-tick minutes,
    market closure, incomplete history, or provider defects.
    """
    report = ValidationReport()
    raw_copy = raw.copy(deep=True)
    if raw_copy.empty:
        report.add("EMPTY_SOURCE", "error", "No source bars were supplied", symbol=symbol, timeframe=timeframe)
        return FrameResult(raw_copy, _empty_rates(), report)

    missing_columns = [column for column in RATE_COLUMNS if column not in raw_copy.columns]
    if missing_columns:
        report.add(
            "MISSING_COLUMNS",
            "error",
            "Required MT5 rate columns are missing",
            symbol=symbol,
            timeframe=timeframe,
            columns=missing_columns,
        )
        return FrameResult(raw_copy, _empty_rates(), report)

    try:
        parsed_index = _parse_rate_times(raw_copy)
    except (TypeError, ValueError, OverflowError) as exc:
        report.add(
            "INVALID_TIMESTAMP_INPUT",
            "error",
            str(exc),
            symbol=symbol,
            timeframe=timeframe,
        )
        return FrameResult(raw_copy, _empty_rates(), report)

    work = raw_copy.loc[:, RATE_COLUMNS].copy()
    work.index = parsed_index
    work.index.name = "time_utc"
    nat_mask = work.index.isna()
    if nat_mask.any():
        report.add(
            "INVALID_TIMESTAMP_INPUT",
            "error",
            "One or more rate timestamps could not be converted to UTC",
            symbol=symbol,
            timeframe=timeframe,
            invalid_row_count=int(nat_mask.sum()),
        )
        work = work.loc[~nat_mask]
    if work.empty:
        return FrameResult(raw_copy, _empty_rates(), report)

    original_order = work.index.copy()
    invalid: set[pd.Timestamp] = set()

    duplicate_mask = work.index.duplicated(keep=False)
    if duplicate_mask.any():
        for timestamp in work.index[duplicate_mask].unique():
            rows = work.loc[[timestamp]]
            conflicting = len(rows.drop_duplicates()) > 1
            report.add(
                "CONFLICTING_DUPLICATE_TIMESTAMP" if conflicting else "DUPLICATE_TIMESTAMP",
                "error",
                "Duplicate source timestamp invalidates its aggregation group",
                symbol=symbol,
                timeframe=timeframe,
                timestamps=(timestamp,),
                row_count=len(rows),
            )
            invalid.add(timestamp)

    if not original_order.is_monotonic_increasing:
        report.add(
            "OUT_OF_ORDER_SOURCE",
            "warning",
            "Source records were not ordered by timestamp; normalized view is sorted",
            symbol=symbol,
            timeframe=timeframe,
        )

    elapsed_minutes = work.index.hour * 60 + work.index.minute
    # Native H4 anchor is deliberately empirical: require a whole-hour open,
    # then let validate_h4_boundaries test UTC anchors 0..3. Applying modulo-4
    # here would discard valid broker anchors before they could be measured.
    interval_misaligned = (
        work.index.minute != 0
        if timeframe == "h4"
        else elapsed_minutes % timeframe_minutes != 0
    )
    misaligned = (
        interval_misaligned
        | (work.index.second != 0)
        | (work.index.microsecond != 0)
        | (work.index.nanosecond != 0)
    )
    if misaligned.any():
        for timestamp in work.index[misaligned].unique():
            report.add(
                "MISALIGNED_BAR_TIMESTAMP",
                "error",
                f"Bar opening time is not aligned to a {timeframe_minutes}-minute UTC boundary",
                symbol=symbol,
                timeframe=timeframe,
                timestamps=(timestamp,),
            )
            invalid.add(timestamp)

    numeric = work.copy()
    for column in RATE_COLUMNS:
        numeric[column] = pd.to_numeric(numeric[column], errors="coerce")
    non_numeric = numeric.isna().any(axis=1)
    for timestamp in numeric.index[non_numeric].unique():
        report.add(
            "NON_NUMERIC_RATE_VALUE",
            "error",
            "A required rate value is missing or non-numeric",
            symbol=symbol,
            timeframe=timeframe,
            timestamps=(timestamp,),
        )
        invalid.add(timestamp)

    finite_mask = pd.DataFrame(
        {column: numeric[column].map(math.isfinite) for column in RATE_COLUMNS},
        index=numeric.index,
    ).all(axis=1)
    non_finite = ~non_numeric & ~finite_mask
    for timestamp in numeric.index[non_finite].unique():
        report.add(
            "NON_FINITE_RATE_VALUE",
            "error",
            "A required rate value is positive or negative infinity",
            symbol=symbol,
            timeframe=timeframe,
            timestamps=(timestamp,),
        )
        invalid.add(timestamp)

    valid_numeric = ~non_numeric & finite_mask
    bad_ohlc = valid_numeric & (
        (numeric["high"] < numeric[["open", "close"]].max(axis=1))
        | (numeric["low"] > numeric[["open", "close"]].min(axis=1))
        | (numeric["high"] < numeric["low"])
    )
    for timestamp in numeric.index[bad_ohlc].unique():
        report.add(
            "INVALID_OHLC",
            "error",
            "OHLC invariants failed",
            symbol=symbol,
            timeframe=timeframe,
            timestamps=(timestamp,),
        )
        invalid.add(timestamp)

    negative_volume = valid_numeric & ((numeric["tick_volume"] < 0) | (numeric["real_volume"] < 0))
    for timestamp in numeric.index[negative_volume].unique():
        report.add(
            "NEGATIVE_VOLUME",
            "error",
            "Volume values must not be negative",
            symbol=symbol,
            timeframe=timeframe,
            timestamps=(timestamp,),
        )
        invalid.add(timestamp)

    negative_spread = valid_numeric & (numeric["spread"] < 0)
    for timestamp in numeric.index[negative_spread].unique():
        report.add(
            "NEGATIVE_SPREAD",
            "error",
            "Spread points must not be negative",
            symbol=symbol,
            timeframe=timeframe,
            timestamps=(timestamp,),
        )
        invalid.add(timestamp)

    as_of = as_utc_timestamp(as_of_utc)
    incomplete = work.index + pd.Timedelta(minutes=timeframe_minutes) > as_of
    for timestamp in work.index[incomplete].unique():
        report.add(
            "INCOMPLETE_CANDLE",
            "info",
            "Candle has not reached its closing boundary",
            symbol=symbol,
            timeframe=timeframe,
            timestamps=(timestamp,),
            as_of_utc=str(as_of),
        )
        invalid.add(timestamp)

    unique_sorted = pd.DatetimeIndex(sorted(set(work.index)))
    if len(unique_sorted) > 1:
        expected = pd.Timedelta(minutes=timeframe_minutes)
        for previous, current in zip(unique_sorted[:-1], unique_sorted[1:]):
            delta = current - previous
            if delta > expected:
                missing_count = max(int(delta / expected) - 1, 0)
                report.add(
                    "TIMESTAMP_GAP",
                    "warning",
                    "A source-time gap was observed; its cause is not assumed",
                    symbol=symbol,
                    timeframe=timeframe,
                    timestamps=(previous, current),
                    missing_intervals=missing_count,
                    classification=_gap_classification(previous, current),
                )

    keep = ~work.index.isin(invalid)
    normalized = numeric.loc[keep].sort_index()
    normalized.index.name = "time_utc"
    return FrameResult(raw_copy, normalized, report, invalid)


# --------------------------------------------------------------------------- M1 -> M3

def aggregate_m1_to_m3(
    m1_raw: pd.DataFrame,
    *,
    as_of_utc: Any,
    symbol: str | None = None,
) -> AggregationResult:
    source = normalize_rates(
        m1_raw,
        timeframe_minutes=1,
        as_of_utc=as_of_utc,
        symbol=symbol,
        timeframe="m1",
    )
    report = ValidationReport()
    report.extend(source.report)
    as_of = as_utc_timestamp(as_of_utc)

    try:
        all_times = _parse_rate_times(m1_raw)
        valid_times = all_times[~all_times.isna()]
        candidate_starts = valid_times.floor("3min").unique().sort_values()
    except (TypeError, ValueError, OverflowError):
        all_times = pd.DatetimeIndex([], tz="UTC")
        valid_times = pd.DatetimeIndex([], tz="UTC")
        candidate_starts = pd.DatetimeIndex([], tz="UTC")

    # Report wholly absent windows without scanning every observed window in
    # Python. The loop is limited to actual gaps, which are normally sparse.
    if len(valid_times) > 1:
        full_starts = pd.date_range(
            valid_times.min().floor("3min"),
            valid_times.max().floor("3min"),
            freq="3min",
            tz="UTC",
        )
        absent_starts = full_starts.difference(candidate_starts)
        absent_starts = absent_starts[absent_starts + pd.Timedelta(minutes=3) <= as_of]
        for start in absent_starts:
            expected = pd.date_range(start=start, periods=3, freq="1min", tz="UTC")
            report.add(
                "ABSENT_M3_WINDOW",
                "warning",
                "An entire completed M3 source window is absent",
                symbol=symbol,
                timeframe="m3",
                timestamps=expected,
                m3_open=str(start),
            )

    duplicated = all_times.duplicated(keep=False) if len(all_times) else []
    duplicate_times = all_times[duplicated].unique() if len(all_times) else pd.DatetimeIndex([], tz="UTC")
    duplicate_starts = duplicate_times.floor("3min").unique().sort_values()
    for start in duplicate_starts:
        expected = pd.date_range(start=start, periods=3, freq="1min", tz="UTC")
        report.add(
            "M3_DUPLICATE_CONSTITUENT",
            "error",
            "An M3 group contains a duplicated M1 opening time",
            symbol=symbol,
            timeframe="m3",
            timestamps=expected.intersection(duplicate_times),
            m3_open=str(start),
        )

    normalized = source.normalized
    if normalized.empty or len(candidate_starts) == 0:
        frame = pd.DataFrame(
            columns=(*PRICE_COLUMNS, "tick_volume", "real_volume", "spread_open_points",
                     "spread_close_points", "spread_min_points", "spread_max_points",
                     "source_count", "complete"),
            index=pd.DatetimeIndex([], tz="UTC", name="time_utc"),
        )
        return AggregationResult(frame, report, source)

    # Group all valid M1 rows once. A UTC three-minute bucket has exactly three
    # possible whole-minute openings, so a unique normalized group of size three
    # proves that all required constituents (start, +1m, +2m) are present.
    bucket_starts = normalized.index.floor("3min")
    grouped = normalized.groupby(bucket_starts, sort=True)
    counts = grouped.size()

    nonduplicate_candidates = candidate_starts.difference(duplicate_starts)
    candidate_counts = counts.reindex(nonduplicate_candidates, fill_value=0)
    missing_starts = candidate_counts.index[candidate_counts < 3]
    normalized_index = normalized.index
    for start in missing_starts:
        expected = pd.date_range(start=start, periods=3, freq="1min", tz="UTC")
        missing = expected.difference(normalized_index)
        incomplete_expected = [
            timestamp for timestamp in expected
            if timestamp + pd.Timedelta(minutes=1) > as_of
        ]
        code = "INCOMPLETE_M3_CONSTITUENTS" if incomplete_expected else "MISSING_M1_CONSTITUENT"
        report.add(
            code,
            "info" if incomplete_expected else "warning",
            "M3 requires three unique, valid, complete M1 constituents",
            symbol=symbol,
            timeframe="m3",
            timestamps=missing,
            m3_open=str(start),
            cause=("incomplete_at_as_of" if incomplete_expected else "unknown_missing_source_or_no_tick_interval"),
        )

    complete_starts = candidate_counts.index[candidate_counts == 3]
    incomplete_candles = complete_starts[complete_starts + pd.Timedelta(minutes=3) > as_of]
    for start in incomplete_candles:
        report.add(
            "INCOMPLETE_M3_CANDLE",
            "info",
            "M3 closing boundary has not been reached",
            symbol=symbol,
            timeframe="m3",
            timestamps=(start,),
            as_of_utc=str(as_of),
        )
    complete_starts = complete_starts.difference(incomplete_candles)

    if len(complete_starts):
        aggregated = grouped.agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            tick_volume=("tick_volume", "sum"),
            real_volume=("real_volume", "sum"),
            spread_open_points=("spread", "first"),
            spread_close_points=("spread", "last"),
            spread_min_points=("spread", "min"),
            spread_max_points=("spread", "max"),
        ).reindex(complete_starts)
        aggregated["source_count"] = 3
        aggregated["complete"] = True
        frame = aggregated
        frame.index = pd.DatetimeIndex(frame.index, name="time_utc").tz_convert("UTC")
    else:
        frame = pd.DataFrame(
            columns=(*PRICE_COLUMNS, "tick_volume", "real_volume", "spread_open_points",
                     "spread_close_points", "spread_min_points", "spread_max_points",
                     "source_count", "complete"),
            index=pd.DatetimeIndex([], tz="UTC", name="time_utc"),
        )
    return AggregationResult(frame, report, source)


# --------------------------------------------------------------------------- higher-timeframe helpers

def _bucket_start_utc(index: pd.DatetimeIndex, *, hours: int, anchor_hour: int) -> pd.DatetimeIndex:
    shifted = index - pd.Timedelta(hours=anchor_hour)
    return shifted.floor(f"{hours}h") + pd.Timedelta(hours=anchor_hour)


def reconstruct_h4(
    source: pd.DataFrame,
    *,
    anchor_utc_hour: int,
    source_minutes: int,
    as_of_utc: Any,
) -> tuple[pd.DataFrame, int]:
    """Reconstruct exact H4 groups; return frame and missing constituent count."""
    if source.empty:
        return _empty_rates(), 0
    if source.index.tz is None:
        raise ValueError("H4 source index must be timezone-aware")
    frame = source.copy()
    frame.index = frame.index.tz_convert("UTC")
    as_of = as_utc_timestamp(as_of_utc)
    constituents = 240 // source_minutes
    starts = _bucket_start_utc(frame.index, hours=4, anchor_hour=anchor_utc_hour)
    frame["_h4_start"] = starts
    rows: list[dict[str, Any]] = []
    missing_total = 0

    for start, group in frame.groupby("_h4_start", sort=True):
        expected = pd.date_range(start=start, periods=constituents, freq=f"{source_minutes}min", tz="UTC")
        observed = pd.DatetimeIndex(group.index)
        missing = expected.difference(observed)
        missing_total += len(missing)
        if len(missing) or start + pd.Timedelta(hours=4) > as_of:
            continue
        ordered = group.loc[expected]
        row: dict[str, Any] = {
            "time_utc": start,
            "open": ordered.iloc[0]["open"],
            "high": ordered["high"].max(),
            "low": ordered["low"].min(),
            "close": ordered.iloc[-1]["close"],
            "tick_volume": ordered["tick_volume"].sum(),
            "real_volume": ordered["real_volume"].sum(),
            "spread": ordered.iloc[-1]["spread"],
        }
        rows.append(row)

    if not rows:
        return _empty_rates(), missing_total
    result = pd.DataFrame(rows).set_index("time_utc").sort_index()
    result.index = pd.DatetimeIndex(result.index).tz_convert("UTC")
    return result, missing_total


def _compare_h4_volume(
    aligned_native: pd.DataFrame,
    reconstructed: pd.DataFrame,
    common: pd.DatetimeIndex,
) -> tuple[tuple[H4VolumeComparison, ...], str, int]:
    """Compare only like-named MT5 volume fields and report evidence separately.

    Native H4 ``tick_volume`` is compared only with summed constituent
    ``tick_volume``; likewise for ``real_volume``. Neither is a fungible alias
    for the other, and broker aggregation semantics can differ, so volume is
    informational rather than validation-blocking.
    """
    comparisons: list[H4VolumeComparison] = []
    total_mismatches = 0
    for field in ("tick_volume", "real_volume"):
        native_available = field in aligned_native.columns
        reconstructed_available = field in reconstructed.columns
        if not (native_available and reconstructed_available):
            missing = []
            if not native_available:
                missing.append(f"native {field}")
            if not reconstructed_available:
                missing.append(f"reconstructed {field}")
            comparisons.append(
                H4VolumeComparison(
                    field,
                    field,
                    "unavailable",
                    0,
                    0,
                    0,
                    False,
                    f"{', '.join(missing)} unavailable; no comparison performed",
                )
            )
            continue

        compared = len(common)
        if compared == 0:
            comparisons.append(
                H4VolumeComparison(
                    field,
                    field,
                    "not_compared",
                    0,
                    0,
                    0,
                    False,
                    "no native/reconstructed H4 timestamps overlap",
                )
            )
            continue

        mismatches = sum(
            not math.isclose(
                float(aligned_native.loc[timestamp, field]),
                float(reconstructed.loc[timestamp, field]),
                rel_tol=0.0,
                abs_tol=0.0,
            )
            for timestamp in common
        )
        total_mismatches += mismatches
        comparisons.append(
            H4VolumeComparison(
                field,
                field,
                "matched" if mismatches == 0 else "mismatched",
                compared,
                compared - mismatches,
                mismatches,
                False,
                "informational only: MT5 higher-timeframe volume aggregation semantics are broker-dependent",
            )
        )

    compared_results = [item for item in comparisons if item.compared > 0]
    if not compared_results:
        overall_status = "not_compared"
    elif any(item.mismatches for item in compared_results):
        overall_status = "mismatched_informational"
    else:
        overall_status = "matched_informational"
    return tuple(comparisons), overall_status, total_mismatches


def validate_h4_boundaries(
    native_h4: pd.DataFrame,
    source: pd.DataFrame,
    *,
    source_minutes: int,
    point: float,
    as_of_utc: Any,
    anchors: Sequence[int] = (0, 1, 2, 3),
    minimum_matches: int = 24,
    minimum_coverage: float = 0.95,
    require_dst_coverage: bool = True,
    tolerance_points: float = 1.0,
    session_policy: str = "unverified",
) -> H4ValidationResult:
    if point <= 0:
        raise ValueError("symbol point must be positive")
    as_of = as_utc_timestamp(as_of_utc)
    native = native_h4.copy()
    if native.empty:
        return H4ValidationResult("unresolved", None, (), "native H4 data is empty")
    if native.index.tz is None or source.index.tz is None:
        raise ValueError("H4 validation inputs must use timezone-aware indexes")
    native.index = native.index.tz_convert("UTC")
    native = native[native.index + pd.Timedelta(hours=4) <= as_of].sort_index()
    source = source.copy()
    source.index = source.index.tz_convert("UTC")
    tolerance = point * tolerance_points
    candidates: list[H4CandidateResult] = []

    for anchor in anchors:
        aligned_mask = (
            (native.index.minute == 0)
            & (native.index.second == 0)
            & (((native.index.hour - anchor) % 4) == 0)
        )
        aligned_native = native.loc[aligned_mask]
        reconstructed, _ = reconstruct_h4(
            source,
            anchor_utc_hour=anchor,
            source_minutes=source_minutes,
            as_of_utc=as_of,
        )
        common = aligned_native.index.intersection(reconstructed.index)
        compared = len(common)
        matched = 0
        ohlc_mismatches = 0

        for timestamp in common:
            native_row = aligned_native.loc[timestamp]
            rebuilt_row = reconstructed.loc[timestamp]
            price_match = all(
                abs(float(native_row[column]) - float(rebuilt_row[column])) <= tolerance
                for column in PRICE_COLUMNS
            )
            if price_match:
                matched += 1
            else:
                ohlc_mismatches += 1

        volume_comparisons, volume_status, volume_mismatches = _compare_h4_volume(
            aligned_native, reconstructed, common
        )
        missing_source = 0
        verified_closure_exclusions = 0
        unknown_session_comparable_candles = 0
        unknown_session_missing_candles = 0
        unexpected_missing_candles = 0
        source_boundary_candles = 0
        constituent_count = 240 // source_minutes
        source_start = source.index.min() if not source.empty else None
        source_end = source.index.max() if not source.empty else None
        for timestamp in aligned_native.index:
            expected = pd.date_range(timestamp, periods=constituent_count, freq=f"{source_minutes}min", tz="UTC")
            missing = expected.difference(source.index)
            missing_source += len(missing)
            if session_policy == "dxy_unverified":
                # Existing constituents remain comparable even though session
                # eligibility is unverified; missing constituents still fail.
                if len(missing):
                    unknown_session_missing_candles += 1
                else:
                    unknown_session_comparable_candles += 1
                continue
            if session_policy == "fx_new_york_week" and len(missing):
                expected_open = _weekly_session_open_mask(expected, session_policy)
                missing_open = _weekly_session_open_mask(missing, session_policy)
                if not bool(missing_open.any()):
                    verified_closure_exclusions += 1
                elif (
                    source_start is not None
                    and source_end is not None
                    and any(item < source_start or item > source_end for item in missing)
                ):
                    source_boundary_candles += 1
                else:
                    unexpected_missing_candles += 1
            elif len(missing):
                unexpected_missing_candles += 1

        # Only verified weekly closure windows leave the denominator. Unknown
        # sessions, unexpected gaps, and source boundaries remain failures.
        eligible_denominator = max(len(native) - verified_closure_exclusions, 0)
        coverage = matched / eligible_denominator if eligible_denominator else 0.0
        missing_comparisons = max(eligible_denominator - compared, 0)
        offsets = sorted(
            {
                str(timestamp.tz_convert(NY_NAME).utcoffset())
                for timestamp in common
            }
        )
        dst_coverage = len(offsets) >= 2
        valid = (
            matched >= minimum_matches
            and len(aligned_native) == len(native)
            and coverage >= minimum_coverage
            and ohlc_mismatches == 0
            and (dst_coverage or not require_dst_coverage)
        )
        candidates.append(
            H4CandidateResult(
                anchor_utc_hour=anchor,
                native_candles=len(native),
                reconstructed_candles=len(reconstructed),
                native_aligned=len(aligned_native),
                compared=compared,
                eligible_denominator=eligible_denominator,
                verified_closure_exclusions=verified_closure_exclusions,
                unknown_session_comparable_candles=unknown_session_comparable_candles,
                unknown_session_missing_candles=unknown_session_missing_candles,
                unexpected_missing_candles=unexpected_missing_candles,
                source_boundary_candles=source_boundary_candles,
                missing_comparisons=missing_comparisons,
                matched=matched,
                ohlc_mismatches=ohlc_mismatches,
                volume_mismatches=volume_mismatches,
                volume_comparison_status=volume_status,
                volume_comparisons=volume_comparisons,
                missing_source_candles=missing_source,
                coverage=coverage,
                dst_offsets=tuple(offsets),
                dst_coverage=dst_coverage,
                valid=valid,
            )
        )

    valid_candidates = [candidate for candidate in candidates if candidate.valid]
    if len(valid_candidates) == 1:
        selected = valid_candidates[0]
        return H4ValidationResult(
            "validated",
            selected.anchor_utc_hour,
            tuple(candidates),
            "one anchor met actual OHLC match-count, timestamp coverage, and DST evidence requirements; volume is reported separately and is informational",
        )
    if len(valid_candidates) > 1:
        return H4ValidationResult(
            "ambiguous",
            None,
            tuple(candidates),
            "multiple anchors met the OHLC evidence requirements; volume is informational",
        )
    return H4ValidationResult(
        "unresolved",
        None,
        tuple(candidates),
        "no anchor met the minimum actual OHLC match count, timestamp coverage, and DST evidence requirements",
    )


# --------------------------------------------------------------------------- New York daily candles

def _weekly_session_open_mask(index: pd.DatetimeIndex, policy: str) -> Any:
    """Return verified weekly-session eligibility; never infer from gaps."""
    if policy != "fx_new_york_week":
        raise ValueError(f"weekly session policy is unverified: {policy}")
    local = index.tz_convert(NY_NAME)
    day_of_week = local.day_of_week
    return (
        (day_of_week < 4)
        | ((day_of_week == 4) & (local.hour < 17))
        | ((day_of_week == 6) & (local.hour >= 17))
    )


def expected_tradable_intervals(
    local_date: dt.date,
    *,
    source_minutes: int,
    session_policy: str = "fx_new_york_week",
) -> pd.DatetimeIndex:
    """Expected UTC openings under the explicit retail-forex week policy.

    Tradable time runs from Sunday 17:00 through Friday 17:00 New York. Friday
    evening, Saturday, and Sunday before 17:00 are planned market closure. The
    policy does not infer holidays, so absent weekday data remains visible.
    Converting local midnights to UTC preserves 23/25-hour DST days.
    """
    if source_minutes <= 0 or 1440 % source_minutes:
        raise ValueError("source_minutes must be a positive divisor of 1440")
    start_local = pd.Timestamp(local_date).tz_localize(NY_NAME)
    end_local = pd.Timestamp(local_date + dt.timedelta(days=1)).tz_localize(NY_NAME)
    intervals = pd.date_range(
        start_local.tz_convert("UTC"),
        end_local.tz_convert("UTC"),
        freq=f"{source_minutes}min",
        inclusive="left",
    )
    if session_policy == "dxy_unverified":
        # Session eligibility is unknown, so no interval may be excluded as a
        # verified closure. Every calendar interval remains expected.
        return intervals
    return intervals[_weekly_session_open_mask(intervals, session_policy)]


def construct_new_york_daily(
    source_utc: pd.DataFrame,
    *,
    as_of_utc: Any,
    source_minutes: int,
    include_incomplete: bool = False,
    session_policy: str = "fx_new_york_week",
) -> AggregationResult:
    report = ValidationReport()
    if source_utc.empty:
        report.add(
            "NY_DAY_SOURCE_UNAVAILABLE",
            "error",
            "No source bars are available for New York daily construction",
            timeframe="daily",
        )
        return AggregationResult(pd.DataFrame(), report)
    if source_utc.index.tz is None:
        raise ValueError("daily source index must be timezone-aware")
    source = source_utc.copy()
    source.index = source.index.tz_convert("UTC")
    as_of = as_utc_timestamp(as_of_utc)
    local_dates = source.index.tz_convert(NY_NAME).date
    rows: list[dict[str, Any]] = []

    first_date = min(local_dates)
    last_observed_date = max(local_dates)
    last_elapsed_date = (as_of.tz_convert(NY_NAME) - pd.Timedelta(nanoseconds=1)).date()
    last_date = max(last_observed_date, last_elapsed_date)

    for local_date in pd.date_range(first_date, last_date, freq="D").date:
        start_local = pd.Timestamp(local_date).tz_localize(NY_NAME)
        end_local = pd.Timestamp(local_date + dt.timedelta(days=1)).tz_localize(NY_NAME)
        start_utc = start_local.tz_convert("UTC")
        end_utc = end_local.tz_convert("UTC")
        elapsed = as_of >= end_utc
        expected = expected_tradable_intervals(
            local_date,
            source_minutes=source_minutes,
            session_policy=session_policy,
        )
        observed = source.index[(source.index >= start_utc) & (source.index < end_utc)]
        observed_expected = observed.intersection(expected)
        missing = expected.difference(observed)
        unexpected = observed.difference(expected)
        expected_count = len(expected)

        if not elapsed:
            status, code, severity = "incomplete", "INCOMPLETE_NY_DAY", "info"
            message = "New York calendar day has not reached its next midnight"
        elif expected_count == 0:
            status, code, severity = "unavailable", "NY_DAY_MARKET_CLOSED", "info"
            message = "No daily candle is emitted because no tradable intervals are expected"
        elif len(observed_expected) == 0:
            status, code, severity = "unavailable", "NY_DAY_SOURCE_UNAVAILABLE", "error"
            message = "No expected tradable source intervals are available for the elapsed New York day"
        elif len(missing):
            status, code, severity = "incomplete", "INCOMPLETE_NY_DAY_COVERAGE", "warning"
            message = "Elapsed time did not establish completeness; expected tradable source intervals are missing"
        else:
            status, code, severity, message = "complete", "", "", ""

        if code:
            report.add(
                code,
                severity,
                message,
                timeframe="daily",
                timestamps=(start_local, *tuple(missing[:12])),
                as_of_utc=str(as_of),
                expected_tradable_intervals=expected_count,
                observed_expected_intervals=len(observed_expected),
                missing_intervals=len(missing),
                unexpected_closed_intervals=len(unexpected),
                status=status,
                policy=(
                    "Sunday 17:00 through Friday 17:00 America/New_York; holidays are not inferred"
                    if session_policy == "fx_new_york_week"
                    else "DXYm session unverified; no weekly or holiday closure is excluded"
                ),
                session_policy=session_policy,
            )

        # Partial/unavailable OHLC is optional evidence and is never complete.
        if status != "complete" and not include_incomplete:
            continue
        group = source.loc[observed_expected].sort_index()
        if group.empty:
            continue
        spread = group["spread"] if "spread" in group.columns else pd.Series(dtype=float)
        rows.append(
            {
                "time_ny": start_local,
                "start_utc": start_utc,
                "end_utc": end_utc,
                "open": group.iloc[0]["open"],
                "high": group["high"].max(),
                "low": group["low"].min(),
                "close": group.iloc[-1]["close"],
                "tick_volume": group["tick_volume"].sum(),
                "real_volume": group["real_volume"].sum(),
                "spread_open_points": spread.iloc[0] if not spread.empty else pd.NA,
                "spread_close_points": spread.iloc[-1] if not spread.empty else pd.NA,
                "spread_min_points": spread.min() if not spread.empty else pd.NA,
                "spread_max_points": spread.max() if not spread.empty else pd.NA,
                "bar_count": len(group),
                "expected_source_bars": expected_count,
                "missing_source_bars": len(missing),
                "unexpected_closed_interval_bars": len(unexpected),
                "coverage": len(observed_expected) / expected_count if expected_count else 0.0,
                "duration_hours": (end_utc - start_utc) / pd.Timedelta(hours=1),
                "is_sunday": local_date.weekday() == 6,
                "status": status,
                "complete": status == "complete",
            }
        )

    if not rows:
        return AggregationResult(pd.DataFrame(), report)
    frame = pd.DataFrame(rows).set_index("time_ny").sort_index()
    return AggregationResult(frame, report)


# --------------------------------------------------------------------------- alignment and quote diagnostics

def cross_symbol_alignment(frames: Mapping[str, pd.DataFrame]) -> dict[str, Any]:
    nonempty = {name: frame for name, frame in frames.items() if not frame.empty}
    empty_symbols = [name for name, frame in frames.items() if frame.empty]
    if not nonempty:
        return {
            "common_timestamps": 0,
            "union_timestamps": 0,
            "symbols": {
                name: {"bars": 0, "missing_from_union": 0, "extra_beyond_common": 0, "available": False}
                for name in frames
            },
            "missing_or_empty_symbols": empty_symbols,
            "status": "unavailable",
        }
    common: pd.DatetimeIndex | None = None
    union: pd.DatetimeIndex | None = None
    for frame in nonempty.values():
        index = pd.DatetimeIndex(frame.index)
        common = index if common is None else common.intersection(index)
        union = index if union is None else union.union(index)
    assert common is not None and union is not None
    symbols = {
        name: {
            "bars": len(frame),
            "missing_from_union": len(union.difference(pd.DatetimeIndex(frame.index))) if not frame.empty else len(union),
            "extra_beyond_common": len(pd.DatetimeIndex(frame.index).difference(common)) if not frame.empty else 0,
            "available": not frame.empty,
        }
        for name, frame in frames.items()
    }
    return {
        "common_timestamps": 0 if empty_symbols else len(common),
        "union_timestamps": len(union),
        "symbols": symbols,
        "missing_or_empty_symbols": empty_symbols,
        "status": "misaligned" if empty_symbols or any(item["missing_from_union"] for item in symbols.values()) else "aligned",
    }


def tick_is_stale(time_msc: int, *, as_of_utc: Any, stale_after_seconds: int) -> bool:
    tick_time = unix_milliseconds_to_utc(time_msc)
    as_of = as_utc_timestamp(as_of_utc)
    age = as_of - tick_time
    return age < pd.Timedelta(0) or age > pd.Timedelta(seconds=stale_after_seconds)


def latest_m1_diagnostic(
    m1: pd.DataFrame,
    *,
    as_of_utc: Any,
    stale_after_seconds: int,
    symbol: str | None = None,
) -> tuple[dict[str, Any], ValidationReport]:
    report = ValidationReport()
    if m1.empty:
        report.add("LATEST_M1_UNAVAILABLE", "error", "No completed M1 candle is available", symbol=symbol, timeframe="m1")
        return {}, report
    as_of = as_utc_timestamp(as_of_utc)
    latest_open = as_utc_timestamp(m1.index[-1])
    latest_close = latest_open + pd.Timedelta(minutes=1)
    age_seconds = max((as_of - latest_close).total_seconds(), 0.0)
    stale = age_seconds > stale_after_seconds
    if stale:
        report.add(
            "STALE_LATEST_M1",
            "warning",
            "Latest completed M1 candle is older than the diagnostic threshold; market closure, no ticks, or stale history may be responsible",
            symbol=symbol,
            timeframe="m1",
            timestamps=(latest_open,),
            latest_close_utc=str(latest_close),
            as_of_utc=str(as_of),
            age_seconds=age_seconds,
            threshold_seconds=stale_after_seconds,
            cause="market_closed_no_ticks_stale_or_insufficient_history",
        )
    return {
        "latest_open_utc": latest_open,
        "latest_close_utc": latest_close,
        "age_seconds": age_seconds,
        "stale": stale,
        "cause_if_stale": "market_closed_no_ticks_stale_or_insufficient_history",
    }, report


def inspect_symbols(
    api: Any,
    symbols: Mapping[str, str],
    *,
    allow_symbol_select: bool,
) -> tuple[dict[str, Any], ValidationReport]:
    result: dict[str, Any] = {}
    report = ValidationReport()
    for name, broker in symbols.items():
        info = api.symbol_info(broker)
        selected_by_stage1 = False
        if info is None:
            report.add(
                "UNAVAILABLE_SYMBOL",
                "error",
                "MT5 returned no symbol information",
                symbol=broker,
            )
            result[name] = None
            continue
        if not bool(getattr(info, "visible", True)):
            if allow_symbol_select and api.symbol_select(broker, True):
                selected_by_stage1 = True
                report.add(
                    "MARKET_WATCH_SELECTION_REQUIRED",
                    "info",
                    "Symbol was selected because MT5 data access required Market Watch visibility",
                    symbol=broker,
                )
                info = api.symbol_info(broker) or info
            else:
                report.add(
                    "SYMBOL_NOT_VISIBLE",
                    "error",
                    "Symbol is not visible and automatic Market Watch selection is disabled or failed",
                    symbol=broker,
                )
        point = getattr(info, "point", None)
        if point is None or not math.isfinite(float(point)) or float(point) <= 0:
            report.add(
                "INVALID_POINT_SIZE",
                "error",
                "Symbol point size is missing, non-finite, or non-positive; H4 price-tolerance validation is unavailable",
                symbol=broker,
                point=point,
            )
        result[name] = {
            "broker_symbol": broker,
            "visible": bool(getattr(info, "visible", False)),
            "selected_by_stage1": selected_by_stage1,
            "point": point,
            "digits": getattr(info, "digits", None),
            "trade_tick_size": getattr(info, "trade_tick_size", None),
            "trade_tick_value": getattr(info, "trade_tick_value", None),
            "volume_min": getattr(info, "volume_min", None),
            "volume_max": getattr(info, "volume_max", None),
            "volume_step": getattr(info, "volume_step", None),
            "trade_stops_level": getattr(info, "trade_stops_level", None),
            "trade_freeze_level": getattr(info, "trade_freeze_level", None),
        }
    return result, report


# --------------------------------------------------------------------------- read-only MT5 access

def connect(*, allow_symbol_select: bool = False) -> tuple[dict[str, Any], ValidationReport]:
    if mt5 is None:
        raise RuntimeError("MetaTrader5 package is not installed")
    if not mt5.initialize():
        raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()} (is the terminal open and logged in?)")
    return inspect_symbols(mt5, CONFIG["symbols"], allow_symbol_select=allow_symbol_select)


def shutdown() -> None:
    if mt5 is not None:
        mt5.shutdown()


def _tf_const(key: str) -> int:
    if mt5 is None:
        raise RuntimeError("MetaTrader5 package is not installed")
    return {"m1": mt5.TIMEFRAME_M1, "h1": mt5.TIMEFRAME_H1, "h4": mt5.TIMEFRAME_H4}[key]


def fetch_rates(
    broker_symbol: str,
    timeframe: str,
    *,
    bars: int,
    as_of_utc: Any,
) -> FrameResult:
    if mt5 is None:
        raise RuntimeError("MetaTrader5 package is not installed")
    rates = mt5.copy_rates_from_pos(broker_symbol, _tf_const(timeframe), 0, bars)
    if rates is None or len(rates) == 0:
        report = ValidationReport()
        report.add(
            "NO_RATE_DATA",
            "error",
            f"MT5 returned no {timeframe} bars: {mt5.last_error()}",
            symbol=broker_symbol,
            timeframe=timeframe,
        )
        return FrameResult(pd.DataFrame(), _empty_rates(), report)
    raw = pd.DataFrame(rates)
    result = normalize_rates(
        raw,
        timeframe_minutes=TIMEFRAME_MINUTES[timeframe],
        as_of_utc=as_of_utc,
        symbol=broker_symbol,
        timeframe=timeframe,
    )
    completed = len(result.normalized)
    if completed < bars:
        result.report.add(
            "INSUFFICIENT_HISTORY",
            "warning",
            "Fewer completed valid candles are available than requested",
            symbol=broker_symbol,
            timeframe=timeframe,
            requested_completed=bars,
            returned_raw=len(raw),
            completed_valid=completed,
            excluded_after_normalization=len(raw) - completed,
        )
    return result


def quote_diagnostic(
    broker_symbol: str,
    *,
    as_of_utc: Any | None = None,
    stale_after_seconds: int | None = None,
) -> tuple[dict[str, Any], ValidationReport]:
    report = ValidationReport()
    if mt5 is None:
        raise RuntimeError("MetaTrader5 package is not installed")
    tick = mt5.symbol_info_tick(broker_symbol)
    # For live collection, capture the diagnostic clock after the tick read so a
    # quote arriving during the API call is not falsely classified as future.
    captured_after_tick = pd.Timestamp.now(tz="UTC")
    info = mt5.symbol_info(broker_symbol)
    if tick is None or info is None:
        report.add("QUOTE_UNAVAILABLE", "error", "Current quote or symbol metadata is unavailable", symbol=broker_symbol)
        return {}, report
    threshold = CONFIG["stale_quote_after_seconds"] if stale_after_seconds is None else stale_after_seconds
    tick_time = unix_milliseconds_to_utc(tick.time_msc)
    as_of = as_utc_timestamp(as_of_utc) if as_of_utc is not None else captured_after_tick
    quote_age_seconds = (as_of - tick_time).total_seconds()
    from_future = quote_age_seconds < 0
    stale = tick_is_stale(tick.time_msc, as_of_utc=as_of, stale_after_seconds=threshold)
    if from_future:
        report.add(
            "QUOTE_NEWER_THAN_AS_OF",
            "error",
            "Quote timestamp is newer than the collection as-of time",
            symbol=broker_symbol,
            tick_time_utc=str(tick_time),
            as_of_utc=str(as_of),
            quote_age_seconds=quote_age_seconds,
        )
    elif stale:
        report.add(
            "STALE_QUOTE",
            "warning",
            "Latest quote is older than the configured diagnostic threshold",
            symbol=broker_symbol,
            tick_time_utc=str(tick_time),
            as_of_utc=str(as_of),
            threshold_seconds=threshold,
            quote_age_seconds=quote_age_seconds,
        )
    point = float(info.point)
    spread_price = float(tick.ask) - float(tick.bid)
    return {
        "time_utc": unix_seconds_to_utc(tick.time),
        "time_msc_utc": tick_time,
        "diagnostic_as_of_utc": as_of,
        "quote_age_seconds": quote_age_seconds,
        "newer_than_as_of": from_future,
        "bid": float(tick.bid),
        "ask": float(tick.ask),
        "spread_price": spread_price,
        "spread_points": spread_price / point if point > 0 else None,
        "point": point,
        "stale": stale,
        "historical_execution_validated": False,
    }, report


def collect_stage1_data(
    *,
    as_of_utc: Any | None = None,
    bars: Mapping[str, int] | None = None,
    allow_symbol_select: bool = False,
) -> Stage1Dataset:
    """Acquire and validate Stage 1 data. The MT5 session is always shut down."""
    supplied_as_of = as_utc_timestamp(as_of_utc) if as_of_utc is not None else None
    as_of = supplied_as_of or pd.Timestamp.now(tz="UTC")
    requested = {**CONFIG["bars"], **(bars or {})}
    report = ValidationReport()
    raw_frames: dict[str, dict[str, pd.DataFrame]] = {}
    frames: dict[str, dict[str, pd.DataFrame]] = {}
    h4_results: dict[str, H4ValidationResult] = {}
    quotes: dict[str, dict[str, Any]] = {}
    latest_m1: dict[str, dict[str, Any]] = {}

    try:
        metadata, symbol_report = connect(allow_symbol_select=allow_symbol_select)
        report.extend(symbol_report)
        for name, broker in CONFIG["symbols"].items():
            if metadata.get(name) is None:
                continue
            acquired = {
                key: fetch_rates(broker, key, bars=requested[key], as_of_utc=as_of)
                for key in ("m1", "h1", "h4")
            }
            raw_frames[name] = {key: value.raw for key, value in acquired.items()}
            for value in acquired.values():
                report.extend(value.report)

            m3 = aggregate_m1_to_m3(acquired["m1"].raw, as_of_utc=as_of, symbol=broker)
            daily = construct_new_york_daily(
                acquired["h1"].normalized,
                as_of_utc=as_of,
                source_minutes=60,
                session_policy=CONFIG["session_policy"][name],
            )
            # M3 carries the source M1 findings for standalone callers. They
            # were already added from acquired["m1"] above, so only aggregation-
            # specific findings are merged here to avoid duplicate diagnostics.
            source_issue_count = len(m3.source.report.issues) if m3.source else 0
            report.issues.extend(m3.report.issues[source_issue_count:])
            report.extend(daily.report)
            frames[name] = {
                "m1": acquired["m1"].normalized,
                "m3": m3.frame,
                "h1": acquired["h1"].normalized,
                "h4_native": acquired["h4"].normalized,
                "daily_ny": daily.frame,
            }

            point = metadata[name].get("point")
            if point is not None and math.isfinite(float(point)) and float(point) > 0:
                h4_results[name] = validate_h4_boundaries(
                    acquired["h4"].normalized,
                    acquired["h1"].normalized,
                    source_minutes=60,
                    point=float(point),
                    as_of_utc=as_of,
                    anchors=CONFIG["h4"]["anchors_utc"],
                    minimum_matches=CONFIG["h4"]["minimum_matches"],
                    minimum_coverage=CONFIG["h4"]["minimum_coverage"],
                    require_dst_coverage=CONFIG["h4"]["require_dst_coverage"],
                    tolerance_points=CONFIG["h4"]["price_tolerance_points"],
                    session_policy=CONFIG["session_policy"][name],
                )
                if h4_results[name].status != "validated":
                    report.add(
                        "H4_BOUNDARY_UNRESOLVED",
                        "warning",
                        h4_results[name].reason,
                        symbol=broker,
                        timeframe="h4",
                        status=h4_results[name].status,
                    )
            else:
                h4_results[name] = H4ValidationResult(
                    "unavailable", None, (), "H4 validation unavailable because symbol point size is invalid"
                )

            m1_diagnostic, m1_diagnostic_report = latest_m1_diagnostic(
                acquired["m1"].normalized,
                as_of_utc=as_of,
                stale_after_seconds=CONFIG["stale_latest_m1_after_seconds"],
                symbol=broker,
            )
            latest_m1[name] = m1_diagnostic
            report.extend(m1_diagnostic_report)

            # Quotes use their own post-read diagnostic clock during live
            # collection. A caller-supplied as-of remains available for
            # deterministic synthetic/historical diagnostics.
            quote, quote_report = quote_diagnostic(broker, as_of_utc=supplied_as_of)
            quotes[name] = quote
            report.extend(quote_report)
    finally:
        shutdown()

    alignment = cross_symbol_alignment(
        {
            name: frames.get(name, {}).get("m1", _empty_rates())
            for name in CONFIG["symbols"]
        }
    )
    if alignment.get("status") == "misaligned":
        report.add(
            "CROSS_SYMBOL_MISALIGNMENT",
            "warning",
            "M1 timestamps differ across requested symbols",
            details=alignment,
        )
    return Stage1Dataset(frames, raw_frames, h4_results, quotes, latest_m1, alignment, report, as_of)


# Kept as a diagnostic compatibility helper; it reports current quote spread only.
def spread_report() -> list[tuple[str, str, float | None, float | None, float | None]]:
    if mt5 is None:
        raise RuntimeError("MetaTrader5 package is not installed")
    rows = []
    for name, broker in CONFIG["symbols"].items():
        info = mt5.symbol_info(broker)
        tick = mt5.symbol_info_tick(broker)
        if info is None or tick is None:
            rows.append((name, broker, None, None, None))
            continue
        price = float(tick.ask) - float(tick.bid)
        points = price / float(info.point) if info.point else None
        pips = points / 10 if points is not None and info.digits in (3, 5) else None
        rows.append((name, broker, points, price, pips))
    return rows

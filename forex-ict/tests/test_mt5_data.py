from __future__ import annotations

import ast
import datetime as dt
import io
import math
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import mt5_data as md
import check_data


def rate_frame(rows):
    return pd.DataFrame(rows)


def m1_rows(start="2024-01-01T00:00:00Z", count=3, *, spread=(2, 4, 3)):
    times = pd.date_range(start, periods=count, freq="1min", tz="UTC")
    output = []
    for index, timestamp in enumerate(times):
        output.append(
            {
                "time": int(timestamp.timestamp()),
                "open": 1.1000 + index * 0.0005,
                "high": [1.1010, 1.1020, 1.1030][index % 3],
                "low": [1.0990, 1.1000, 1.1010][index % 3],
                "close": 1.1005 + index * 0.0010,
                "tick_volume": (index + 1) * 10,
                "spread": spread[index % len(spread)],
                "real_volume": index + 1,
            }
        )
    return output


def indexed_rates(start, periods, freq, *, flat=False):
    index = pd.date_range(start, periods=periods, freq=freq, tz="UTC")
    rows = []
    for i, timestamp in enumerate(index):
        base = 1.1 if flat else 1.1 + i * 0.00001
        rows.append(
            {
                "time": timestamp,
                "open": base,
                "high": base + 0.0002,
                "low": base - 0.0002,
                "close": base + (0 if flat else 0.00005),
                "tick_volume": 10,
                "spread": 2,
                "real_volume": 0,
            }
        )
    frame = pd.DataFrame(rows).set_index("time")
    frame.index.name = "time_utc"
    return frame


class TimeHandlingTests(unittest.TestCase):
    def test_unix_seconds_to_utc(self):
        self.assertEqual(str(md.unix_seconds_to_utc(1704067200)), "2024-01-01 00:00:00+00:00")

    def test_unix_milliseconds_to_utc(self):
        self.assertEqual(str(md.unix_milliseconds_to_utc(1704067200123)), "2024-01-01 00:00:00.123000+00:00")

    def test_utc_to_new_york(self):
        converted = md.to_new_york(pd.Timestamp("2024-01-01T00:00:00Z"))
        self.assertEqual(converted.hour, 19)
        self.assertEqual(converted.date(), dt.date(2023, 12, 31))

    def test_round_trip(self):
        original = pd.Timestamp("2024-11-03T06:30:00Z")
        self.assertEqual(md.utc_round_trip(original), original)

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            md.as_utc_timestamp(pd.Timestamp("2024-01-01 00:00"))

    def test_spring_dst_transition(self):
        before = md.to_new_york(pd.Timestamp("2024-03-10T06:30:00Z"))
        after = md.to_new_york(pd.Timestamp("2024-03-10T07:30:00Z"))
        self.assertEqual((before.hour, before.utcoffset()), (1, dt.timedelta(hours=-5)))
        self.assertEqual((after.hour, after.utcoffset()), (3, dt.timedelta(hours=-4)))

    def test_repeated_autumn_local_time_is_distinct(self):
        first = md.to_new_york(pd.Timestamp("2024-11-03T05:30:00Z"))
        second = md.to_new_york(pd.Timestamp("2024-11-03T06:30:00Z"))
        self.assertEqual(first.hour, second.hour)
        self.assertNotEqual(first.utcoffset(), second.utcoffset())
        self.assertNotEqual(first.tz_convert("UTC"), second.tz_convert("UTC"))


class M3AggregationTests(unittest.TestCase):
    def test_valid_complete_m3(self):
        result = md.aggregate_m1_to_m3(
            rate_frame(m1_rows()), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"), symbol="EURUSDm"
        )
        self.assertEqual(len(result.frame), 1)
        row = result.frame.iloc[0]
        self.assertAlmostEqual(row.open, 1.1000)
        self.assertAlmostEqual(row.high, 1.1030)
        self.assertAlmostEqual(row.low, 1.0990)
        self.assertAlmostEqual(row.close, 1.1025)
        self.assertEqual(row.tick_volume, 60)
        self.assertEqual(row.real_volume, 6)
        self.assertEqual(row.spread_open_points, 2)
        self.assertEqual(row.spread_close_points, 3)
        self.assertEqual(row.spread_min_points, 2)
        self.assertEqual(row.spread_max_points, 4)

    def test_missing_one_constituent(self):
        rows = m1_rows()
        del rows[1]
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"))
        self.assertTrue(result.frame.empty)
        self.assertTrue(result.report.by_code("MISSING_M1_CONSTITUENT"))

    def test_missing_multiple_constituents(self):
        rows = m1_rows()[:1]
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"))
        self.assertTrue(result.frame.empty)
        issue = result.report.by_code("MISSING_M1_CONSTITUENT")[0]
        self.assertEqual(len(issue.timestamps), 2)

    def test_identical_duplicate_invalidates_group(self):
        rows = m1_rows()
        rows.append(dict(rows[1]))
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"))
        self.assertTrue(result.frame.empty)
        self.assertTrue(result.report.by_code("DUPLICATE_TIMESTAMP"))
        self.assertTrue(result.report.by_code("M3_DUPLICATE_CONSTITUENT"))

    def test_conflicting_duplicate_invalidates_group(self):
        rows = m1_rows()
        conflict = dict(rows[1])
        conflict["close"] += 0.0001
        rows.append(conflict)
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"))
        self.assertTrue(result.frame.empty)
        self.assertTrue(result.report.by_code("CONFLICTING_DUPLICATE_TIMESTAMP"))

    def test_out_of_order_is_reported_and_normalized(self):
        rows = m1_rows()
        rows = [rows[2], rows[0], rows[1]]
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"))
        self.assertEqual(len(result.frame), 1)
        self.assertTrue(result.report.by_code("OUT_OF_ORDER_SOURCE"))

    def test_nat_timestamp_is_rejected(self):
        rows = m1_rows()
        rows[1]["time"] = float("nan")
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"))
        self.assertTrue(result.frame.empty)
        self.assertTrue(result.report.by_code("INVALID_TIMESTAMP_INPUT"))

    def test_invalid_ohlc_rejected(self):
        rows = m1_rows()
        rows[1]["high"] = rows[1]["open"] - 1
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"))
        self.assertTrue(result.frame.empty)
        self.assertTrue(result.report.by_code("INVALID_OHLC"))

    def test_negative_volume_rejected(self):
        rows = m1_rows()
        rows[1]["tick_volume"] = -1
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"))
        self.assertTrue(result.frame.empty)
        self.assertTrue(result.report.by_code("NEGATIVE_VOLUME"))

    def test_zero_real_volume_is_valid(self):
        rows = m1_rows()
        for row in rows:
            row["real_volume"] = 0
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"))
        self.assertEqual(result.frame.iloc[0].real_volume, 0)

    def test_negative_spread_rejected(self):
        rows = m1_rows()
        rows[0]["spread"] = -1
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"))
        self.assertTrue(result.frame.empty)
        self.assertTrue(result.report.by_code("NEGATIVE_SPREAD"))

    def test_exact_completion_boundary(self):
        result = md.aggregate_m1_to_m3(rate_frame(m1_rows()), as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z"))
        self.assertEqual(len(result.frame), 1)

    def test_incomplete_m1_and_m3_excluded(self):
        result = md.aggregate_m1_to_m3(
            rate_frame(m1_rows()), as_of_utc=pd.Timestamp("2024-01-01T00:02:59.999Z")
        )
        self.assertTrue(result.frame.empty)
        self.assertTrue(result.report.by_code("INCOMPLETE_CANDLE"))

    def test_historical_last_bar_is_not_blindly_dropped(self):
        normalized = md.normalize_rates(
            rate_frame(m1_rows()), timeframe_minutes=1,
            as_of_utc=pd.Timestamp("2024-01-02T00:00:00Z")
        )
        self.assertEqual(len(normalized.normalized), 3)

    def test_m3_crosses_dst_jump_in_real_three_minutes(self):
        rows = m1_rows(start="2024-03-10T06:57:00Z")
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-03-10T07:00:00Z"))
        self.assertEqual(len(result.frame), 1)
        self.assertEqual(result.frame.index[0], pd.Timestamp("2024-03-10T06:57:00Z"))
        self.assertEqual(md.to_new_york(result.frame.index[0]).hour, 1)
        self.assertEqual(md.to_new_york(result.frame.index[0] + pd.Timedelta(minutes=3)).hour, 3)

    def test_multiple_windows_use_independent_expected_values(self):
        first_rows = m1_rows(spread=(2, 4, 3))
        second_rows = m1_rows(start="2024-01-01T00:03:00Z", spread=(8, 5, 7))
        for index, row in enumerate(second_rows):
            row["open"] += 0.01
            row["high"] += 0.01
            row["low"] += 0.01
            row["close"] += 0.01
            row["tick_volume"] = (index + 4) * 10
            row["real_volume"] = index + 4
        rows = first_rows + second_rows
        result = md.aggregate_m1_to_m3(
            rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:06:00Z")
        )
        self.assertEqual(list(result.frame.index), [
            pd.Timestamp("2024-01-01T00:00:00Z"),
            pd.Timestamp("2024-01-01T00:03:00Z"),
        ])
        first, second = result.frame.iloc[0], result.frame.iloc[1]
        self.assertEqual((first.tick_volume, first.real_volume), (60, 6))
        self.assertEqual((second.tick_volume, second.real_volume), (150, 15))
        self.assertEqual((second.spread_open_points, second.spread_close_points), (8, 7))
        self.assertEqual((second.spread_min_points, second.spread_max_points), (5, 8))
        self.assertAlmostEqual(second.open, rows[3]["open"])
        self.assertAlmostEqual(second.high, max(row["high"] for row in rows[3:6]))
        self.assertAlmostEqual(second.low, min(row["low"] for row in rows[3:6]))
        self.assertAlmostEqual(second.close, rows[5]["close"])
        self.assertTrue(result.frame.index.is_monotonic_increasing)
        self.assertTrue(result.frame.index.is_unique)
        self.assertTrue((result.frame.index.minute % 3 == 0).all())
        self.assertTrue((result.frame.source_count == 3).all())

    def test_missing_minute_cannot_bridge_adjacent_windows(self):
        rows = m1_rows(count=4)
        rows[2]["time"] = int(pd.Timestamp("2024-01-01T00:04:00Z").timestamp())
        result = md.aggregate_m1_to_m3(
            rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:06:00Z")
        )
        self.assertTrue(result.frame.empty)
        self.assertTrue(result.report.by_code("MISSING_M1_CONSTITUENT"))


class DailyTests(unittest.TestCase):
    def test_spring_day_has_23_hours(self):
        expected = md.expected_tradable_intervals(dt.date(2024, 3, 10), source_minutes=60)
        source = indexed_rates(expected[0], len(expected), "1h")
        result = md.construct_new_york_daily(
            source, as_of_utc=pd.Timestamp("2024-03-11T04:00:00Z"), source_minutes=60
        )
        self.assertEqual(len(expected), 7)
        self.assertEqual(result.frame.iloc[0].duration_hours, 23)
        self.assertEqual(result.frame.iloc[0].status, "complete")

    def test_autumn_day_has_25_hours(self):
        expected = md.expected_tradable_intervals(dt.date(2024, 11, 3), source_minutes=60)
        source = indexed_rates(expected[0], len(expected), "1h")
        result = md.construct_new_york_daily(
            source, as_of_utc=pd.Timestamp("2024-11-04T05:00:00Z"), source_minutes=60
        )
        self.assertEqual(len(expected), 7)
        self.assertEqual(result.frame.iloc[0].duration_hours, 25)
        self.assertEqual(result.frame.iloc[0].status, "complete")

    def test_sunday_remains_sunday(self):
        expected = md.expected_tradable_intervals(dt.date(2024, 3, 10), source_minutes=60)
        source = indexed_rates(expected[0], len(expected), "1h")
        result = md.construct_new_york_daily(
            source, as_of_utc=pd.Timestamp("2024-03-11T04:00:00Z"), source_minutes=60
        )
        self.assertEqual(result.frame.index[0].date(), dt.date(2024, 3, 10))
        self.assertTrue(bool(result.frame.iloc[0].is_sunday))

    def test_normal_trading_day_requires_all_24_expected_bars(self):
        expected = md.expected_tradable_intervals(dt.date(2024, 3, 12), source_minutes=60)
        source = indexed_rates(expected[0], len(expected), "1h")
        result = md.construct_new_york_daily(
            source, as_of_utc=pd.Timestamp("2024-03-13T04:00:00Z"), source_minutes=60
        )
        self.assertEqual(len(expected), 24)
        self.assertTrue(bool(result.frame.iloc[0].complete))
        self.assertEqual(result.frame.iloc[0].coverage, 1.0)

    def test_historical_19_of_24_is_not_completed(self):
        expected = md.expected_tradable_intervals(dt.date(2024, 3, 12), source_minutes=60)
        source = indexed_rates(expected[0], 19, "1h")
        result = md.construct_new_york_daily(
            source, as_of_utc=pd.Timestamp("2024-03-13T04:00:00Z"), source_minutes=60,
            include_incomplete=True,
        )
        self.assertFalse(bool(result.frame.iloc[0].complete))
        self.assertEqual(result.frame.iloc[0].status, "incomplete")
        issue = result.report.by_code("INCOMPLETE_NY_DAY_COVERAGE")[0]
        self.assertEqual(issue.details["missing_intervals"], 5)

    def test_elapsed_day_with_middle_gap_is_not_completed(self):
        expected = md.expected_tradable_intervals(dt.date(2024, 3, 12), source_minutes=60)
        source = indexed_rates(expected[0], len(expected), "1h").drop(expected[10])
        result = md.construct_new_york_daily(
            source, as_of_utc=pd.Timestamp("2024-03-13T04:00:00Z"), source_minutes=60
        )
        self.assertTrue(result.frame.empty)
        self.assertTrue(result.report.by_code("INCOMPLETE_NY_DAY_COVERAGE"))

    def test_saturday_market_closure_is_unavailable_not_partial(self):
        friday = md.expected_tradable_intervals(dt.date(2024, 3, 8), source_minutes=60)
        source = indexed_rates(friday[0], len(friday), "1h")
        result = md.construct_new_york_daily(
            source, as_of_utc=pd.Timestamp("2024-03-10T05:00:00Z"), source_minutes=60
        )
        self.assertTrue(result.report.by_code("NY_DAY_MARKET_CLOSED"))
        self.assertNotIn(dt.date(2024, 3, 9), set(result.frame.index.date))

    def test_closed_interval_bar_does_not_contaminate_daily_ohlc(self):
        expected = md.expected_tradable_intervals(dt.date(2024, 3, 8), source_minutes=60)
        source = indexed_rates(expected[0], len(expected), "1h")
        closed_time = expected[-1] + pd.Timedelta(hours=1)
        contaminant = source.iloc[[-1]].copy()
        contaminant.index = pd.DatetimeIndex([closed_time])
        contaminant.loc[closed_time, "high"] = 99.0
        combined = pd.concat([source, contaminant]).sort_index()
        result = md.construct_new_york_daily(
            combined, as_of_utc=pd.Timestamp("2024-03-09T05:00:00Z"), source_minutes=60
        )
        self.assertEqual(result.frame.iloc[0].high, source.high.max())
        self.assertEqual(result.frame.iloc[0].unexpected_closed_interval_bars, 1)

    def test_dxy_unverified_policy_excludes_no_weekly_hours(self):
        expected = md.expected_tradable_intervals(
            dt.date(2024, 3, 9), source_minutes=60, session_policy="dxy_unverified"
        )
        self.assertEqual(len(expected), 24)
        partial = indexed_rates(expected[0], 23, "1h")
        result = md.construct_new_york_daily(
            partial,
            as_of_utc=pd.Timestamp("2024-03-10T05:00:00Z"),
            source_minutes=60,
            session_policy="dxy_unverified",
        )
        self.assertTrue(result.frame.empty)
        self.assertTrue(result.report.by_code("INCOMPLETE_NY_DAY_COVERAGE"))

    def test_fx_weekly_schedule_shifts_with_dst(self):
        winter = md.expected_tradable_intervals(dt.date(2024, 1, 7), source_minutes=60)
        summer = md.expected_tradable_intervals(dt.date(2024, 7, 7), source_minutes=60)
        self.assertEqual(winter[0], pd.Timestamp("2024-01-07T22:00:00Z"))
        self.assertEqual(summer[0], pd.Timestamp("2024-07-07T21:00:00Z"))


class H4ValidationTests(unittest.TestCase):
    def build_native(self, source, anchor, as_of):
        starts = source.index[
            (source.index.minute == 0) & (((source.index.hour - anchor) % 4) == 0)
        ]
        rows = []
        for start in starts:
            expected = pd.date_range(start, periods=4, freq="1h", tz="UTC")
            if expected[-1] + pd.Timedelta(hours=1) > as_of or not expected.isin(source.index).all():
                continue
            group = source.loc[expected]
            rows.append({
                "time_utc": start,
                "open": group.iloc[0].open,
                "high": group.high.max(),
                "low": group.low.min(),
                "close": group.iloc[-1].close,
                "tick_volume": group.tick_volume.sum(),
                "spread": group.iloc[-1].spread,
                "real_volume": group.real_volume.sum(),
            })
        return pd.DataFrame(rows).set_index("time_utc")

    def test_clear_anchor_zero(self):
        source = indexed_rates("2024-02-25T00:00:00Z", 24 * 240, "1h")
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(source, 0, as_of)
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=24, require_dst_coverage=True
        )
        self.assertEqual(result.status, "validated")
        self.assertEqual(result.resolved_anchor_utc_hour, 0)

    def test_clear_anchor_one(self):
        source = indexed_rates("2024-02-25T01:00:00Z", 24 * 240, "1h")
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(source, 1, as_of)
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=24, require_dst_coverage=True
        )
        self.assertEqual(result.status, "validated")
        self.assertEqual(result.resolved_anchor_utc_hour, 1)

    def test_ohlc_mismatch_prevents_validation(self):
        source = indexed_rates("2024-02-25T00:00:00Z", 24 * 240, "1h")
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(source, 0, as_of)
        native.loc[native.index[10], "high"] += 0.001
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=24, require_dst_coverage=True
        )
        self.assertEqual(result.status, "unresolved")

    def test_insufficient_coverage_unresolved(self):
        source = indexed_rates("2024-01-01T00:00:00Z", 48, "1h")
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(source, 0, as_of)
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=24, require_dst_coverage=False
        )
        self.assertEqual(result.status, "unresolved")

    def test_missing_source_is_reported(self):
        source = indexed_rates("2024-01-01T00:00:00Z", 200, "1h")
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(source, 0, as_of)
        source = source.drop(source.index[8])
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=1, minimum_coverage=1.0, require_dst_coverage=False
        )
        candidate = next(item for item in result.candidates if item.anchor_utc_hour == 0)
        self.assertGreater(candidate.missing_source_candles, 0)
        self.assertEqual(candidate.missing_comparisons, 1)

    def test_minimum_uses_actual_matches_not_native_count(self):
        source = indexed_rates("2024-01-01T00:00:00Z", 120, "1h")
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(source, 0, as_of)
        source = source.drop(source.index[8:16])
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=len(native) - 1, minimum_coverage=0.5, require_dst_coverage=False
        )
        candidate = next(item for item in result.candidates if item.anchor_utc_hour == 0)
        self.assertGreaterEqual(candidate.native_candles, len(native) - 1)
        self.assertLess(candidate.compared, len(native) - 1)
        self.assertLess(candidate.matched, len(native) - 1)
        self.assertFalse(candidate.valid)
        self.assertEqual(result.status, "unresolved")

    def test_partial_h4_window_does_not_inflate_comparisons(self):
        source = indexed_rates("2024-01-01T00:00:00Z", 10, "1h")
        as_of = pd.Timestamp("2024-01-01T10:00:00Z")
        native = self.build_native(indexed_rates("2024-01-01T00:00:00Z", 12, "1h"), 0, as_of)
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=3, minimum_coverage=0.5, require_dst_coverage=False
        )
        candidate = next(item for item in result.candidates if item.anchor_utc_hour == 0)
        self.assertEqual(candidate.reconstructed_candles, 2)
        self.assertEqual(candidate.compared, 2)
        self.assertEqual(result.status, "unresolved")

    def test_volume_mismatch_is_independent_and_informational(self):
        source = indexed_rates("2024-01-01T00:00:00Z", 120, "1h")
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(source, 0, as_of)
        native["tick_volume"] += 1
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=24, minimum_coverage=1.0, require_dst_coverage=False
        )
        candidate = next(item for item in result.candidates if item.anchor_utc_hour == 0)
        self.assertEqual(result.status, "validated")
        self.assertEqual(candidate.ohlc_mismatches, 0)
        self.assertGreater(candidate.volume_mismatches, 0)
        self.assertEqual(candidate.volume_comparison_status, "mismatched_informational")
        tick_result = next(item for item in candidate.volume_comparisons if item.native_field == "tick_volume")
        self.assertFalse(tick_result.validation_blocking)

    def test_unavailable_volume_field_is_not_claimed_as_match(self):
        source = indexed_rates("2024-01-01T00:00:00Z", 120, "1h")
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(source, 0, as_of).drop(columns=["real_volume"])
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=24, minimum_coverage=1.0, require_dst_coverage=False
        )
        candidate = next(item for item in result.candidates if item.anchor_utc_hour == 0)
        real_result = next(item for item in candidate.volume_comparisons if item.native_field == "real_volume")
        self.assertEqual(real_result.status, "unavailable")
        self.assertEqual(real_result.compared, 0)

    def test_mixed_native_anchors_are_unresolved(self):
        source = indexed_rates("2024-02-25T00:00:00Z", 24 * 240, "1h")
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native0 = self.build_native(source, 0, as_of)
        stray = self.build_native(source, 1, as_of).iloc[[10]]
        native = pd.concat([native0, stray]).sort_index()
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=24, minimum_coverage=0.95, require_dst_coverage=True
        )
        self.assertEqual(result.status, "unresolved")

    def test_ambiguous_flat_market_remains_unresolved(self):
        source = indexed_rates("2024-01-01T00:00:00Z", 200, "1h", flat=True)
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native0 = self.build_native(source, 0, as_of)
        native1 = self.build_native(source, 1, as_of)
        native = pd.concat([native0, native1]).sort_index()
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=10, minimum_coverage=0.9, require_dst_coverage=False
        )
        self.assertEqual(result.status, "unresolved")
        self.assertIsNone(result.resolved_anchor_utc_hour)

    def test_verified_weekend_closure_only_exclusion_leaves_denominator(self):
        full = indexed_rates("2024-01-05T16:00:00Z", 64, "1h")
        as_of = full.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(full, 0, as_of)
        open_mask = md._weekly_session_open_mask(full.index, "fx_new_york_week")
        source = full.loc[open_mask]
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=1, minimum_coverage=1.0, require_dst_coverage=False,
            session_policy="fx_new_york_week",
        )
        candidate = next(item for item in result.candidates if item.anchor_utc_hour == 0)
        self.assertGreater(candidate.verified_closure_exclusions, 0)
        self.assertEqual(candidate.unexpected_missing_candles, 0)
        self.assertEqual(candidate.eligible_denominator, candidate.native_candles - candidate.verified_closure_exclusions)
        self.assertEqual(candidate.coverage, 1.0)

    def test_unexpected_weekday_gap_remains_denominator_failure(self):
        full = indexed_rates("2024-01-08T00:00:00Z", 48, "1h")
        as_of = full.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(full, 0, as_of)
        source = full.drop(pd.Timestamp("2024-01-08T08:00:00Z"))
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=1, minimum_coverage=1.0, require_dst_coverage=False,
            session_policy="fx_new_york_week",
        )
        candidate = next(item for item in result.candidates if item.anchor_utc_hour == 0)
        self.assertEqual(candidate.verified_closure_exclusions, 0)
        self.assertEqual(candidate.unexpected_missing_candles, 1)
        self.assertLess(candidate.coverage, 1.0)
        self.assertFalse(candidate.valid)

    def test_dxy_unknown_session_with_complete_constituents_compares(self):
        source = indexed_rates("2024-01-07T20:00:00Z", 12, "1h")
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(source, 0, as_of)
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.001, as_of_utc=as_of,
            minimum_matches=1, minimum_coverage=1.0, require_dst_coverage=False,
            session_policy="dxy_unverified",
        )
        candidate = next(item for item in result.candidates if item.anchor_utc_hour == 0)
        self.assertEqual(candidate.compared, candidate.native_candles)
        self.assertEqual(candidate.unknown_session_comparable_candles, candidate.native_candles)
        self.assertEqual(candidate.unknown_session_missing_candles, 0)
        self.assertEqual(candidate.coverage, 1.0)

    def test_dxy_unknown_session_missing_constituent_fails_coverage(self):
        full = indexed_rates("2024-01-07T20:00:00Z", 12, "1h")
        as_of = full.index[-1] + pd.Timedelta(hours=1)
        native = self.build_native(full, 0, as_of)
        source = full.drop(full.index[1])
        result = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.001, as_of_utc=as_of,
            minimum_matches=1, minimum_coverage=1.0, require_dst_coverage=False,
            session_policy="dxy_unverified",
        )
        candidate = next(item for item in result.candidates if item.anchor_utc_hour == 0)
        self.assertEqual(candidate.verified_closure_exclusions, 0)
        self.assertEqual(candidate.unknown_session_missing_candles, 1)
        self.assertLess(candidate.coverage, 1.0)


class OtherIntegrityTests(unittest.TestCase):
    def test_cross_symbol_alignment(self):
        a = indexed_rates("2024-01-01T00:00:00Z", 3, "1min")
        b = a.drop(a.index[1])
        result = md.cross_symbol_alignment({"EURUSD": a, "DXY": b})
        self.assertEqual(result["status"], "misaligned")
        self.assertEqual(result["symbols"]["DXY"]["missing_from_union"], 1)

    def test_empty_requested_symbol_remains_visible(self):
        a = indexed_rates("2024-01-01T00:00:00Z", 3, "1min")
        result = md.cross_symbol_alignment({"EURUSD": a, "DXY": md._empty_rates()})
        self.assertEqual(result["status"], "misaligned")
        self.assertEqual(result["missing_or_empty_symbols"], ["DXY"])
        self.assertFalse(result["symbols"]["DXY"]["available"])

    def test_stale_tick_detection(self):
        as_of = pd.Timestamp("2024-01-01T00:10:00Z")
        tick_msc = int(pd.Timestamp("2024-01-01T00:00:00Z").timestamp() * 1000)
        self.assertTrue(md.tick_is_stale(tick_msc, as_of_utc=as_of, stale_after_seconds=300))

    def test_future_tick_is_not_fresh(self):
        as_of = pd.Timestamp("2024-01-01T00:00:00Z")
        tick_msc = int(pd.Timestamp("2024-01-01T00:00:01Z").timestamp() * 1000)
        self.assertTrue(md.tick_is_stale(tick_msc, as_of_utc=as_of, stale_after_seconds=300))

    def test_stale_latest_m1_detection(self):
        source = indexed_rates("2024-01-01T00:00:00Z", 1, "1min")
        diagnostic, report = md.latest_m1_diagnostic(
            source,
            as_of_utc=pd.Timestamp("2024-01-01T00:20:00Z"),
            stale_after_seconds=900,
            symbol="EURUSDm",
        )
        self.assertTrue(diagnostic["stale"])
        self.assertTrue(report.by_code("STALE_LATEST_M1"))

    def test_h1_half_hour_timestamp_is_rejected(self):
        raw = indexed_rates("2024-01-01T10:30:00Z", 1, "1h").reset_index().rename(columns={"time_utc": "time"})
        result = md.normalize_rates(
            raw, timeframe_minutes=60, as_of_utc=pd.Timestamp("2024-01-01T12:00:00Z"), timeframe="h1"
        )
        self.assertTrue(result.normalized.empty)
        self.assertTrue(result.report.by_code("MISALIGNED_BAR_TIMESTAMP"))

    def test_native_h4_nonzero_anchor_survives_normalization(self):
        raw = indexed_rates("2024-01-01T01:00:00Z", 3, "4h").reset_index().rename(columns={"time_utc": "time"})
        result = md.normalize_rates(
            raw, timeframe_minutes=240, as_of_utc=pd.Timestamp("2024-01-02T00:00:00Z"), timeframe="h4"
        )
        self.assertEqual(len(result.normalized), 3)
        self.assertFalse(result.report.by_code("MISALIGNED_BAR_TIMESTAMP"))

    def test_positive_and_negative_infinity_are_rejected(self):
        for value in (math.inf, -math.inf):
            rows = m1_rows(count=3)
            rows[1]["tick_volume"] = value
            result = md.normalize_rates(
                rate_frame(rows), timeframe_minutes=1, as_of_utc=pd.Timestamp("2024-01-01T00:03:00Z")
            )
            self.assertEqual(len(result.normalized), 2)
            self.assertTrue(result.report.by_code("NON_FINITE_RATE_VALUE"))

    def test_absent_m3_window_is_explicit(self):
        rows = m1_rows(start="2024-01-01T00:00:00Z") + m1_rows(start="2024-01-01T00:06:00Z")
        result = md.aggregate_m1_to_m3(rate_frame(rows), as_of_utc=pd.Timestamp("2024-01-01T00:09:00Z"))
        self.assertTrue(result.report.by_code("ABSENT_M3_WINDOW"))

    def test_unavailable_symbol_reported_without_selection(self):
        class FakeApi:
            @staticmethod
            def symbol_info(symbol):
                return None

            @staticmethod
            def symbol_select(symbol, selected):
                raise AssertionError("symbol_select should not be called for missing symbols")

        result, report = md.inspect_symbols(FakeApi(), {"DXY": "DXYm"}, allow_symbol_select=False)
        self.assertIsNone(result["DXY"])
        self.assertTrue(report.by_code("UNAVAILABLE_SYMBOL"))

    def test_invisible_symbol_not_selected_when_disabled(self):
        class FakeApi:
            @staticmethod
            def symbol_info(symbol):
                return SimpleNamespace(visible=False, point=0.1, digits=1)

            @staticmethod
            def symbol_select(symbol, selected):
                raise AssertionError("symbol_select must remain disabled")

        _, report = md.inspect_symbols(FakeApi(), {"DXY": "DXYm"}, allow_symbol_select=False)
        self.assertTrue(report.by_code("SYMBOL_NOT_VISIBLE"))

    def test_missing_point_size_is_explicit(self):
        class FakeApi:
            @staticmethod
            def symbol_info(symbol):
                return SimpleNamespace(visible=True, point=0, digits=5)

        result, report = md.inspect_symbols(FakeApi(), {"EURUSD": "EURUSDm"}, allow_symbol_select=False)
        self.assertEqual(result["EURUSD"]["point"], 0)
        self.assertTrue(report.by_code("INVALID_POINT_SIZE"))

    def test_quote_newer_than_as_of_is_reported_and_zero_threshold_respected(self):
        tick_time = pd.Timestamp("2024-01-01T00:00:01Z")
        fake_mt5 = SimpleNamespace(
            symbol_info_tick=lambda symbol: SimpleNamespace(
                time=int(tick_time.timestamp()), time_msc=int(tick_time.timestamp() * 1000), bid=1.1, ask=1.1001
            ),
            symbol_info=lambda symbol: SimpleNamespace(point=0.00001),
        )
        with patch.object(md, "mt5", fake_mt5):
            quote, report = md.quote_diagnostic(
                "EURUSDm", as_of_utc=pd.Timestamp("2024-01-01T00:00:00Z"), stale_after_seconds=0
            )
        self.assertTrue(quote["stale"])
        self.assertTrue(quote["newer_than_as_of"])
        self.assertTrue(report.by_code("QUOTE_NEWER_THAN_AS_OF"))

    def test_fetch_rates_counts_completed_after_current_exclusion(self):
        rows = m1_rows(count=3)
        fake_mt5 = SimpleNamespace(
            TIMEFRAME_M1=1, TIMEFRAME_H1=60, TIMEFRAME_H4=240,
            copy_rates_from_pos=lambda symbol, timeframe, start, bars: rows,
        )
        with patch.object(md, "mt5", fake_mt5):
            result = md.fetch_rates(
                "EURUSDm", "m1", bars=3, as_of_utc=pd.Timestamp("2024-01-01T00:02:30Z")
            )
        issue = result.report.by_code("INSUFFICIENT_HISTORY")[0]
        self.assertEqual(issue.details["returned_raw"], 3)
        self.assertEqual(issue.details["completed_valid"], 2)

    def test_cli_handles_missing_spread_and_prints_h4_volume(self):
        quote_out = io.StringIO()
        with redirect_stdout(quote_out):
            check_data._print_quotes({"EURUSD": {
                "time_msc_utc": pd.Timestamp("2024-01-01T00:00:00Z"), "bid": 1.1, "ask": 1.1,
                "spread_points": None, "stale": False, "newer_than_as_of": False,
            }})
        self.assertIn("spread=unavailable", quote_out.getvalue())

        source = indexed_rates("2024-01-01T00:00:00Z", 120, "1h")
        as_of = source.index[-1] + pd.Timedelta(hours=1)
        native, _ = md.reconstruct_h4(source, anchor_utc_hour=0, source_minutes=60, as_of_utc=as_of)
        native["tick_volume"] += 1
        validation = md.validate_h4_boundaries(
            native, source, source_minutes=60, point=0.00001, as_of_utc=as_of,
            minimum_matches=24, minimum_coverage=1.0, require_dst_coverage=False,
        )
        h4_out = io.StringIO()
        with redirect_stdout(h4_out):
            check_data._print_h4({"EURUSD": validation})
        self.assertIn("volume=mismatched_informational", h4_out.getvalue())
        self.assertIn("policy=informational/non-blocking", h4_out.getvalue())

    def test_stage1_module_contains_no_prohibited_trade_calls(self):
        tree = ast.parse((SCRIPTS / "mt5_data.py").read_text(encoding="utf-8"))
        forbidden = {
            "order_send", "order_check", "orders_get", "positions_get",
            "history_orders_get", "history_deals_get",
        }
        for script in ("mt5_data.py", "check_data.py"):
            text = (SCRIPTS / script).read_text(encoding="utf-8")
            script_tree = ast.parse(text)
            calls = {
                node.func.attr
                for node in ast.walk(script_tree)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            }
            self.assertTrue(forbidden.isdisjoint(calls))
            self.assertNotIn("TRADE_ACTION_", text)


if __name__ == "__main__":
    unittest.main()

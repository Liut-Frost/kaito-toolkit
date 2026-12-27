"""Closed candles, full-record duplicates, and gap records."""

from __future__ import annotations

import json
import random
import unittest
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from kaito_baseline import (
    DuplicateConflict,
    Gap,
    load_bars,
    load_bars_result,
    parse_utc,
)
from kaito_baseline.bars import BarsError

_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "bars_utc.json"
_DURATION = timedelta(minutes=5)
_AS_OF = parse_utc("2026-01-05T00:05:00Z")


def _row(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "broker_symbol": "EURUSD.s",
        "timeframe": "5min",
        "open_time": "2026-01-05T00:00:00Z",
        "close_time": "2026-01-05T00:05:00Z",
        "open": Decimal("1.1000"),
        "high": Decimal("1.1010"),
        "low": Decimal("1.0990"),
        "close": Decimal("1.1005"),
        "volume": 10,
        "spread": 6,
        "source_id": "a",
    }
    base.update(overrides)
    return base


def _fixture_rows() -> tuple[dict[str, object], list[dict[str, object]]]:
    payload = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    rows: list[dict[str, object]] = []
    for raw in payload["rows"]:
        row = dict(raw)
        for key in ("open", "high", "low", "close"):
            row[key] = Decimal(row[key])
        rows.append(row)
    return payload, rows


class BarTests(unittest.TestCase):
    def test_fixture_keeps_closed_bars_and_one_gap(self) -> None:
        payload, rows = _fixture_rows()
        self.assertEqual(payload["duration_seconds"], 300)
        self.assertEqual(payload["as_of"], "2026-01-05T00:20:00Z")
        as_of = parse_utc(payload["as_of"])
        frame = load_bars(
            rows,
            duration=timedelta(seconds=payload["duration_seconds"]),
            as_of=as_of,
        )
        self.assertEqual(
            [(candle.open_time, candle.source_id) for candle in frame.candles],
            [
                (parse_utc("2026-01-05T00:00:00Z"), "a"),
                (parse_utc("2026-01-05T00:05:00Z"), "m"),
                (parse_utc("2026-01-05T00:15:00Z"), "c"),
            ],
        )
        self.assertTrue(
            all(candle.broker_symbol == "EURUSD.s" for candle in frame.candles)
        )
        self.assertTrue(
            all(candle.analytical_symbol == "EURUSD" for candle in frame.candles)
        )
        self.assertEqual(frame.candles[0].extra("volume"), Decimal("10"))
        self.assertEqual(frame.candles[0].extra("spread"), Decimal("6"))
        self.assertEqual(frame.candles[1].extra("tick_volume"), Decimal("42"))
        self.assertFalse(frame.candles[0].has_extra("tick_volume"))
        self.assertEqual(len(frame.gaps), 1)
        gap = frame.gaps[0]
        self.assertEqual(gap.start, parse_utc("2026-01-05T00:10:00Z"))
        self.assertEqual(gap.end, parse_utc("2026-01-05T00:15:00Z"))
        self.assertEqual(gap.broker_symbol, "EURUSD.s")
        self.assertEqual(
            set(Gap.__dataclass_fields__),
            {"broker_symbol", "timeframe", "start", "end"},
        )
        self.assertFalse(
            any(
                candle.open_time == parse_utc("2026-01-05T00:10:00Z")
                for candle in frame.candles
            )
        )
        self.assertFalse(
            any(candle.close_time > as_of for candle in frame.candles)
        )
        report = frame.coverage
        self.assertEqual(report.broker_symbol, "EURUSD.s")
        self.assertEqual(report.analytical_symbol, "EURUSD")
        self.assertEqual(report.timeframe, "5min")
        self.assertEqual(report.closed_count, 3)
        self.assertEqual(report.first_open, parse_utc("2026-01-05T00:00:00Z"))
        self.assertEqual(report.last_close, parse_utc("2026-01-05T00:20:00Z"))
        self.assertEqual(report.gap_count, 1)
        self.assertEqual(report.identical_duplicate_count, 1)
        self.assertEqual(report.conflict_count, 0)
        self.assertEqual(report.forming_count, 1)
        self.assertEqual(frame.forming_count, 1)
        result = load_bars_result(
            rows,
            duration=timedelta(seconds=payload["duration_seconds"]),
            as_of=as_of,
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.conflict_count, 0)
        self.assertIsNotNone(result.frame)

    def test_bar_is_visible_at_its_close_and_hidden_one_second_earlier(self) -> None:
        close = parse_utc("2026-01-05T00:05:00Z")
        visible = load_bars([_row()], duration=_DURATION, as_of=close)
        self.assertEqual(len(visible.candles), 1)
        self.assertEqual(visible.forming_count, 0)
        hidden = load_bars(
            [_row()],
            duration=_DURATION,
            as_of=close - timedelta(seconds=1),
        )
        self.assertEqual(hidden.candles, ())
        self.assertEqual(hidden.forming_count, 1)
        self.assertEqual(hidden.coverage.closed_count, 0)
        self.assertEqual(hidden.coverage.forming_count, 1)

    def test_event_time_and_availability_time_are_candle_fields(self) -> None:
        candle = load_bars([_row()], duration=_DURATION, as_of=_AS_OF).candles[0]
        self.assertEqual(candle.event_time, candle.open_time)
        self.assertEqual(candle.availability_time, candle.close_time)
        self.assertEqual(candle.open_time.utcoffset(), timedelta(0))
        self.assertEqual(candle.close_time.utcoffset(), timedelta(0))

    def test_two_equal_records_collapse_to_one_candle(self) -> None:
        frame = load_bars(
            [_row(source_id="b"), _row(source_id="a")],
            duration=_DURATION,
            as_of=_AS_OF,
        )
        self.assertEqual(len(frame.candles), 1)
        self.assertEqual(frame.candles[0].source_id, "a")
        self.assertEqual(frame.identical_duplicate_count, 1)
        self.assertEqual(frame.coverage.identical_duplicate_count, 1)
        self.assertEqual(frame.coverage.conflict_count, 0)

    def test_three_equal_records_count_two_extras(self) -> None:
        frame = load_bars(
            [_row(source_id="c"), _row(source_id="b"), _row(source_id="a")],
            duration=_DURATION,
            as_of=_AS_OF,
        )
        self.assertEqual(len(frame.candles), 1)
        self.assertEqual(frame.candles[0].source_id, "a")
        self.assertEqual(frame.identical_duplicate_count, 2)

    def test_minimum_source_id_is_lexicographic(self) -> None:
        frame = load_bars(
            [_row(source_id="source-2"), _row(source_id="source-10")],
            duration=_DURATION,
            as_of=_AS_OF,
        )
        self.assertEqual(frame.candles[0].source_id, "source-10")

    def test_source_id_does_not_make_records_unequal(self) -> None:
        frame = load_bars(
            [_row(source_id="feed-b"), _row(source_id="feed-a")],
            duration=_DURATION,
            as_of=_AS_OF,
        )
        self.assertEqual(len(frame.candles), 1)
        self.assertEqual(frame.identical_duplicate_count, 1)

    def test_different_volume_raises(self) -> None:
        rows = [_row(volume=100), _row(source_id="b", volume=101)]
        self._assert_conflict(rows, "volume")

    def test_different_spread_raises(self) -> None:
        rows = [_row(spread=6), _row(source_id="b", spread=7)]
        self._assert_conflict(rows, "spread")

    def test_one_sided_spread_raises(self) -> None:
        bare = _row(source_id="b")
        del bare["spread"]
        self._assert_conflict([_row(spread=6), bare], "spread")

    def test_none_volume_is_not_zero(self) -> None:
        self._assert_conflict(
            [_row(volume=None), _row(source_id="b", volume=0)],
            "volume",
        )

    def test_one_sided_or_different_extra_field_raises(self) -> None:
        self._assert_conflict(
            [_row(note="left"), _row(source_id="b", note="right")],
            "note",
        )
        bare = _row(source_id="b")
        self._assert_conflict([_row(note="left"), bare], "note")

    def test_equal_subset_inside_a_conflict_is_not_collapsed(self) -> None:
        rows = [
            _row(source_id="a", volume=10),
            _row(source_id="b", volume=10),
            _row(source_id="c", volume=11),
            _row(
                broker_symbol="GBPUSD.s",
                source_id="g",
                open_time="2026-01-05T00:00:00Z",
            ),
        ]
        with self.assertRaises(DuplicateConflict):
            load_bars(rows, duration=_DURATION, as_of=_AS_OF)
        result = load_bars_result(rows, duration=_DURATION, as_of=_AS_OF)
        self.assertFalse(result.ok)
        self.assertIsNone(result.frame)
        self.assertEqual(result.conflict_count, 1)
        self.assertEqual(result.conflicts[0].broker_symbol, "EURUSD.s")

    def test_integer_and_decimal_same_magnitude_collapse(self) -> None:
        frame = load_bars(
            [_row(volume=10), _row(source_id="b", volume=Decimal("10.0"))],
            duration=_DURATION,
            as_of=_AS_OF,
        )
        self.assertEqual(len(frame.candles), 1)
        self.assertEqual(frame.identical_duplicate_count, 1)

    def test_gap_bounds_follow_open_times_and_carry_no_price(self) -> None:
        rows = [
            _row(
                open_time="2026-01-05T00:00:00Z",
                close_time="2026-01-05T00:04:00Z",
            ),
            _row(
                source_id="b",
                open_time="2026-01-05T00:15:00Z",
                close_time="2026-01-05T00:19:00Z",
            ),
        ]
        frame = load_bars(
            rows,
            duration=_DURATION,
            as_of=parse_utc("2026-01-05T00:19:00Z"),
        )
        self.assertEqual(len(frame.candles), 2)
        self.assertEqual(len(frame.gaps), 1)
        self.assertEqual(frame.gaps[0].start, parse_utc("2026-01-05T00:05:00Z"))
        self.assertEqual(frame.gaps[0].end, parse_utc("2026-01-05T00:15:00Z"))
        self.assertFalse(hasattr(frame.gaps[0], "open"))
        self.assertFalse(hasattr(frame.gaps[0], "close"))

    def test_equal_or_shorter_step_is_not_a_gap(self) -> None:
        adjacent = [
            _row(),
            _row(
                source_id="b",
                open_time="2026-01-05T00:05:00Z",
                close_time="2026-01-05T00:10:00Z",
            ),
        ]
        exact = load_bars(
            adjacent,
            duration=_DURATION,
            as_of=parse_utc("2026-01-05T00:10:00Z"),
        )
        self.assertEqual(exact.gaps, ())
        overlap = [
            _row(close_time="2026-01-05T00:04:00Z"),
            _row(
                source_id="b",
                open_time="2026-01-05T00:04:00Z",
                close_time="2026-01-05T00:08:00Z",
            ),
        ]
        shorter = load_bars(
            overlap,
            duration=_DURATION,
            as_of=parse_utc("2026-01-05T00:08:00Z"),
        )
        self.assertEqual(shorter.gaps, ())
        self.assertEqual(len(shorter.candles), 2)

    def test_duration_is_supplied_by_the_caller(self) -> None:
        rows = [
            _row(),
            _row(
                source_id="b",
                open_time="2026-01-05T00:15:00Z",
                close_time="2026-01-05T00:20:00Z",
            ),
        ]
        as_of = parse_utc("2026-01-05T00:20:00Z")
        wide = load_bars(rows, duration=timedelta(minutes=15), as_of=as_of)
        narrow = load_bars(rows, duration=timedelta(minutes=5), as_of=as_of)
        self.assertEqual(wide.gaps, ())
        self.assertEqual(len(narrow.gaps), 1)

    def test_shuffled_equal_inputs_have_one_order(self) -> None:
        rows = [
            _row(
                broker_symbol="ZZZZZZ",
                timeframe="b",
                open_time="2026-01-05T00:00:00Z",
                close_time="2026-01-05T00:05:00Z",
                source_id="z",
            ),
            _row(
                broker_symbol="ZZZZZZ",
                timeframe="b",
                open_time="2026-01-05T00:00:00Z",
                close_time="2026-01-05T00:05:00Z",
                source_id="a",
            ),
            _row(
                broker_symbol="AAAUSD",
                timeframe="b",
                open_time="2026-01-05T00:00:00Z",
                close_time="2026-01-05T00:10:00Z",
                source_id="z",
            ),
            _row(
                broker_symbol="EURUSD.s",
                timeframe="a",
                open_time="2026-01-05T00:00:00Z",
                close_time="2026-01-05T00:10:00Z",
                source_id="z",
            ),
            _row(
                broker_symbol="EURUSD.s",
                timeframe="b",
                open_time="2026-01-05T00:00:00Z",
                close_time="2026-01-05T00:10:00Z",
                source_id="z",
            ),
            _row(
                broker_symbol="MMMMMM",
                timeframe="b",
                open_time="2026-01-05T00:02:00Z",
                close_time="2026-01-05T00:10:00Z",
                source_id="z",
            ),
            _row(
                broker_symbol="MMMMMM",
                timeframe="b",
                open_time="2026-01-05T00:00:00Z",
                close_time="2026-01-05T00:12:00Z",
                source_id="z",
            ),
        ]
        expected = [
            ("ZZZZZZ", "b", "2026-01-05T00:00:00Z", "a"),
            ("AAAUSD", "b", "2026-01-05T00:00:00Z", "z"),
            ("EURUSD.s", "a", "2026-01-05T00:00:00Z", "z"),
            ("EURUSD.s", "b", "2026-01-05T00:00:00Z", "z"),
            ("MMMMMM", "b", "2026-01-05T00:02:00Z", "z"),
            ("MMMMMM", "b", "2026-01-05T00:00:00Z", "z"),
        ]
        as_of = parse_utc("2026-01-05T00:12:00Z")
        seen = []
        for seed in (1, 2, 3):
            shuffled = list(rows)
            random.Random(seed).shuffle(shuffled)
            frame = load_bars(shuffled, duration=timedelta(hours=1), as_of=as_of)
            identity = [
                (
                    candle.broker_symbol,
                    candle.timeframe,
                    candle.open_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    candle.source_id,
                )
                for candle in frame.candles
            ]
            seen.append(identity)
        self.assertEqual(seen[0], expected)
        self.assertEqual(seen[1], expected)
        self.assertEqual(seen[2], expected)

    def test_broker_symbols_stay_separate_and_unmodified(self) -> None:
        samples = [
            ("EURUSD.s", "EURUSD"),
            ("EURUSDm", "EURUSD"),
            ("USDJPY", "USDJPY"),
            ("XAUUSD", "XAUUSD"),
            ("NAS100", "NAS100"),
        ]
        for broker, analytical in samples:
            original = _row(broker_symbol=broker, source_id=broker)
            frame = load_bars([original], duration=_DURATION, as_of=_AS_OF)
            self.assertEqual(original["broker_symbol"], broker)
            candle = frame.candles[0]
            self.assertEqual(candle.broker_symbol, broker)
            self.assertEqual(candle.analytical_symbol, analytical)

        paired = load_bars(
            [
                _row(broker_symbol="EURUSD.s", source_id="s"),
                _row(broker_symbol="EURUSDm", source_id="m"),
            ],
            duration=_DURATION,
            as_of=_AS_OF,
        )
        self.assertEqual(
            [candle.broker_symbol for candle in paired.candles],
            ["EURUSD.s", "EURUSDm"],
        )
        self.assertEqual(len(paired.series), 2)
        self.assertEqual(
            {item.broker_symbol for item in paired.series},
            {"EURUSD.s", "EURUSDm"},
        )
        self.assertTrue(
            all(item.analytical_symbol == "EURUSD" for item in paired.series)
        )
        with self.assertRaises(BarsError):
            _ = paired.coverage

    def test_close_time_must_be_after_open_time(self) -> None:
        with self.assertRaises(BarsError):
            load_bars(
                [_row(close_time="2026-01-05T00:00:00Z")],
                duration=_DURATION,
                as_of=_AS_OF,
            )
        with self.assertRaises(BarsError):
            load_bars(
                [_row(close_time="2026-01-04T23:59:00Z")],
                duration=_DURATION,
                as_of=_AS_OF,
            )

    def test_missing_required_field_raises(self) -> None:
        row = _row()
        del row["high"]
        with self.assertRaises(BarsError):
            load_bars([row], duration=_DURATION, as_of=_AS_OF)

    def test_non_finite_ohlc_is_rejected(self) -> None:
        values = (
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
            Decimal("sNaN"),
            float("nan"),
            float("inf"),
            float("-inf"),
        )
        for field in ("open", "high", "low", "close"):
            for value in values:
                with self.subTest(field=field, value=value):
                    with self.assertRaises(BarsError) as caught:
                        load_bars(
                            [_row(**{field: value})],
                            duration=_DURATION,
                            as_of=_AS_OF,
                        )
                    self.assertIn("finite", str(caught.exception))
        with self.assertRaises(BarsError):
            load_bars_result(
                [_row(open=Decimal("NaN"))],
                duration=_DURATION,
                as_of=_AS_OF,
            )

    def test_inconsistent_ohlc_is_rejected(self) -> None:
        cases = {
            "high below low": _row(
                open=Decimal("1"),
                high=Decimal("0.9"),
                low=Decimal("1.1"),
                close=Decimal("1"),
            ),
            "high below open": _row(
                open=Decimal("1.2"),
                high=Decimal("1.0"),
                low=Decimal("0.9"),
                close=Decimal("1.0"),
            ),
            "high below close": _row(
                open=Decimal("1.0"),
                high=Decimal("1.0"),
                low=Decimal("0.9"),
                close=Decimal("1.1"),
            ),
            "low above open": _row(
                open=Decimal("1.0"),
                high=Decimal("1.2"),
                low=Decimal("1.1"),
                close=Decimal("1.2"),
            ),
            "low above close": _row(
                open=Decimal("1.2"),
                high=Decimal("1.2"),
                low=Decimal("1.1"),
                close=Decimal("1.0"),
            ),
        }
        for name, row in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(BarsError) as caught:
                    load_bars([row], duration=_DURATION, as_of=_AS_OF)
                self.assertIn("inconsistent", str(caught.exception))

    def test_ohlc_equality_boundaries_are_accepted(self) -> None:
        cases = (
            _row(
                open=Decimal("1"),
                high=Decimal("1"),
                low=Decimal("1"),
                close=Decimal("1"),
            ),
            _row(
                open=Decimal("0"),
                high=Decimal("0"),
                low=Decimal("0"),
                close=Decimal("0"),
            ),
            _row(
                open=Decimal("-1"),
                high=Decimal("-1"),
                low=Decimal("-1"),
                close=Decimal("-1"),
            ),
            _row(
                open=Decimal("-2"),
                high=Decimal("-1"),
                low=Decimal("-3"),
                close=Decimal("-1.5"),
            ),
            _row(
                open=Decimal("1.2"),
                high=Decimal("1.2"),
                low=Decimal("1.0"),
                close=Decimal("1.1"),
            ),
            _row(
                open=Decimal("1.0"),
                high=Decimal("1.2"),
                low=Decimal("1.0"),
                close=Decimal("1.1"),
            ),
            _row(
                open=Decimal("1.0"),
                high=Decimal("1.2"),
                low=Decimal("0.9"),
                close=Decimal("1.2"),
            ),
            _row(
                open=Decimal("1.1"),
                high=Decimal("1.2"),
                low=Decimal("1.0"),
                close=Decimal("1.0"),
            ),
        )
        for row in cases:
            with self.subTest(open=row["open"], high=row["high"], low=row["low"], close=row["close"]):
                candle = load_bars([row], duration=_DURATION, as_of=_AS_OF).candles[0]
                self.assertEqual(candle.open, row["open"])
                self.assertEqual(candle.high, row["high"])
                self.assertEqual(candle.low, row["low"])
                self.assertEqual(candle.close, row["close"])

    def test_non_finite_extra_fields_are_rejected(self) -> None:
        values = (
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
            float("nan"),
            float("inf"),
            float("-inf"),
        )
        for key in ("volume", "spread", "tick_volume"):
            for value in values:
                with self.subTest(key=key, value=value):
                    with self.assertRaises(BarsError) as caught:
                        load_bars(
                            [_row(**{key: value})],
                            duration=_DURATION,
                            as_of=_AS_OF,
                        )
                    self.assertIn("finite", str(caught.exception))
        frame = load_bars(
            [_row(volume=-1, spread=-3, tick_volume=0, note="NaN")],
            duration=_DURATION,
            as_of=_AS_OF,
        )
        candle = frame.candles[0]
        self.assertEqual(candle.extra("volume"), Decimal("-1"))
        self.assertEqual(candle.extra("spread"), Decimal("-3"))
        self.assertEqual(candle.extra("tick_volume"), Decimal("0"))
        self.assertEqual(candle.extra("note"), "NaN")

    def test_non_positive_duration_raises(self) -> None:
        with self.assertRaises(BarsError):
            load_bars([_row()], duration=timedelta(0), as_of=_AS_OF)

    def test_forming_duplicates_collapse_before_they_are_counted(self) -> None:
        as_of = parse_utc("2026-01-05T00:00:00Z")
        frame = load_bars(
            [_row(source_id="b"), _row(source_id="a")],
            duration=_DURATION,
            as_of=as_of,
        )
        self.assertEqual(frame.candles, ())
        self.assertEqual(frame.forming_count, 1)
        self.assertEqual(frame.identical_duplicate_count, 1)

    def _assert_conflict(self, rows: list[dict[str, object]], field: str) -> None:
        with self.assertRaises(DuplicateConflict) as caught:
            load_bars(rows, duration=_DURATION, as_of=_AS_OF)
        self.assertEqual(caught.exception.conflict_count, 1)
        self.assertEqual(caught.exception.conflicts[0].fields, (field,))
        result = load_bars_result(rows, duration=_DURATION, as_of=_AS_OF)
        self.assertFalse(result.ok)
        self.assertIsNone(result.frame)
        self.assertEqual(result.conflict_count, 1)
        self.assertEqual(result.conflicts[0].fields, (field,))


if __name__ == "__main__":
    unittest.main()

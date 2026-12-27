"""UTC storage and DST admission for Stage 2A."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from kaito_baseline import (
    AmbiguousLocalTime,
    NaiveTimestamp,
    NonexistentLocalTime,
    from_local,
    parse_utc,
    to_civil,
)

_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "bars_dst.json"
_ZONE = "America/New_York"


def _wall(text: str) -> datetime:
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is not None:
        raise AssertionError("fixture wall time must be naive")
    return parsed


class ClockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fixture = json.loads(_FIXTURE.read_text(encoding="utf-8"))

    def test_naive_datetime_is_rejected(self) -> None:
        with self.assertRaises(NaiveTimestamp):
            parse_utc(datetime(2026, 3, 8, 6, 30))

    def test_offsetless_utc_claim_is_rejected(self) -> None:
        with self.assertRaises(NaiveTimestamp):
            parse_utc("2026-03-08T06:30:00")

    def test_utc_instants_are_stored_unchanged(self) -> None:
        self.assertEqual(
            self.fixture["stored_instants"],
            ["2026-03-08T06:30:00Z", "2026-11-01T05:30:00Z"],
        )
        expected_clocks = [(6, 30), (5, 30)]
        for text, clock in zip(self.fixture["stored_instants"], expected_clocks):
            stored = parse_utc(text)
            plus = parse_utc(text.replace("Z", "+00:00"))
            self.assertEqual(stored, plus)
            self.assertEqual(stored.utcoffset(), timedelta(0))
            self.assertEqual((stored.hour, stored.minute), clock)
            self.assertEqual(stored, datetime(*_parts(text), tzinfo=timezone.utc))

    def test_spring_gap_is_rejected(self) -> None:
        gap = self.fixture["nonexistent"]
        self.assertEqual(gap["wall_time"], "2026-03-08T02:30:00")
        self.assertEqual(gap["zone"], _ZONE)
        wall = _wall(gap["wall_time"])
        with self.assertRaises(NonexistentLocalTime):
            from_local(wall, gap["zone"])

    def test_spring_gap_is_not_shifted_by_a_selector(self) -> None:
        wall = _wall("2026-03-08T02:30:00")
        for fold in (0, 1):
            with self.assertRaises(NonexistentLocalTime):
                from_local(wall, _ZONE, fold=fold)
        with self.assertRaises(NonexistentLocalTime):
            from_local(wall, _ZONE, offset=timedelta(hours=-4))
        with self.assertRaises(NonexistentLocalTime):
            from_local(wall, _ZONE, offset=timedelta(hours=-5))

    def test_ambiguous_time_without_a_selector_is_rejected(self) -> None:
        item = self.fixture["ambiguous"]
        self.assertEqual(item["wall_time"], "2026-11-01T01:30:00")
        self.assertEqual(item["zone"], _ZONE)
        with self.assertRaises(AmbiguousLocalTime):
            from_local(_wall(item["wall_time"]), item["zone"])

    def test_fold_selects_two_different_utc_instants(self) -> None:
        item = self.fixture["ambiguous"]
        self.assertEqual(item["fold_0"], "2026-11-01T05:30:00Z")
        self.assertEqual(item["fold_1"], "2026-11-01T06:30:00Z")
        wall = _wall(item["wall_time"])
        first = from_local(wall, item["zone"], fold=0)
        second = from_local(wall, item["zone"], fold=1)
        self.assertEqual(first, parse_utc(item["fold_0"]))
        self.assertEqual(second, parse_utc(item["fold_1"]))
        self.assertNotEqual(first, second)
        self.assertEqual(first.utcoffset(), timedelta(0))
        self.assertEqual(second.utcoffset(), timedelta(0))

    def test_matching_offset_selects_one_occurrence(self) -> None:
        wall = _wall("2026-11-01T01:30:00")
        daylight = from_local(wall, _ZONE, offset=timedelta(hours=-4))
        standard = from_local(wall, _ZONE, offset=timedelta(hours=-5))
        self.assertEqual(daylight, parse_utc("2026-11-01T05:30:00Z"))
        self.assertEqual(standard, parse_utc("2026-11-01T06:30:00Z"))
        agreed = from_local(
            wall, _ZONE, fold=0, offset=timedelta(hours=-4)
        )
        self.assertEqual(agreed, daylight)

    def test_unmatched_offset_is_rejected(self) -> None:
        wall = _wall("2026-11-01T01:30:00")
        with self.assertRaises(AmbiguousLocalTime):
            from_local(wall, _ZONE, offset=timedelta(hours=-6))
        with self.assertRaises(AmbiguousLocalTime):
            from_local(wall, _ZONE, offset=timedelta(0))

    def test_fold_and_offset_must_name_the_same_occurrence(self) -> None:
        wall = _wall("2026-11-01T01:30:00")
        with self.assertRaises(AmbiguousLocalTime):
            from_local(wall, _ZONE, fold=0, offset=timedelta(hours=-5))
        with self.assertRaises(AmbiguousLocalTime):
            from_local(wall, _ZONE, fold=1, offset=timedelta(hours=-4))

    def test_unambiguous_civil_times_convert_without_a_selector(self) -> None:
        expected = [
            ("2026-03-08T01:30:00", "2026-03-08T06:30:00Z"),
            ("2026-03-08T03:30:00", "2026-03-08T07:30:00Z"),
            ("2026-06-01T12:00:00", "2026-06-01T16:00:00Z"),
            ("2026-01-15T12:00:00", "2026-01-15T17:00:00Z"),
        ]
        self.assertEqual(
            [(item["wall_time"], item["utc"]) for item in self.fixture["unambiguous"]],
            expected,
        )
        for wall_text, utc_text in expected:
            stored = from_local(_wall(wall_text), _ZONE)
            self.assertEqual(stored, parse_utc(utc_text))
            self.assertEqual(stored.utcoffset(), timedelta(0))
            with self.assertRaises(AmbiguousLocalTime):
                from_local(_wall(wall_text), _ZONE, fold=1)

    def test_display_does_not_replace_the_stored_instant(self) -> None:
        spring = parse_utc("2026-03-08T06:30:00Z")
        shown = to_civil(spring, _ZONE)
        self.assertEqual(shown.hour, 1)
        self.assertEqual(shown.minute, 30)
        self.assertEqual(shown.utcoffset(), timedelta(hours=-5))
        self.assertEqual(parse_utc(spring), spring)

        fall = parse_utc("2026-11-01T05:30:00Z")
        displayed = to_civil(fall, _ZONE)
        self.assertEqual(displayed.hour, 1)
        self.assertEqual(displayed.minute, 30)
        self.assertEqual(displayed.utcoffset(), timedelta(hours=-4))
        self.assertEqual(displayed.fold, 0)
        self.assertEqual(displayed.tzname(), "EDT")
        self.assertEqual(parse_utc(fall), fall)
        self.assertNotEqual(fall, parse_utc("2026-11-01T06:30:00Z"))

    def test_aware_wall_time_is_rejected_by_from_local(self) -> None:
        aware = datetime(2026, 1, 15, 12, tzinfo=ZoneInfo(_ZONE))
        with self.assertRaises(NaiveTimestamp):
            from_local(aware, _ZONE)
        self.assertEqual(parse_utc(aware), parse_utc("2026-01-15T17:00:00Z"))


def _parts(text: str) -> tuple[int, int, int, int, int]:
    instant = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (instant.year, instant.month, instant.day, instant.hour, instant.minute)


if __name__ == "__main__":
    unittest.main()

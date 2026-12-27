"""Causal batches, pool lifecycle, pending displacement, and wick-to-wick entry."""

from __future__ import annotations

import inspect
import random
import unittest
from datetime import timedelta
from decimal import Decimal

from kaito_baseline import (
    Candle,
    Decision,
    Gap,
    PendingDisplacementEvaluator,
    SwingBook,
    assess_composite,
    assess_gap_pairs,
    assess_limit_fill,
    assess_poi_interaction,
    assess_three_candle,
    assess_tier0,
    available_swings,
    body_break,
    confirm_swing,
    consumption_before_sweep,
    empty_book,
    extend_book,
    gap_age,
    is_baseline_instrument,
    latest_equal_pivot,
    lifecycle_qualification,
    make_event,
    make_pool,
    observe_sweep,
    pool_age,
    pre_raid_reference,
    prior_atr_before_c3,
    provisional_baseline_report,
    raid_through,
    reference_distance,
    select_pools,
    selected_gap_quote,
    strict_before,
    swing_origins,
)
from kaito_baseline.delivery import DeliveryError, DeliveryObservation, DeliveryVerdict
from kaito_baseline.pools import Candidate, PoiInteraction, PoiZone, Quote

from kaito_baseline.clock import parse_utc


def _candle(
    timeframe: str,
    open_time: str,
    minutes: int,
    open_: str,
    high: str,
    low: str,
    close: str,
    *,
    source_id: str = "src",
) -> Candle:
    opened = parse_utc(open_time)
    return Candle(
        broker_symbol="EURUSD.s",
        analytical_symbol="EURUSD",
        timeframe=timeframe,
        open_time=opened,
        close_time=opened + timedelta(minutes=minutes),
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        source_id=source_id,
    )


def _flat_minutes(start: str, count: int, open_: str, high: str, low: str, close: str) -> list[Candle]:
    opened = parse_utc(start)
    bars = []
    for offset in range(count):
        stamp = opened + timedelta(minutes=offset)
        bars.append(
            _candle(
                "M1",
                stamp.isoformat(),
                1,
                open_,
                high,
                low,
                close,
            )
        )
    return bars


def _composite_from(minutes: list[Candle], timeframe: str) -> Candle:
    return Candle(
        broker_symbol=minutes[0].broker_symbol,
        analytical_symbol=minutes[0].analytical_symbol,
        timeframe=timeframe,
        open_time=minutes[0].open_time,
        close_time=minutes[-1].close_time,
        open=minutes[0].open,
        high=max(bar.high for bar in minutes),
        low=min(bar.low for bar in minutes),
        close=minutes[-1].close,
        source_id="src",
    )


def _series(count: int, timeframe: str = "M5", minutes: int = 5) -> list[Candle]:
    start = parse_utc("2026-01-05T00:00:00Z")
    bars = []
    for index in range(count):
        opened = start + timedelta(minutes=index * minutes)
        low = Decimal(index)
        high = Decimal(index + 2)
        mid = Decimal(index + 1)
        bars.append(
            Candle(
                broker_symbol="EURUSD.s",
                analytical_symbol="EURUSD",
                timeframe=timeframe,
                open_time=opened,
                close_time=opened + timedelta(minutes=minutes),
                open=mid,
                high=high,
                low=low,
                close=mid,
                source_id="src",
            )
        )
    return bars


def _pool(tier: str, timeframe: str, side: str = "sell_side", confirmed: int = 0):
    opened = parse_utc("2026-01-05T00:00:00Z")
    return make_pool(
        pool_id=f"{tier}-{side}",
        source_category="confirmed_swing" if "internal" in tier or tier == "m5_external" else "external",
        timeframe=timeframe,
        tier=tier,
        side=side,
        level=Decimal("1.1000"),
        confirmed_index=confirmed,
        confirmation_time=opened + timedelta(minutes=confirmed * 5),
    )


class BatchTests(unittest.TestCase):
    def test_same_close_is_one_batch_and_input_order_is_not_a_decision_order(self) -> None:
        first = make_event("b", "2026-01-05T00:05:00Z", "mark", {"k": "1"}, "s")
        second = make_event("a", "2026-01-05T00:05:00Z", "mark", {"k": "1"}, "s")
        later = make_event("c", "2026-01-05T00:10:00Z", "mark", {"k": "1"}, "s")
        calls: list[int] = []

        def evaluate(batch, prior):
            calls.append(len(batch.events))
            return tuple(
                Decision(
                    batch_time=batch.availability_time,
                    identity=event.identity,
                    rule_id="K-CAUSAL-01",
                    status="recorded",
                    reason=f"prior-{len(prior.batches)}",
                )
                for event in batch.events
            )

        forwarded = [second, first]
        reverse = list(reversed(forwarded))
        left = extend_book(empty_book(), forwarded, as_of="2026-01-05T00:05:00Z", evaluate=evaluate)
        right = extend_book(empty_book(), reverse, as_of="2026-01-05T00:05:00Z", evaluate=evaluate)
        self.assertEqual(left.book.decisions, right.book.decisions)
        self.assertEqual([item.identity for item in left.book.decisions], ["a", "b"])
        self.assertEqual(calls, [2, 2])
        full = extend_book(left.book, [later], as_of="2026-01-05T00:10:00Z", evaluate=evaluate)
        self.assertEqual(full.book.decisions[0].reason, "prior-0")
        self.assertEqual(full.book.decisions[-1].reason, "prior-1")
        self.assertEqual(left.book.decisions, full.book.decisions[: len(left.book.decisions)])

    def test_conflict_forming_and_retrospective_batches_do_not_change_the_prefix(self) -> None:
        book = empty_book()
        accepted = make_event("a", "2026-01-05T00:05:00Z", "mark", {"k": "1"}, "b")
        duplicate = make_event("a", "2026-01-05T00:05:00Z", "mark", {"k": "1"}, "a")
        first = extend_book(book, [accepted, duplicate], as_of="2026-01-05T00:05:00Z")
        self.assertTrue(first.ok)
        self.assertEqual(first.book.batches[0].duplicate_count, 1)
        self.assertEqual(first.book.batches[0].events[0].source_id, "a")
        conflict = extend_book(
            first.book,
            [
                make_event("a", "2026-01-05T00:10:00Z", "mark", {"k": "1"}, "a"),
                make_event("a", "2026-01-05T00:10:00Z", "mark", {"k": "2"}, "b"),
                make_event("z", "2026-01-05T00:15:00Z", "mark", {"k": "1"}, "a"),
            ],
            as_of="2026-01-05T00:15:00Z",
        )
        self.assertFalse(conflict.ok)
        self.assertEqual(conflict.reason, "identity_conflict")
        self.assertIs(conflict.book, first.book)
        forming = extend_book(
            first.book,
            [make_event("f", "2026-01-05T00:20:00Z", "mark", {"k": "1"}, "a")],
            as_of="2026-01-05T00:15:00Z",
        )
        self.assertTrue(forming.ok)
        self.assertEqual(forming.reason, "forming_excluded")
        self.assertIs(forming.book, first.book)
        late = extend_book(
            first.book,
            [make_event("late", "2026-01-05T00:05:00Z", "mark", {"k": "9"}, "a")],
            as_of="2026-01-05T00:15:00Z",
        )
        self.assertEqual(late.reason, "late_batch_member")
        self.assertIs(late.book, first.book)
        sealed = extend_book(
            first.book,
            [make_event("n", "2026-01-05T00:10:00Z", "mark", {"k": "1"}, "a")],
            as_of="2026-01-05T00:10:00Z",
        )
        earlier = extend_book(
            sealed.book,
            [make_event("old", "2026-01-05T00:04:00Z", "mark", {"k": "1"}, "a")],
            as_of="2026-01-05T00:10:00Z",
        )
        self.assertEqual(earlier.reason, "retrospective_timestamp")
        self.assertEqual(sealed.book.decisions, earlier.book.decisions)
        self.assertFalse(strict_before("2026-01-05T00:05:00Z", "2026-01-05T00:05:00Z"))
        self.assertTrue(strict_before("2026-01-05T00:04:00Z", "2026-01-05T00:05:00Z"))


class ContinuityTests(unittest.TestCase):
    def test_m5_requires_five_exact_m1_bars_and_known_holes_fail(self) -> None:
        minutes = _flat_minutes("2026-01-05T00:00:00Z", 5, "1.10", "1.12", "1.08", "1.11")
        composite = _composite_from(minutes, "M5")
        as_of = composite.close_time
        self.assertEqual(assess_composite(composite, minutes, as_of=as_of).reason, "continuous")
        self.assertEqual(
            assess_composite(composite, minutes[:-1], as_of=as_of).reason,
            "count_mismatch",
        )
        swapped = [minutes[1], minutes[0], *minutes[2:]]
        self.assertEqual(assess_composite(composite, swapped, as_of=as_of).reason, "unordered")
        marked = assess_composite(
            composite,
            minutes,
            as_of=as_of,
            markers=["2026-01-05T00:02:00Z"],
        )
        self.assertEqual(marked.reason, "known_marker")
        closed = assess_composite(
            composite,
            minutes,
            as_of=as_of,
            closures=[("2026-01-05T00:01:00Z", "2026-01-05T00:02:00Z")],
        )
        self.assertEqual(closed.reason, "known_closure")
        gapped = assess_composite(
            composite,
            minutes,
            as_of=as_of,
            gaps=[Gap("EURUSD.s", "M1", minutes[1].open_time, minutes[2].open_time)],
        )
        self.assertEqual(gapped.reason, "known_gap")
        self.assertEqual(
            assess_composite(composite, minutes, as_of=minutes[0].open_time).reason,
            "forming_composite",
        )
        bumped = Candle(
            broker_symbol=composite.broker_symbol,
            analytical_symbol=composite.analytical_symbol,
            timeframe="M5",
            open_time=composite.open_time,
            close_time=composite.close_time,
            open=composite.open,
            high=composite.high + Decimal("1"),
            low=composite.low,
            close=composite.close,
            source_id="src",
        )
        self.assertEqual(
            assess_composite(bumped, minutes, as_of=as_of).reason,
            "composite_ohlc_mismatch",
        )

    def test_m3_count_and_gap_pair_continuity(self) -> None:
        minutes = _flat_minutes("2026-01-05T00:00:00Z", 3, "1.10", "1.11", "1.09", "1.10")
        composite = _composite_from(minutes, "M3")
        self.assertEqual(
            assess_composite(composite, minutes, as_of=composite.close_time).reason,
            "continuous",
        )
        self.assertEqual(
            assess_composite(composite, minutes, as_of=composite.close_time).status,
            "passed",
        )
        blocks = [
            _flat_minutes("2026-01-05T00:00:00Z", 5, "1.0995", "1.1000", "1.0990", "1.0998"),
            _flat_minutes("2026-01-05T00:05:00Z", 5, "1.1010", "1.1040", "1.1005", "1.1030"),
            _flat_minutes("2026-01-05T00:10:00Z", 5, "1.1025", "1.1030", "1.1020", "1.1028"),
        ]
        candles = [_composite_from(block, "M5") for block in blocks]
        underlying = [bar for block in blocks for bar in block]
        as_of = candles[2].close_time
        pair = assess_gap_pairs(*candles, underlying, as_of=as_of)
        self.assertEqual(pair.reason, "continuous")
        holed = underlying[:4] + underlying[5:]
        self.assertEqual(
            assess_gap_pairs(*candles, holed, as_of=as_of).reason,
            "minute_discontinuity",
        )
        assessment = assess_three_candle(*candles, underlying, as_of=as_of)
        self.assertIsNone(assessment.discovered_bounds)
        self.assertEqual(assessment.reason, "fvg_structure_unspecified")
        self.assertEqual(assessment.continuity.reason, "continuous")
        self.assertTrue(candles[2].low > candles[0].high)


class PoolTests(unittest.TestCase):
    def test_consumption_raid_age_and_confirmation_offset(self) -> None:
        candles = _series(22, "M5", 5)
        pool = _pool("m5_external", "M5")
        level = pool.level
        touched = Candle(
            broker_symbol=candles[1].broker_symbol,
            analytical_symbol=candles[1].analytical_symbol,
            timeframe="M5",
            open_time=candles[1].open_time,
            close_time=candles[1].close_time,
            open=level,
            high=level + Decimal("0.001"),
            low=level,
            close=level,
            source_id="src",
        )
        candles[1] = touched
        sweep_index = 3
        hidden = consumption_before_sweep(
            pool, candles, sweep_index, as_of=candles[0].close_time
        )
        visible = consumption_before_sweep(
            pool, candles, sweep_index, as_of=candles[1].close_time
        )
        self.assertFalse(hidden.consumed)
        self.assertTrue(visible.consumed)
        self.assertEqual(visible.index, 1)
        sweep_touch = Candle(
            broker_symbol=candles[3].broker_symbol,
            analytical_symbol=candles[3].analytical_symbol,
            timeframe="M5",
            open_time=candles[3].open_time,
            close_time=candles[3].close_time,
            open=level,
            high=level,
            low=level,
            close=level,
            source_id="src",
        )
        untouched = []
        for index in range(6):
            opened = parse_utc("2026-01-05T00:00:00Z") + timedelta(minutes=5 * index)
            untouched.append(
                Candle(
                    broker_symbol="EURUSD.s",
                    analytical_symbol="EURUSD",
                    timeframe="M5",
                    open_time=opened,
                    close_time=opened + timedelta(minutes=5),
                    open=Decimal("1.20"),
                    high=Decimal("1.21"),
                    low=Decimal("1.19"),
                    close=Decimal("1.20"),
                    source_id="src",
                )
            )
        untouched[3] = sweep_touch
        self.assertFalse(
            consumption_before_sweep(pool, untouched, 3, as_of=untouched[3].close_time).consumed
        )
        m3 = list(_series(4, "M3", 3))
        internal = _pool("m3_internal", "M3")
        equal = Candle(
            broker_symbol=m3[1].broker_symbol,
            analytical_symbol=m3[1].analytical_symbol,
            timeframe="M3",
            open_time=m3[1].open_time,
            close_time=m3[1].close_time,
            open=internal.level,
            high=internal.level + Decimal("0.001"),
            low=internal.level,
            close=internal.level,
            source_id="src",
        )
        m3[1] = equal
        self.assertTrue(
            consumption_before_sweep(internal, m3, 3, as_of=equal.close_time).consumed
        )
        sell = _pool("m15_external", "M15", "sell_side")
        buy = _pool("m15_external", "M15", "buy_side")
        flat = Candle(
            broker_symbol=candles[0].broker_symbol,
            analytical_symbol=candles[0].analytical_symbol,
            timeframe="M15",
            open_time=candles[0].open_time,
            close_time=candles[0].close_time,
            open=sell.level,
            high=sell.level,
            low=sell.level,
            close=sell.level,
            source_id="src",
        )
        self.assertFalse(raid_through(sell, flat))
        self.assertFalse(raid_through(buy, flat))
        pierced = Candle(
            broker_symbol=candles[0].broker_symbol,
            analytical_symbol=candles[0].analytical_symbol,
            timeframe="M15",
            open_time=candles[0].open_time,
            close_time=candles[0].close_time,
            open=sell.level,
            high=sell.level + Decimal("0.002"),
            low=sell.level - Decimal("0.002"),
            close=sell.level,
            source_id="src",
        )
        self.assertTrue(raid_through(sell, pierced))
        self.assertTrue(raid_through(buy, pierced))
        equal_high = Candle(
            broker_symbol=candles[0].broker_symbol,
            analytical_symbol=candles[0].analytical_symbol,
            timeframe="M15",
            open_time=candles[0].open_time,
            close_time=candles[0].close_time,
            open=buy.level,
            high=buy.level,
            low=buy.level - Decimal("0.001"),
            close=buy.level - Decimal("0.0005"),
            source_id="src",
        )
        self.assertFalse(raid_through(buy, equal_high))
        within = pool_age(pool, 20)
        expired = pool_age(pool, 21)
        self.assertEqual(within.status, "within_baseline")
        self.assertEqual(within.baseline, 20)
        self.assertEqual(expired.status, "expired")
        unresolved = pool_age(_pool("m15_external", "M15"), 5)
        self.assertEqual(unresolved.status, "unresolved")
        self.assertIsNone(unresolved.baseline)
        self.assertEqual(pool_age(_pool("m5_internal", "M5"), 5).status, "unresolved")
        self.assertEqual(pool_age(_pool("m3_internal", "M3"), 20).status, "within_baseline")
        raid_bars = _series(5, "M5", 5)
        wick = Candle(
            broker_symbol=raid_bars[0].broker_symbol,
            analytical_symbol=raid_bars[0].analytical_symbol,
            timeframe="M5",
            open_time=raid_bars[0].open_time,
            close_time=raid_bars[0].close_time,
            open=Decimal("1.1000"),
            high=Decimal("1.1010"),
            low=Decimal("1.0990"),
            close=Decimal("1.1000"),
            source_id="src",
        )
        raid_bars[0] = wick
        pending = observe_sweep(sell, raid_bars, 0, as_of=raid_bars[1].close_time)
        known = observe_sweep(sell, raid_bars, 0, as_of=raid_bars[2].close_time)
        self.assertEqual(pending.status, "pending_confirmation")
        self.assertEqual(known.status, "raid_observed")
        self.assertNotEqual(known.timing.event_time, known.timing.availability_time)
        self.assertEqual(known.timing.confirmation_index, 2)

    def test_tier_arithmetic_preserves_candidates_and_does_not_invent_age(self) -> None:
        external = _pool("m15_external", "M15")
        internal = _pool("m5_internal", "M5")
        other = _pool("m5_external", "M5")
        near_internal = Candidate(internal, "yes", Decimal("1"))
        far_external = Candidate(external, "yes", Decimal("5"))
        preferred = select_pools([near_internal, far_external])
        self.assertEqual(preferred.winner_id, external.pool_id)
        self.assertEqual(preferred.winning_tier, "m15_external")
        tied = select_pools(
            [
                Candidate(external, "yes", Decimal("2")),
                Candidate(
                    make_pool(
                        pool_id="m15-other",
                        source_category="external",
                        timeframe="M15",
                        tier="m15_external",
                        side="sell_side",
                        level=Decimal("1.2"),
                        confirmed_index=0,
                        confirmation_time="2026-01-05T00:00:00Z",
                    ),
                    "yes",
                    Decimal("2.0"),
                ),
            ]
        )
        self.assertEqual(tied.status, "tie")
        self.assertIsNone(tied.winner_id)
        self.assertEqual(len(tied.candidates), 2)
        shuffled = [near_internal, far_external, Candidate(other, "yes", Decimal("0.1"))]
        random.shuffle(shuffled)
        again = select_pools(shuffled)
        self.assertEqual(again.winner_id, external.pool_id)
        self.assertIn(other.pool_id, {item.pool.pool_id for item in again.candidates})
        blocked = select_pools(
            [Candidate(external, "unresolved", None), Candidate(internal, "yes", Decimal("1"))]
        )
        self.assertEqual(blocked.status, "unresolved")
        self.assertIsNone(blocked.winner_id)
        fallback = select_pools(
            [Candidate(external, "no", Decimal("1")), Candidate(internal, "yes", Decimal("4"))]
        )
        self.assertEqual(fallback.winner_id, internal.pool_id)
        clean = lifecycle_qualification(
            external,
            sweep_index=5,
            consumed=False,
            context="demand",
            poi=None,
            reference_ok=True,
        )
        self.assertEqual(clean.status, "unresolved")
        self.assertIn("pool_age_unresolved", clean.reasons)
        consumed = lifecycle_qualification(
            external,
            sweep_index=5,
            consumed=True,
            context="demand",
            poi=None,
            reference_ok=True,
        )
        self.assertEqual(consumed.status, "no")
        quote = pre_raid_reference(
            "sell_side",
            "2026-01-05T00:05:00Z",
            [
                Quote(parse_utc("2026-01-05T00:05:00Z"), Decimal("9"), Decimal("9")),
                Quote(parse_utc("2026-01-05T00:04:00Z"), Decimal("1.1000"), Decimal("1.1002")),
            ],
        )
        self.assertTrue(quote.ok)
        self.assertEqual(quote.price, Decimal("1.1000"))
        self.assertEqual(quote.reason, "pre_raid_bid")
        self.assertEqual(reference_distance(Decimal("1.1004"), quote), Decimal("0.0004"))
        conflict = pre_raid_reference(
            "buy_side",
            "2026-01-05T00:05:00Z",
            [
                Quote(parse_utc("2026-01-05T00:04:00Z"), Decimal("1"), Decimal("1.2")),
                Quote(parse_utc("2026-01-05T00:04:00Z"), Decimal("1"), Decimal("1.3")),
            ],
        )
        self.assertEqual(conflict.reason, "reference_conflict")
        self.assertFalse(
            pre_raid_reference("sell_side", "2026-01-05T00:05:00Z", []).ok
        )

    def test_poi_touch_must_precede_the_raid_bar(self) -> None:
        bars = _series(4, "M5", 5)
        zone = PoiZone(Decimal("1"), Decimal("3"))
        sweep_index = 3
        # series lows are 0,1,2,3 and highs are 2,3,4,5 so early bars overlap 1..3.
        earlier = assess_poi_interaction(
            zone=zone,
            context_valid=True,
            candles=bars,
            sweep_index=sweep_index,
            as_of=bars[-1].close_time,
        )
        self.assertTrue(earlier.ok)
        self.assertEqual(earlier.touch_index, 0)
        isolated = []
        for index, bar in enumerate(bars):
            if index == sweep_index:
                isolated.append(bar)
                continue
            isolated.append(
                Candle(
                    broker_symbol=bar.broker_symbol,
                    analytical_symbol=bar.analytical_symbol,
                    timeframe="M5",
                    open_time=bar.open_time,
                    close_time=bar.close_time,
                    open=Decimal("10"),
                    high=Decimal("11"),
                    low=Decimal("10"),
                    close=Decimal("10.5"),
                    source_id="src",
                )
            )
        ambiguous = assess_poi_interaction(
            zone=zone,
            context_valid=True,
            candles=isolated,
            sweep_index=sweep_index,
            as_of=bars[-1].close_time,
        )
        self.assertEqual(ambiguous.reason, "ambiguous_first_touch")
        unresolved = assess_poi_interaction(
            zone=None,
            context_valid=None,
            candles=bars,
            sweep_index=sweep_index,
            as_of=bars[-1].close_time,
        )
        self.assertEqual(unresolved.reason, "poi_context_unresolved")
        poi_ok = PoiInteraction(True, "poi_touch_before_sweep", 0)
        internal = lifecycle_qualification(
            _pool("m5_internal", "M5"),
            sweep_index=4,
            consumed=False,
            context="supply",
            poi=poi_ok,
            reference_ok=True,
        )
        # supply expects buy_side; this pool is sell_side.
        self.assertEqual(internal.status, "no")
        matched = lifecycle_qualification(
            _pool("m5_internal", "M5", "buy_side"),
            sweep_index=4,
            consumed=False,
            context="supply",
            poi=poi_ok,
            reference_ok=True,
        )
        self.assertEqual(matched.status, "unresolved")
        self.assertIn("pool_age_unresolved", matched.reasons)


class SwingTests(unittest.TestCase):
    def test_plateau_anchor_confirmation_and_body_break(self) -> None:
        start = parse_utc("2026-01-05T00:00:00Z")
        highs = [Decimal("1"), Decimal("3"), Decimal("3"), Decimal("2")]
        lows = [Decimal("5"), Decimal("4"), Decimal("4"), Decimal("3")]
        candles = []
        for index, (high, low) in enumerate(zip(highs, lows)):
            opened = start + timedelta(minutes=5 * index)
            candles.append(
                Candle(
                    broker_symbol="EURUSD.s",
                    analytical_symbol="EURUSD",
                    timeframe="M5",
                    open_time=opened,
                    close_time=opened + timedelta(minutes=5),
                    open=low + Decimal("0.5"),
                    high=high,
                    low=low,
                    close=low + Decimal("0.5"),
                    source_id="src",
                )
            )
        early = swing_origins(candles, as_of=candles[1].close_time)
        later = swing_origins(candles, as_of=candles[-1].close_time)
        early_high = next(item for item in early if item.kind == "swing_high")
        later_high = next(item for item in later if item.kind == "swing_high")
        self.assertEqual(early_high.anchor_index, 1)
        self.assertEqual(later_high.anchor_index, 1)
        self.assertEqual(early_high.plateau_last_index, 1)
        self.assertEqual(later_high.plateau_last_index, 2)
        low_anchors = [item.anchor_index for item in later if item.kind == "swing_low"]
        self.assertEqual(low_anchors, [1, 3])
        explicit = []
        for index, high in enumerate([Decimal("1"), Decimal("3"), Decimal("2"), Decimal("3")]):
            opened = start + timedelta(minutes=5 * index)
            explicit.append(
                Candle(
                    broker_symbol="EURUSD.s",
                    analytical_symbol="EURUSD",
                    timeframe="M5",
                    open_time=opened,
                    close_time=opened + timedelta(minutes=5),
                    open=Decimal("1.5"),
                    high=high,
                    low=Decimal("1"),
                    close=Decimal("1.5"),
                    source_id="src",
                )
            )
        origins = [item for item in swing_origins(explicit, as_of=explicit[-1].close_time) if item.kind == "swing_high"]
        tie = latest_equal_pivot(origins)
        self.assertTrue(tie.ok)
        self.assertEqual(tie.pivot.anchor_index, 3)
        self.assertEqual(origins[0].anchor_index, 1)
        book = SwingBook()
        hidden = confirm_swing(book, origins[0], 2, explicit, as_of=explicit[1].close_time)
        self.assertEqual(hidden.reason, "confirmation_bar_not_closed")
        self.assertIs(hidden.book, book)
        confirmed = confirm_swing(book, origins[0], 2, explicit, as_of=explicit[2].close_time)
        self.assertTrue(confirmed.ok)
        self.assertEqual(available_swings(confirmed.book, explicit[2].close_time - timedelta(seconds=1)), ())
        self.assertEqual(len(available_swings(confirmed.book, explicit[2].close_time)), 1)
        revised = confirm_swing(confirmed.book, origins[0], 3, explicit, as_of=explicit[3].close_time)
        self.assertEqual(revised.reason, "confirmation_write_once")
        self.assertIs(revised.book, confirmed.book)
        self.assertNotEqual(confirmed.swing.origin.pivot_time, confirmed.swing.confirmation_time)
        self.assertFalse(body_break(close=Decimal("3"), level=Decimal("3"), direction="up"))
        self.assertTrue(body_break(close=Decimal("3.1"), level=Decimal("3"), direction="up"))
        self.assertFalse(body_break(close=Decimal("3"), level=Decimal("3"), direction="down"))
        self.assertTrue(body_break(close=Decimal("2.9"), level=Decimal("3"), direction="down"))


class DeliveryTests(unittest.TestCase):
    def test_pending_evaluator_never_qualifies_and_baselines_stay_provisional(self) -> None:
        observation = DeliveryObservation("M5", Decimal("0.95"), Decimal("3"))
        verdict = PendingDisplacementEvaluator().evaluate(observation)
        self.assertEqual(verdict.status, "pending")
        self.assertIsNone(verdict.provisional_baseline_hit)
        self.assertFalse(verdict.production_qualified)
        with self.assertRaises(DeliveryError):
            DeliveryVerdict("K-ENTRY-02", "pending", "no", True, None)
        report = provisional_baseline_report(
            timeframe="H4",
            body_ratio=Decimal("0.70"),
            range_over_prior_atr=Decimal("1.5"),
        )
        self.assertEqual(report.status, "indeterminate")
        self.assertTrue(report.provisional_baseline_hit)
        self.assertFalse(report.production_qualified)
        missed = provisional_baseline_report(
            timeframe="M15",
            body_ratio=Decimal("0.699"),
            range_over_prior_atr=Decimal("1.5"),
        )
        self.assertFalse(missed.provisional_baseline_hit)
        self.assertEqual(missed.status, "indeterminate")
        daily = provisional_baseline_report(
            timeframe="D1",
            body_ratio=Decimal("0.99"),
            range_over_prior_atr=Decimal("9"),
        )
        self.assertEqual(daily.reason, "daily_threshold_not_borrowed")
        self.assertIsNone(daily.provisional_baseline_hit)
        other = provisional_baseline_report(
            timeframe="H1",
            body_ratio=Decimal("0.99"),
            range_over_prior_atr=Decimal("9"),
        )
        self.assertEqual(other.reason, "timeframe_outside_provisional_scope")


class GapTests(unittest.TestCase):
    def test_prior_atr_midpoint_and_quote_fill(self) -> None:
        candles = _series(16, "M1", 1)
        prior = prior_atr_before_c3(candles, 15)
        self.assertTrue(prior.ok)
        self.assertEqual(prior.value, Decimal("2"))
        self.assertEqual(prior.available_time, candles[15].open_time)
        self.assertIsNone(prior_atr_before_c3(candles, 14).value)
        mutated = list(candles)
        last = mutated[15]
        mutated[15] = Candle(
            broker_symbol=last.broker_symbol,
            analytical_symbol=last.analytical_symbol,
            timeframe="M1",
            open_time=last.open_time,
            close_time=last.close_time,
            open=last.open,
            high=last.high + Decimal("10"),
            low=last.low,
            close=last.close + Decimal("10"),
            source_id="src",
        )
        self.assertEqual(prior_atr_before_c3(mutated, 15).value, prior.value)
        quoted = selected_gap_quote(
            low=Decimal("1.1000"),
            high=Decimal("1.1010"),
            timeframe="M5",
            c3_open_time="2026-01-05T00:10:00Z",
            c3_close_time="2026-01-05T00:15:00Z",
            as_of="2026-01-05T00:15:00Z",
            prior_atr=Decimal("0.0100"),
            atr_available_time="2026-01-05T00:10:00Z",
            side="buy",
            bid=Decimal("1.0000"),
            ask=Decimal("1.1005"),
            completed_native_candles=400,
        )
        self.assertEqual(quoted.entry.limit, Decimal("1.1005"))
        self.assertEqual(quoted.normalized.normalized, Decimal("0.1"))
        self.assertEqual(quoted.fill.status, "quote_reaches_limit")
        self.assertIsNone(quoted.age.expired)
        self.assertEqual(quoted.age.reason, "fvg_max_age_unresolved")
        early = selected_gap_quote(
            low=Decimal("1.1000"),
            high=Decimal("1.1010"),
            timeframe="M5",
            c3_open_time="2026-01-05T00:10:00Z",
            c3_close_time="2026-01-05T00:15:00Z",
            as_of="2026-01-05T00:14:59Z",
            prior_atr=Decimal("0.01"),
            atr_available_time="2026-01-05T00:10:00Z",
        )
        self.assertEqual(early.entry.status, "unavailable")
        tiny = selected_gap_quote(
            low=Decimal("1"),
            high=Decimal("1.0000001"),
            timeframe="M5",
            c3_open_time="2026-01-05T00:10:00Z",
            c3_close_time="2026-01-05T00:15:00Z",
            as_of="2026-01-05T00:15:00Z",
            prior_atr=Decimal("0.01"),
            atr_available_time="2026-01-05T00:10:00Z",
            side="sell",
            bid=Decimal("1.00000005"),
            ask=Decimal("9"),
        )
        self.assertTrue(tiny.normalized.ok)
        self.assertEqual(tiny.fill.reason, "bid_at_or_above_limit")
        short = assess_limit_fill(
            side="buy",
            limit=Decimal("1.1005"),
            bid=Decimal("1.0"),
            ask=Decimal("1.1006"),
        )
        self.assertEqual(short.reason, "ask_above_limit")
        self.assertEqual(
            list(inspect.signature(assess_limit_fill).parameters),
            ["side", "limit", "bid", "ask"],
        )
        late_atr = selected_gap_quote(
            low=Decimal("1"),
            high=Decimal("2"),
            timeframe="M5",
            c3_open_time="2026-01-05T00:10:00Z",
            c3_close_time="2026-01-05T00:15:00Z",
            as_of="2026-01-05T00:15:00Z",
            prior_atr=Decimal("1"),
            atr_available_time="2026-01-05T00:10:01Z",
        )
        self.assertEqual(late_atr.normalized.reason, "atr_not_before_c3_open")
        self.assertEqual(gap_age(0).expired, None)


class TierTests(unittest.TestCase):
    def test_setup_stays_unaccepted_when_delivery_is_pending(self) -> None:
        self.assertTrue(is_baseline_instrument("EURUSD.s"))
        self.assertTrue(is_baseline_instrument("GBPUSD"))
        self.assertFalse(is_baseline_instrument("USDJPY"))
        self.assertFalse(is_baseline_instrument("XAUUSD"))
        self.assertFalse(is_baseline_instrument("NAS100"))
        self.assertFalse(is_baseline_instrument("DXY"))
        quoted = selected_gap_quote(
            low=Decimal("1.10"),
            high=Decimal("1.12"),
            timeframe="M5",
            c3_open_time="2026-01-05T00:10:00Z",
            c3_close_time="2026-01-05T00:15:00Z",
            as_of="2026-01-05T00:15:00Z",
            side="sell",
            bid=Decimal("1.11"),
            ask=Decimal("1.12"),
        )
        assessment = assess_tier0(
            "EURUSD.s",
            observation=DeliveryObservation("M5", Decimal("0.9"), Decimal("2")),
            entry=quoted.entry,
            fill=quoted.fill,
            structure_status="unspecified",
        )
        self.assertFalse(assessment.setup_accepted)
        self.assertIn("displacement_qualification_pending", assessment.reasons)
        self.assertIn("fvg_structure_unspecified", assessment.reasons)
        self.assertEqual(assessment.entry.status, "ready")
        foreign = assess_tier0("USDJPY")
        self.assertFalse(foreign.setup_accepted)
        self.assertIn("instrument_not_traded", foreign.reasons)


if __name__ == "__main__":
    unittest.main()

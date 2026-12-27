"""Coordinator tests: causal batches, provenance, ambiguity, and pending blocks."""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from kaito_baseline import (
    Candle,
    Candidate,
    Decision,
    DeliveryObservation,
    Gap,
    PoiZone,
    Quote,
    SwingMark,
    empty_pipeline,
    extend_swings,
    ingest_closed,
    make_event,
    make_pool,
    outcomes_through,
    record_pool_competition,
    run_tier0,
)
from kaito_baseline.clock import parse_utc
from kaito_baseline.delivery import DeliveryError, DeliveryVerdict, provisional_baseline_report
from kaito_baseline.pipeline import PoolFacts


def _bars(timeframe: str, start: str, count: int, minutes: int, low: str, high: str) -> tuple[Candle, ...]:
    opened = parse_utc(start)
    lower = Decimal(low)
    upper = Decimal(high)
    rows = []
    for index in range(count):
        stamp = opened + timedelta(minutes=minutes * index)
        rows.append(
            Candle(
                broker_symbol="EURUSD.s",
                analytical_symbol="EURUSD",
                timeframe=timeframe,
                open_time=stamp,
                close_time=stamp + timedelta(minutes=minutes),
                open=lower,
                high=upper,
                low=lower,
                close=upper,
                source_id="src",
            )
        )
    return tuple(rows)


def _replace(bars: tuple[Candle, ...], index: int, low: str, high: str, open_: str, close: str) -> tuple[Candle, ...]:
    current = list(bars)
    bar = current[index]
    current[index] = Candle(
        broker_symbol=bar.broker_symbol,
        analytical_symbol=bar.analytical_symbol,
        timeframe=bar.timeframe,
        open_time=bar.open_time,
        close_time=bar.close_time,
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        source_id=bar.source_id,
    )
    return tuple(current)


def _pool(pool_id: str, tier: str, timeframe: str, when: str, *, level: str = "1.1000"):
    category = "external" if "external" in tier else "internal"
    return make_pool(
        pool_id=pool_id,
        source_category=category,
        timeframe=timeframe,
        tier=tier,
        side="sell_side",
        level=Decimal(level),
        confirmed_index=0,
        confirmation_time=when,
    )


def _field(outcome, name: str) -> str:
    for key, value in outcome.provenance:
        if key == name:
            return value
    raise AssertionError(name)


def _one(outcomes, candidate: str, stage: str):
    rows = [item for item in outcomes if item.candidate_id == candidate and item.stage == stage]
    if len(rows) != 1:
        raise AssertionError((candidate, stage, len(rows)))
    return rows[0]


def _m15_raid() -> tuple[Candle, ...]:
    bars = _bars("M15", "2026-01-05T08:00:00Z", 4, 15, "1.2000", "1.2100")
    return _replace(bars, 1, "1.0990", "1.1010", "1.1005", "1.1002")


def _loaded_fact(bars: tuple[Candle, ...]) -> PoolFacts:
    blocks = [
        _flat_minutes("2026-01-05T00:00:00Z", 5, "1.0995", "1.1000", "1.0990", "1.0998"),
        _flat_minutes("2026-01-05T00:05:00Z", 5, "1.1010", "1.1040", "1.1005", "1.1030"),
        _flat_minutes("2026-01-05T00:10:00Z", 5, "1.1025", "1.1030", "1.1020", "1.1028"),
    ]
    candles = tuple(_composite_from(block, "M5") for block in blocks)
    underlying = tuple(bar for block in blocks for bar in block)
    return PoolFacts(
        "m15-ssl",
        "EURUSD",
        _pool("m15-ssl", "m15_external", "M15", bars[0].close_time.isoformat()),
        bars,
        1,
        context="demand",
        quotes=(Quote(bars[0].open_time, Decimal("1.0998"), Decimal("1.1001")),),
        raid_time=bars[1].open_time,
        poi_zone=PoiZone(Decimal("1.0990"), Decimal("1.1010")),
        poi_context_valid=True,
        delivery=DeliveryObservation("M15", Decimal("0.95"), Decimal("3")),
        three=candles,
        minutes=underlying,
        gaps=(Gap("EURUSD.s", "M1", underlying[1].open_time, underlying[2].open_time),),
        selected_low=Decimal("1.1000"),
        selected_high=Decimal("1.1010"),
        selected_timeframe="M5",
        c3_open="2026-01-05T00:10:00Z",
        c3_close="2026-01-05T00:15:00Z",
        prior_atr=Decimal("0.0100"),
        atr_available_time="2026-01-05T00:10:00Z",
        fill_side="buy",
        fill_bid=Decimal("1.0000"),
        fill_ask=Decimal("1.1005"),
        completed_native_candles=4,
        distance=Decimal("1"),
    )


def _flat_minutes(start: str, count: int, open_: str, high: str, low: str, close: str) -> list[Candle]:
    opened = parse_utc(start)
    bars = []
    for offset in range(count):
        stamp = opened + timedelta(minutes=offset)
        bars.append(
            Candle(
                broker_symbol="EURUSD.s",
                analytical_symbol="EURUSD",
                timeframe="M1",
                open_time=stamp,
                close_time=stamp + timedelta(minutes=1),
                open=Decimal(open_),
                high=Decimal(high),
                low=Decimal(low),
                close=Decimal(close),
                source_id="src",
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


class CausalBatchTests(unittest.TestCase):
    def test_same_close_batch_is_atomic_and_prefix_replays(self) -> None:
        def evaluate(batch, prior):
            seen = str(len(prior.batches))
            return tuple(
                Decision(
                    batch.availability_time,
                    event.identity,
                    "K-CAUSAL-01",
                    "qualified",
                    seen,
                )
                for event in batch.events
            )

        t1 = "2026-01-05T00:05:00Z"
        t2 = "2026-01-05T00:10:00Z"
        first = make_event("a", t1, "mark", {"k": "1"}, "s2")
        first_again = make_event("a", t1, "mark", {"k": "1"}, "s1")
        second = make_event("b", t1, "mark", {"k": "1"}, "s")
        third = make_event("c", t2, "mark", {"k": "1"}, "s")
        full = ingest_closed(
            empty_pipeline(),
            [third, second, first, first_again],
            as_of=t2,
            evaluate=evaluate,
        )
        part = ingest_closed(
            empty_pipeline(),
            [first_again, first, second],
            as_of=t1,
            evaluate=evaluate,
        )
        rest = ingest_closed(part.state, [third], as_of=t2, evaluate=evaluate)
        self.assertEqual([item.candidate_id for item in part.state.outcomes], ["a", "b"])
        self.assertEqual([item.reason for item in part.state.outcomes], ["0", "0"])
        self.assertEqual([item.candidate_id for item in full.state.outcomes], ["a", "b", "c"])
        self.assertEqual(full.state.outcomes[2].reason, "1")
        self.assertEqual(part.state.outcomes, outcomes_through(full.state, t1))
        self.assertEqual(rest.state.outcomes, full.state.outcomes)
        self.assertEqual(rest.state.book.decisions, full.state.book.decisions)
        self.assertEqual(part.state.outcomes, rest.state.outcomes[:2])
        kept = [event for batch in full.state.book.batches for event in batch.events if event.identity == "a"]
        self.assertEqual(kept[0].source_id, "s1")
        self.assertTrue(all(item.stage == "causal" for item in full.state.outcomes))

        fresh = empty_pipeline()
        conflict = ingest_closed(
            fresh,
            [
                second,
                make_event("a", t1, "mark", {"k": "1"}, "s"),
                make_event("a", t1, "mark", {"k": "2"}, "s"),
            ],
            as_of=t1,
            evaluate=evaluate,
        )
        self.assertFalse(conflict.ok)
        self.assertEqual(conflict.reason, "identity_conflict")
        self.assertIs(conflict.state, fresh)
        self.assertEqual(conflict.state.outcomes, ())

        forming = ingest_closed(fresh, [third], as_of=t1, evaluate=evaluate)
        self.assertTrue(forming.ok)
        self.assertEqual(forming.reason, "forming_excluded")
        self.assertIs(forming.state, fresh)

        sealed = ingest_closed(empty_pipeline(), [third], as_of=t2, evaluate=evaluate)
        late = ingest_closed(sealed.state, [first], as_of=t2, evaluate=evaluate)
        self.assertEqual(late.reason, "retrospective_timestamp")
        self.assertIs(late.state, sealed.state)

        via_run = run_tier0(empty_pipeline(), (), events=[first, second], as_of=t1, evaluate=evaluate)
        via_ingest = ingest_closed(empty_pipeline(), [second, first], as_of=t1, evaluate=evaluate)
        self.assertEqual(via_run.state, via_ingest.state)


class CandidateTests(unittest.TestCase):
    def _facts(self):
        bars = _m15_raid()
        raid_open = bars[1].open_time
        quotes = (
            Quote(raid_open - timedelta(minutes=2), Decimal("1.05"), Decimal("9")),
            Quote(raid_open - timedelta(seconds=30), Decimal("1.07"), Decimal("8")),
        )
        external = PoolFacts(
            candidate_id="m15-ssl",
            symbol="EURUSD.s",
            pool=_pool("m15-ssl", "m15_external", "M15", bars[0].close_time.isoformat()),
            candles=bars,
            sweep_index=1,
            context="demand",
            quotes=quotes,
            raid_time=raid_open - timedelta(minutes=1),
            distance=Decimal("1"),
        )
        internal_bars = _replace(
            _bars("M5", "2026-01-05T08:00:00Z", 2, 5, "1.3000", "1.3100"),
            1,
            "1.0990",
            "1.1010",
            "1.1005",
            "1.1002",
        )
        internal = PoolFacts(
            candidate_id="m5-ssl",
            symbol="EURUSD.s",
            pool=_pool("m5-ssl", "m5_internal", "M5", internal_bars[0].close_time.isoformat()),
            candles=internal_bars,
            sweep_index=1,
            context="demand",
            distance=Decimal("0.0001"),
        )
        return bars, external, internal

    def test_unresolved_external_blocks_the_nearer_internal_candidate(self) -> None:
        bars, external, internal = self._facts()
        horizon = bars[-1].close_time
        forward = run_tier0(empty_pipeline(), [external, internal], as_of=horizon)
        backward = run_tier0(empty_pipeline(), [internal, external], as_of=horizon)
        self.assertTrue(forward.ok)
        self.assertEqual(forward.state.outcomes, backward.state.outcomes)
        self.assertIsNone(forward.selection.winner_id)
        self.assertEqual(forward.selection.reason, "m15_qualification_unresolved")
        preserved = _field(_one(forward.state.outcomes, "m15-ssl", "selection"), "preserved")
        self.assertEqual(preserved, "m15-ssl,m5-ssl")
        self.assertEqual(_one(forward.state.outcomes, "m5-ssl", "selection").reason, "m15_qualification_unresolved")

        lifecycle = _one(forward.state.outcomes, "m15-ssl", "lifecycle")
        self.assertEqual(lifecycle.status, "pending")
        self.assertEqual(lifecycle.reason, "pool_age_unresolved")
        self.assertEqual(_field(lifecycle, "distance_note"), "distance_conflict")
        reference = _one(forward.state.outcomes, "m15-ssl", "raid_reference")
        self.assertEqual(reference.status, "qualified")
        self.assertEqual(reference.reason, "pre_raid_bid")
        self.assertEqual(_field(reference, "price"), "1.05")
        sweep = _one(forward.state.outcomes, "m15-ssl", "sweep")
        self.assertEqual(sweep.event_time, bars[1].open_time)
        self.assertNotEqual(reference.event_time, sweep.event_time)
        for row in forward.state.outcomes:
            if row.candidate_id == "m15-ssl":
                self.assertEqual(_field(row, "pool_id"), "m15-ssl")
                self.assertEqual(_field(row, "source_category"), "external")
        self.assertTrue(all(item[1].setup_accepted is False for item in forward.tier0_results))

        state = forward.state
        repeated = run_tier0(state, [external], as_of=horizon + timedelta(minutes=15))
        self.assertTrue(repeated.ok)
        self.assertEqual(repeated.reason, forward.selection.reason)
        self.assertEqual(repeated.state.outcomes, state.outcomes)
        self.assertIsNot(repeated.state, state)
        same = run_tier0(repeated.state, [external], as_of=horizon + timedelta(minutes=15))
        self.assertFalse(same.ok)
        self.assertEqual(same.reason, "retrospective_candidate")
        self.assertIs(same.state, repeated.state)

    def test_consumed_external_does_not_select_an_unresolved_internal(self) -> None:
        bars = _bars("M15", "2026-01-05T08:00:00Z", 4, 15, "1.2000", "1.2100")
        bars = _replace(bars, 1, "1.0990", "1.1010", "1.1000", "1.1000")
        bars = _replace(bars, 2, "1.0980", "1.0995", "1.0990", "1.0985")
        internal_bars = _bars("M5", "2026-01-05T08:00:00Z", 2, 5, "1.3000", "1.3100")
        step = run_tier0(
            empty_pipeline(),
            [
                PoolFacts(
                    "m15-used",
                    "EURUSD",
                    _pool("m15-used", "m15_external", "M15", bars[0].close_time.isoformat()),
                    bars,
                    2,
                    context="demand",
                ),
                PoolFacts(
                    "m5-open",
                    "EURUSD",
                    _pool("m5-open", "m5_internal", "M5", internal_bars[0].close_time.isoformat()),
                    internal_bars,
                    1,
                    context="demand",
                ),
            ],
            as_of=bars[-1].close_time,
        )
        self.assertEqual(_one(step.state.outcomes, "m15-used", "lifecycle").status, "rejected")
        self.assertEqual(_one(step.state.outcomes, "m15-used", "lifecycle").reason, "pool_consumed")
        self.assertEqual(step.selection.reason, "m5_qualification_unresolved")
        self.assertIsNone(step.selection.winner_id)
        self.assertEqual(_field(_one(step.state.outcomes, "m5-open", "selection"), "preserved"), "m15-used,m5-open")

    def test_equal_nearest_tie_keeps_both_candidates(self) -> None:
        def candidate(pool_id: str, distance: str) -> Candidate:
            pool = make_pool(
                pool_id=pool_id,
                source_category="external",
                timeframe="M15",
                tier="m15_external",
                side="sell_side",
                level=Decimal("1.10"),
                confirmed_index=0,
                confirmation_time="2026-01-05T08:15:00Z",
            )
            return Candidate(pool, "yes", Decimal(distance), ())

        horizon = "2026-01-05T09:00:00Z"
        tied = [candidate("pool-b", "1"), candidate("pool-a", "1")]
        forward = record_pool_competition(empty_pipeline(), tied, as_of=horizon)
        backward = record_pool_competition(empty_pipeline(), list(reversed(tied)), as_of=horizon)
        self.assertEqual(forward.state.outcomes, backward.state.outcomes)
        self.assertEqual(forward.selection.status, "tie")
        self.assertIsNone(forward.selection.winner_id)
        self.assertEqual(forward.tier0_results, ())
        self.assertEqual(_one(forward.state.outcomes, "pool-a", "selection").status, "rejected")
        self.assertEqual(_field(_one(forward.state.outcomes, "pool-b", "selection"), "preserved"), "pool-a,pool-b")
        again = record_pool_competition(forward.state, tied, as_of=horizon)
        self.assertFalse(again.ok)
        self.assertEqual(again.reason, "retrospective_candidate")
        self.assertIs(again.state, forward.state)

        nearer = record_pool_competition(
            empty_pipeline(),
            [candidate("far", "0.4"), candidate("near", "0.1")],
            as_of=horizon,
        )
        self.assertEqual(nearer.selection.winner_id, "near")
        self.assertEqual(_one(nearer.state.outcomes, "near", "selection").status, "qualified")
        self.assertEqual(_one(nearer.state.outcomes, "far", "selection").reason, "not_selected")
        self.assertEqual(_field(_one(nearer.state.outcomes, "far", "selection"), "preserved"), "far,near")

    def test_quote_and_provisional_screen_do_not_accept_the_setup(self) -> None:
        bars = _m15_raid()
        horizon = bars[-1].close_time
        shared = dict(
            candles=bars,
            sweep_index=1,
            context="demand",
        )
        eur = PoolFacts(
            candidate_id="eur-ssl",
            symbol="EURUSD.s",
            pool=_pool("eur-ssl", "m15_external", "M15", bars[0].close_time.isoformat()),
            delivery=DeliveryObservation("M15", Decimal("0.95"), Decimal("3")),
            selected_low=Decimal("1.1000"),
            selected_high=Decimal("1.1010"),
            selected_timeframe="M5",
            c3_open="2026-01-05T00:10:00Z",
            c3_close="2026-01-05T00:15:00Z",
            prior_atr=Decimal("0.0100"),
            atr_available_time="2026-01-05T00:10:00Z",
            fill_side="buy",
            fill_bid=Decimal("1.0000"),
            fill_ask=Decimal("1.1005"),
            completed_native_candles=400,
            **shared,
        )
        foreign = PoolFacts(
            candidate_id="usd-ssl",
            symbol="USDJPY",
            pool=_pool("usd-ssl", "m15_external", "M15", bars[0].close_time.isoformat()),
            **shared,
        )
        step = run_tier0(empty_pipeline(), [foreign, eur], as_of=horizon)
        entry = _one(step.state.outcomes, "eur-ssl", "entry")
        fill = _one(step.state.outcomes, "eur-ssl", "fill")
        screen = _one(step.state.outcomes, "eur-ssl", "provisional_screen")
        delivery = _one(step.state.outcomes, "eur-ssl", "displacement")
        review = _one(step.state.outcomes, "eur-ssl", "tier0")
        self.assertEqual(entry.status, "qualified")
        self.assertEqual(_field(entry, "limit"), "1.1005")
        self.assertEqual(_field(entry, "effect"), "quote_only")
        self.assertEqual(fill.status, "qualified")
        self.assertEqual(fill.reason, "ask_at_or_below_limit")
        self.assertEqual(_field(fill, "setup_effect"), "none")
        self.assertEqual(screen.status, "indeterminate")
        self.assertEqual(_field(screen, "provisional_baseline_hit"), "true")
        self.assertEqual(_field(screen, "production_qualified"), "false")
        self.assertEqual(delivery.status, "pending")
        self.assertEqual(delivery.reason, "displacement_qualification_pending")
        self.assertEqual(review.status, "pending")
        self.assertEqual(_field(review, "setup_accepted"), "false")
        self.assertIn("fvg_structure_unspecified", _field(review, "reasons"))
        self.assertEqual(_one(step.state.outcomes, "eur-ssl", "gap_age").reason, "fvg_max_age_unresolved")
        self.assertEqual(_one(step.state.outcomes, "usd-ssl", "tier0").status, "rejected")
        self.assertIn("instrument_not_traded", _field(_one(step.state.outcomes, "usd-ssl", "tier0"), "reasons"))
        blockers = [item.rule_ids[0] for item in step.state.outcomes if item.stage == "blocker"]
        for rule_id in ("U-LONDON", "U-ROLLOVER", "U-DXY", "U-TIER-ENUM", "pip_metadata_unavailable", "buffer_default_unresolved"):
            self.assertIn(rule_id, blockers)
        self.assertTrue(all(item.status == "indeterminate" for item in step.state.outcomes if item.stage == "blocker"))
        for outcome in step.state.outcomes:
            self.assertNotIn("eligible", outcome.reason)
            self.assertNotIn("eligible", outcome.status)
        self.assertTrue(all(item.setup_accepted is False for _, item in step.tier0_results))
        eur_stages = [item.stage for item in step.state.outcomes if item.candidate_id == "eur-ssl"]
        self.assertLess(eur_stages.index("sweep"), eur_stages.index("lifecycle"))
        self.assertLess(eur_stages.index("lifecycle"), eur_stages.index("selection"))
        self.assertLess(eur_stages.index("selection"), eur_stages.index("displacement"))
        self.assertLess(eur_stages.index("entry"), eur_stages.index("fill"))
        self.assertLess(eur_stages.index("fill"), eur_stages.index("tier0"))

        fresh = empty_pipeline()

        class _Screen:
            def evaluate(self, observation):
                return provisional_baseline_report(
                    timeframe=observation.timeframe,
                    body_ratio=observation.body_ratio,
                    range_over_prior_atr=observation.range_over_prior_atr,
                )

        screened = run_tier0(empty_pipeline(), [eur], as_of=horizon, evaluator=_Screen())
        screened_review = _one(screened.state.outcomes, "eur-ssl", "tier0")
        self.assertEqual(screened_review.status, "indeterminate")
        self.assertEqual(_field(screened_review, "setup_accepted"), "false")
        self.assertFalse(screened.tier0_results[0][1].delivery.production_qualified)

        class _Second:
            def __init__(self) -> None:
                self.calls = 0

            def evaluate(self, observation):
                del observation
                self.calls += 1
                if self.calls == 2:
                    return DeliveryVerdict("K-ENTRY-02", "pending", "no", True, None)
                return DeliveryVerdict("K-ENTRY-02", "pending", "displacement_qualification_pending", False, None)

        with self.assertRaises(DeliveryError):
            DeliveryVerdict("K-ENTRY-02", "pending", "no", True, None)
        refused = run_tier0(fresh, [eur, foreign], as_of=horizon, evaluator=_Second())
        self.assertFalse(refused.ok)
        self.assertEqual(refused.reason, "displacement_qualification_pending")
        self.assertIs(refused.state, fresh)

    def test_sweep_event_time_stays_distinct_from_availability(self) -> None:
        bars = _m15_raid()
        fact = PoolFacts(
            "m15-ssl",
            "EURUSD",
            _pool("m15-ssl", "m15_external", "M15", bars[0].close_time.isoformat()),
            bars,
            1,
            context="demand",
        )
        early_as_of = bars[1].close_time
        late_as_of = bars[-1].close_time
        early = run_tier0(empty_pipeline(), [fact], as_of=early_as_of)
        late = run_tier0(empty_pipeline(), [fact], as_of=late_as_of)
        early_sweep = _one(early.state.outcomes, "m15-ssl", "sweep")
        late_sweep = _one(late.state.outcomes, "m15-ssl", "sweep")
        self.assertEqual(early_sweep.status, "pending")
        self.assertEqual(early_sweep.reason, "confirmation_bar_not_closed")
        self.assertEqual(early_sweep.event_time, bars[1].open_time)
        self.assertIsNone(early_sweep.availability_time)
        self.assertEqual(_field(early_sweep, "confirmation_time"), bars[-1].close_time.isoformat())
        self.assertNotIn(early_sweep, outcomes_through(early.state, early_as_of))
        self.assertEqual(late_sweep.status, "qualified")
        self.assertEqual(late_sweep.event_time, early_sweep.event_time)
        self.assertEqual(late_sweep.availability_time, bars[-1].close_time)
        self.assertNotEqual(late_sweep.event_time, late_sweep.availability_time)

    def test_later_horizon_appends_sweep_confirmation_without_rewriting_pending(self) -> None:
        bars = _m15_raid()
        fact = PoolFacts(
            "m15-ssl",
            "EURUSD",
            _pool("m15-ssl", "m15_external", "M15", bars[0].close_time.isoformat()),
            bars,
            1,
            context="demand",
        )
        early_as_of = bars[1].close_time
        late_as_of = bars[-1].close_time
        early = run_tier0(empty_pipeline(), [fact], as_of=early_as_of)
        self.assertTrue(early.ok)
        pending = _one(early.state.outcomes, "m15-ssl", "sweep")
        self.assertEqual(pending.status, "pending")
        self.assertEqual(pending.reason, "confirmation_bar_not_closed")
        self.assertEqual(pending.event_time, bars[1].open_time)
        self.assertIsNone(pending.availability_time)
        self.assertNotIn(pending, outcomes_through(early.state, early_as_of))

        replay = run_tier0(early.state, [fact], as_of=early_as_of)
        self.assertFalse(replay.ok)
        self.assertEqual(replay.reason, "retrospective_candidate")
        self.assertIs(replay.state, early.state)
        earlier = run_tier0(early.state, [fact], as_of=bars[0].close_time)
        self.assertFalse(earlier.ok)
        self.assertEqual(earlier.reason, "retrospective_candidate")
        self.assertIs(earlier.state, early.state)

        still_pending = run_tier0(early.state, [fact], as_of=bars[2].close_time)
        self.assertTrue(still_pending.ok)
        self.assertEqual(still_pending.state.outcomes, early.state.outcomes)
        self.assertIs(still_pending.state.outcomes[early.state.outcomes.index(pending)], pending)

        later = run_tier0(still_pending.state, [fact], as_of=late_as_of)
        self.assertTrue(later.ok)
        self.assertIsNone(later.selection.winner_id)
        self.assertEqual(later.selection.reason, early.selection.reason)
        for index, row in enumerate(early.state.outcomes):
            self.assertIs(later.state.outcomes[index], row)
        self.assertEqual(later.state.candidate_ids, ("m15-ssl",))
        sweeps = [row for row in later.state.outcomes if row.stage == "sweep" and row.candidate_id == "m15-ssl"]
        self.assertEqual(sweeps[0], pending)
        self.assertEqual(sweeps[0].status, "pending")
        self.assertIsNone(sweeps[0].availability_time)
        self.assertEqual(sweeps[1].status, "qualified")
        self.assertEqual(sweeps[1].reason, "confirmation_closed")
        self.assertEqual(sweeps[1].event_time, pending.event_time)
        self.assertEqual(sweeps[1].availability_time, late_as_of)
        self.assertNotEqual(sweeps[1].event_time, sweeps[1].availability_time)
        self.assertNotEqual(sweeps[0], sweeps[1])
        self.assertIn(sweeps[1], outcomes_through(later.state, late_as_of))
        self.assertNotIn(sweeps[0], outcomes_through(later.state, late_as_of))
        extra = later.state.outcomes[len(early.state.outcomes) :]
        early_displacement = _one(early.state.outcomes, "m15-ssl", "displacement")
        self.assertEqual([row.stage for row in extra], ["sweep", "displacement"])
        self.assertEqual(extra[0], sweeps[1])
        self.assertIsNone(early_displacement.availability_time)
        self.assertEqual(extra[1].status, early_displacement.status)
        self.assertEqual(extra[1].reason, early_displacement.reason)
        self.assertEqual(extra[1].availability_time, late_as_of)
        self.assertEqual(
            _one(later.state.outcomes, "m15-ssl", "selection"),
            _one(early.state.outcomes, "m15-ssl", "selection"),
        )

        same = run_tier0(later.state, [fact], as_of=late_as_of)
        self.assertFalse(same.ok)
        self.assertEqual(same.reason, "retrospective_candidate")
        self.assertIs(same.state, later.state)
        back = run_tier0(later.state, [fact], as_of=early_as_of)
        self.assertFalse(back.ok)
        self.assertEqual(back.reason, "retrospective_candidate")
        self.assertIs(back.state, later.state)

        shifted = late_as_of + timedelta(minutes=15)
        foreign = PoolFacts("m15-ssl", "GBPUSD", fact.pool, bars, 1, context="demand")
        moved = PoolFacts("m15-ssl", "EURUSD", fact.pool, bars, 2, context="demand")
        altered = PoolFacts(
            "m15-ssl",
            "EURUSD",
            fact.pool,
            _replace(bars, 1, "1.0900", "1.1010", "1.1005", "1.1002"),
            1,
            context="demand",
        )
        mixed = PoolFacts(
            "other",
            "EURUSD",
            _pool("other", "m15_external", "M15", bars[0].close_time.isoformat()),
            bars,
            1,
            context="demand",
        )
        for changed in (foreign, moved, altered):
            refused = run_tier0(later.state, [changed], as_of=shifted)
            self.assertFalse(refused.ok)
            self.assertEqual(refused.reason, "provenance_mismatch")
            self.assertIs(refused.state, later.state)
        refused_mix = run_tier0(later.state, [fact, mixed], as_of=shifted)
        self.assertFalse(refused_mix.ok)
        self.assertEqual(refused_mix.reason, "provenance_mismatch")
        self.assertIs(refused_mix.state, later.state)

        polled = run_tier0(later.state, [fact], as_of=shifted)
        self.assertTrue(polled.ok)
        self.assertEqual(polled.state.outcomes, later.state.outcomes)
        self.assertEqual(
            [row for row in polled.state.outcomes if row.stage == "sweep"],
            sweeps,
        )
        again = run_tier0(polled.state, [fact], as_of=shifted)
        self.assertFalse(again.ok)
        self.assertEqual(again.reason, "retrospective_candidate")
        self.assertIs(again.state, polled.state)

    def test_later_horizon_rejects_a_changed_evidence_snapshot(self) -> None:
        bars = _m15_raid()
        fact = _loaded_fact(bars)
        early_as_of = bars[1].close_time
        late_as_of = bars[-1].close_time
        early = run_tier0(empty_pipeline(), [fact], as_of=early_as_of)
        self.assertTrue(early.ok)
        self.assertEqual(early.state.evidence, (("m15-ssl", fact),))
        pending = _one(early.state.outcomes, "m15-ssl", "sweep")
        later = run_tier0(early.state, [fact], as_of=late_as_of)
        self.assertTrue(later.ok)
        self.assertIs(later.state.evidence, early.state.evidence)
        for index, row in enumerate(early.state.outcomes):
            self.assertIs(later.state.outcomes[index], row)
        self.assertEqual(later.state.outcomes[early.state.outcomes.index(pending)].status, "pending")
        sweeps = [row for row in later.state.outcomes if row.stage == "sweep"]
        self.assertEqual(sweeps[1].status, "qualified")
        self.assertEqual(sweeps[1].reason, "confirmation_closed")

        class _Counting:
            def __init__(self) -> None:
                self.calls = 0

            def evaluate(self, observation):
                del observation
                self.calls += 1
                return DeliveryVerdict(
                    "K-ENTRY-02",
                    "pending",
                    "displacement_qualification_pending",
                    False,
                    None,
                )

        shifted = late_as_of + timedelta(minutes=15)
        cases = {
            "delivery": replace(fact, delivery=DeliveryObservation("M15", Decimal("0.10"), Decimal("1"))),
            "quote": replace(
                fact,
                quotes=(Quote(bars[0].open_time, Decimal("1.0500"), Decimal("1.0502")),),
            ),
            "raid_reference": replace(fact, raid_time=bars[0].open_time),
            "context": replace(fact, context="supply"),
            "poi": replace(fact, poi_zone=PoiZone(Decimal("1.0800"), Decimal("1.0810"))),
            "fvg": replace(fact, three=_replace(fact.three, 0, "1.0800", "1.0810", "1.0802", "1.0808")),
            "gap_marker": replace(fact, gaps=()),
            "selected_bound": replace(fact, selected_low=Decimal("1.0900")),
            "atr": replace(fact, prior_atr=Decimal("0.0200")),
            "fill": replace(fact, fill_ask=Decimal("1.3000")),
            "other_candle": replace(
                fact,
                candles=_replace(bars, 2, "1.1800", "1.1900", "1.1810", "1.1850"),
            ),
        }
        for name, changed in cases.items():
            with self.subTest(name=name):
                counter = _Counting()
                refused = run_tier0(later.state, [changed], as_of=shifted, evaluator=counter)
                self.assertFalse(refused.ok)
                self.assertEqual(refused.reason, "provenance_mismatch")
                self.assertIs(refused.state, later.state)
                self.assertEqual(counter.calls, 0)
                self.assertEqual(refused.state.evidence, (("m15-ssl", fact),))

    def test_known_gap_rejects_continuity_without_discovering_a_zone(self) -> None:
        blocks = [
            _flat_minutes("2026-01-05T00:00:00Z", 5, "1.0995", "1.1000", "1.0990", "1.0998"),
            _flat_minutes("2026-01-05T00:05:00Z", 5, "1.1010", "1.1040", "1.1005", "1.1030"),
            _flat_minutes("2026-01-05T00:10:00Z", 5, "1.1025", "1.1030", "1.1020", "1.1028"),
        ]
        candles = tuple(_composite_from(block, "M5") for block in blocks)
        underlying = tuple(bar for block in blocks for bar in block)
        self.assertGreater(candles[2].low, candles[0].high)
        bars = _m15_raid()
        fact = PoolFacts(
            "m15-ssl",
            "GBPUSD",
            _pool("m15-ssl", "m15_external", "M15", bars[0].close_time.isoformat()),
            bars,
            1,
            context="demand",
            three=candles,
            minutes=underlying,
            gaps=(Gap("EURUSD.s", "M1", underlying[1].open_time, underlying[2].open_time),),
        )
        step = run_tier0(empty_pipeline(), [fact], as_of=bars[-1].close_time)
        continuity = _one(step.state.outcomes, "m15-ssl", "continuity")
        structure = _one(step.state.outcomes, "m15-ssl", "fvg_structure")
        self.assertEqual(continuity.status, "rejected")
        self.assertEqual(continuity.reason, "known_gap")
        self.assertEqual(structure.status, "indeterminate")
        self.assertEqual(structure.reason, "fvg_structure_unspecified")
        self.assertEqual(_field(structure, "discovered_bounds"), "none")
        self.assertEqual(_field(structure, "structure_status"), "unspecified")
        self.assertFalse(step.tier0_results[0][1].setup_accepted)

    def test_blank_identity_does_not_seal_a_closed_event(self) -> None:
        bars = _m15_raid()
        state = empty_pipeline()
        event = make_event("kept", bars[0].close_time.isoformat(), "mark", {"k": "1"}, "s")
        blank = PoolFacts(
            "",
            "EURUSD",
            _pool("m15-ssl", "m15_external", "M15", bars[0].close_time.isoformat()),
            bars,
            1,
        )
        step = run_tier0(state, [blank], events=[event], as_of=bars[-1].close_time)
        self.assertFalse(step.ok)
        self.assertEqual(step.reason, "identity_missing")
        self.assertIs(step.state, state)
        self.assertEqual(state.book.batches, ())


class SwingTests(unittest.TestCase):
    def test_confirmation_appends_without_revising_the_anchor(self) -> None:
        start = parse_utc("2026-01-05T00:00:00Z")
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
        mark = SwingMark("swing_high", 1, 2)
        early_state = empty_pipeline()
        early = extend_swings(early_state, explicit, [mark], as_of=explicit[1].close_time)
        later = extend_swings(early.state, explicit, [mark], as_of=explicit[-1].close_time)
        self.assertEqual(later.state.outcomes[0], early.state.outcomes[0])
        self.assertEqual(early.state.outcomes[0].status, "pending")
        self.assertEqual(early.state.outcomes[0].reason, "confirmation_bar_not_closed")
        self.assertNotEqual(early.state.outcomes[0].event_time, explicit[2].close_time)
        tie = [item for item in later.state.outcomes if item.stage == "swing_tie"]
        self.assertEqual(tie[0].reason, "latest_pivot")
        self.assertEqual(_field(tie[0], "latest_anchor"), "3")
        self.assertEqual(_field(tie[0], "anchors"), "1,3")
        stored = later.state.swings.swings[0]
        self.assertEqual(stored.origin.anchor_index, 1)
        self.assertEqual(stored.confirmation_index, 2)
        self.assertNotEqual(stored.origin.pivot_time, stored.confirmation_time)
        revised = extend_swings(later.state, explicit, [SwingMark("swing_high", 1, 3)], as_of=explicit[-1].close_time)
        self.assertFalse(revised.ok)
        self.assertEqual(revised.reason, "confirmation_write_once")
        self.assertIs(revised.state, later.state)
        missing = extend_swings(early_state, explicit, [SwingMark("swing_high", 9, 2)], as_of=explicit[-1].close_time)
        self.assertEqual(missing.reason, "swing_origin_missing")
        self.assertIs(missing.state, early_state)

        plateau = []
        highs = [Decimal("1"), Decimal("3"), Decimal("3"), Decimal("2")]
        lows = [Decimal("5"), Decimal("4"), Decimal("4"), Decimal("3")]
        for index, (high, low) in enumerate(zip(highs, lows)):
            opened = start + timedelta(minutes=5 * index)
            plateau.append(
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
        first = extend_swings(empty_pipeline(), plateau, [], as_of=plateau[1].close_time)
        grown = extend_swings(first.state, plateau, [], as_of=plateau[-1].close_time)
        self.assertEqual(grown.state.outcomes[0], first.state.outcomes[0])
        self.assertEqual(_field(first.state.outcomes[0], "anchor_index"), "1")
        self.assertEqual(_field(first.state.outcomes[0], "plateau_last_index"), "1")
        grown_last = [
            _field(item, "plateau_last_index")
            for item in grown.state.outcomes
            if item.stage == "swing_origin" and item.candidate_id == "swing_high:1"
        ]
        self.assertEqual(grown_last, ["1", "2"])


if __name__ == "__main__":
    unittest.main()

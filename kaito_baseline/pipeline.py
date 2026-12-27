"""Chronological Tier 0 coordinator.

Closed inputs are sealed through the causal book. Pool, sweep, swing, delivery,
and gap stages call the existing functions. This module does not invent pool
families, age baselines, three-candle gap geometry, session windows, dollar
gates, pip size, a buffer default, or a production displacement test.

A stage status of qualified means that one specified check finished. It is not
an accepted setup and it is not an order. setup acceptance stays on the tier0
stage and follows assess_tier0. A fill quote is a separate stage.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from typing import Sequence

from .bars import Candle, Gap
from .causal import (
    Book,
    Decision,
    Event,
    ExtendResult,
    empty_book,
    extend_book,
)
from .clock import ClockError, parse_utc
from .delivery import (
    DeliveryError,
    DeliveryObservation,
    DeliveryVerdict,
    DisplacementEvaluator,
    PendingDisplacementEvaluator,
    provisional_baseline_report,
)
from .gaps import (
    EntryQuote,
    FillAssessment,
    GapInputError,
    assess_limit_fill,
    assess_three_candle,
    gap_age,
    selected_gap_quote,
)
from .pools import (
    Candidate,
    Pool,
    PoiInteraction,
    PoiZone,
    PoolsError,
    Quote,
    RaidReference,
    SwingBook,
    SwingOrigin,
    TierSelection,
    assess_poi_interaction,
    available_swings,
    confirm_swing,
    consumption_before_sweep,
    latest_equal_pivot,
    lifecycle_qualification,
    observe_sweep,
    pre_raid_reference,
    reference_distance,
    select_pools,
    swing_origins,
)
from .tier0 import Tier0Assessment, assess_tier0

_STATES = frozenset({"pending", "indeterminate", "rejected", "qualified"})
_RAID_RULE = "K-RAID-01"
_UNRESOLVED = (
    ("U-LONDON", "london_clock_unresolved"),
    ("U-ROLLOVER", "rollover_window_unresolved"),
    ("U-DXY", "dollar_context_unresolved"),
    ("U-TIER-ENUM", "name_promotion_unresolved"),
    ("U-M1-TRANSITION", "rebalance_sequence_unresolved"),
    ("U-COLDSTART", "cold_start_unresolved"),
    ("U-KT014", "register_unresolved"),
    ("KT-009", "procedure_text_unresolved"),
    ("KT-011", "procedure_text_unresolved"),
    ("pip_metadata_unavailable", "pip_metadata_unavailable"),
    ("buffer_default_unresolved", "buffer_default_unresolved"),
)


class PipelineError(ValueError):
    """A coordinator result used a status outside the four stage states."""


@dataclass(frozen=True)
class StageOutcome:
    candidate_id: str
    stage: str
    status: str
    reason: str
    rule_ids: tuple[str, ...]
    event_time: datetime | None
    availability_time: datetime | None
    provenance: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class PipelineState:
    book: Book = field(default_factory=empty_book)
    outcomes: tuple[StageOutcome, ...] = ()
    swings: SwingBook = field(default_factory=SwingBook)
    candidate_ids: tuple[str, ...] = ()
    # Last accepted evaluation instant for each candidate, as an ISO UTC string.
    candidate_horizons: tuple[tuple[str, str], ...] = ()
    # Original PoolFacts for each candidate. A later horizon may advance as_of only.
    evidence: tuple[tuple[str, PoolFacts], ...] = ()


@dataclass(frozen=True)
class PipelineStep:
    ok: bool
    reason: str
    state: PipelineState
    extend: ExtendResult | None = None
    selection: TierSelection | None = None
    tier0_results: tuple[tuple[str, Tier0Assessment], ...] = ()


@dataclass(frozen=True)
class PoolFacts:
    """Caller-supplied facts. The coordinator does not detect a pool or a zone."""

    candidate_id: str
    symbol: str
    pool: Pool
    candles: tuple[Candle, ...]
    sweep_index: int
    context: str | None = None
    quotes: tuple[Quote, ...] = ()
    raid_time: datetime | str | None = None
    poi_zone: PoiZone | None = None
    poi_context_valid: bool | None = None
    poi_candles: tuple[Candle, ...] = ()
    delivery: DeliveryObservation | None = None
    three: tuple[Candle, Candle, Candle] | None = None
    minutes: tuple[Candle, ...] = ()
    gaps: tuple[Gap, ...] = ()
    markers: tuple[datetime | str, ...] = ()
    closures: tuple[tuple[datetime | str, datetime | str], ...] = ()
    selected_low: Decimal | None = None
    selected_high: Decimal | None = None
    selected_timeframe: str | None = None
    c3_open: datetime | str | None = None
    c3_close: datetime | str | None = None
    prior_atr: Decimal | None = None
    atr_available_time: datetime | str | None = None
    fill_side: str | None = None
    fill_bid: Decimal | None = None
    fill_ask: Decimal | None = None
    completed_native_candles: int = 0
    distance: Decimal | int | None = None


@dataclass(frozen=True)
class SwingMark:
    """Caller-supplied confirmation index. The offset is not a fractal rule."""

    kind: str
    anchor_index: int
    confirmation_index: int


@dataclass(frozen=True)
class _Prepared:
    fact: PoolFacts
    early: tuple[StageOutcome, ...]
    candidate: Candidate
    verdict: DeliveryVerdict
    observation: DeliveryObservation
    entry: EntryQuote | None
    fill: FillAssessment | None
    structure_status: str
    continuity_status: str | None
    continuity_reason: str | None
    composite_status: str | None
    composite_reason: str | None
    structure_reason: str
    sweep_event: datetime | None
    sweep_availability: datetime | None
    quoted_reason: str | None
    age_reason: str
    age_rule: str


class _BoundEvaluator:
    """Replay one verdict so the tier0 stage cannot see a second answer."""

    def __init__(self, verdict: DeliveryVerdict) -> None:
        self._verdict = verdict

    def evaluate(self, observation: DeliveryObservation) -> DeliveryVerdict:
        del observation
        return self._verdict


def empty_pipeline() -> PipelineState:
    return PipelineState()


def outcomes_through(state: PipelineState, until: datetime | str) -> tuple[StageOutcome, ...]:
    """Sealed outcomes whose availability is at or before the horizon.

    A pending stage with no availability time is not in the sealed prefix.
    """
    horizon = parse_utc(until)
    return tuple(
        item
        for item in state.outcomes
        if item.availability_time is not None and item.availability_time <= horizon
    )


def ingest_closed(
    state: PipelineState,
    events: Sequence[Event],
    *,
    as_of: datetime | str,
    evaluate=None,
) -> PipelineStep:
    """Seal closed events. A rejected batch leaves the state object unchanged."""
    if any(not isinstance(item, Event) for item in events):
        return _failed(state, "input_rejected")
    result = extend_book(state.book, events, as_of=as_of, evaluate=evaluate)
    if not result.ok:
        return PipelineStep(False, result.reason, state, result)
    return PipelineStep(True, result.reason, _seal_causal(state, result), result)


def record_pool_competition(
    state: PipelineState,
    candidates: Sequence[Candidate],
    *,
    as_of: datetime | str,
) -> PipelineStep:
    """Record U-TF-SEQ competition. This does not qualify a pool by itself."""
    try:
        horizon = parse_utc(as_of)
    except ClockError:
        return _failed(state, "timestamp_rejected")
    if any(not isinstance(item, Candidate) for item in candidates):
        return _failed(state, "input_rejected")
    identities = [item.pool.pool_id for item in candidates]
    refused = _refuse_identities(state, identities)
    if refused is not None:
        return _failed(state, refused)
    if not candidates:
        return PipelineStep(True, "empty", state)
    selection = select_pools(candidates)
    outcomes = state.outcomes + _selection_rows(selection, horizon)
    stored = state.candidate_ids + tuple(item.pool.pool_id for item in selection.candidates)
    new_state = PipelineState(
        state.book,
        outcomes,
        state.swings,
        stored,
        state.candidate_horizons,
        state.evidence,
    )
    return PipelineStep(True, selection.reason, new_state, None, selection)


def run_tier0(
    state: PipelineState,
    facts: Sequence[PoolFacts],
    *,
    as_of: datetime | str,
    events: Sequence[Event] = (),
    evaluator: DisplacementEvaluator | None = None,
    evaluate=None,
) -> PipelineStep:
    """Classify, compete, and assess one batch. A failure writes nothing.

    Candidate identity is the pool id. Input order is not a market order:
    records are sorted by that id. A strictly later horizon may append stage
    rows for that same id when the original PoolFacts snapshot still matches.
    Only as_of may advance. Earlier rows stay in place. The same or an earlier
    horizon, or a changed snapshot, is refused.
    """
    if any(not isinstance(item, Event) for item in events):
        return _failed(state, "input_rejected")
    if isinstance(facts, (str, bytes)) or not isinstance(facts, Sequence):
        return _failed(state, "input_rejected")
    if any(not isinstance(item, PoolFacts) for item in facts):
        return _failed(state, "input_rejected")
    try:
        horizon = parse_utc(as_of)
    except ClockError:
        return _failed(state, "timestamp_rejected")
    identities = [item.candidate_id for item in facts]
    if any(not isinstance(item, str) or not item for item in identities):
        return _failed(state, "identity_missing")
    if any(item.candidate_id != item.pool.pool_id for item in facts):
        return _failed(state, "identity_mismatch")
    refused = _refuse_rerun(state, facts, horizon)
    if refused is not None:
        return _failed(state, refused)

    extend_result = None
    working = state
    if events:
        extend_result = extend_book(state.book, events, as_of=horizon, evaluate=evaluate)
        if not extend_result.ok:
            return PipelineStep(False, extend_result.reason, state, extend_result)
        working = _seal_causal(state, extend_result)
    if not facts:
        reason = extend_result.reason if extend_result is not None else "empty"
        return PipelineStep(True, reason, working, extend_result)

    chosen = evaluator if evaluator is not None else PendingDisplacementEvaluator()
    ordered = tuple(sorted(facts, key=lambda item: item.candidate_id))
    continuing = _horizon_of(state, ordered[0].candidate_id) is not None
    try:
        prepared = tuple(_prepare(item, horizon, chosen) for item in ordered)
        if continuing:
            selection = _remembered_selection(working, prepared)
            if selection is None:
                return _failed(state, "provenance_mismatch")
        else:
            selection = select_pools(tuple(item.candidate for item in prepared))
        post = tuple(_finish(item, selection, horizon) for item in prepared)
    except DeliveryError as exc:
        reason = (
            "displacement_qualification_pending"
            if "displacement_qualification_pending" in str(exc)
            else "delivery_rejected"
        )
        return _failed(state, reason)
    except (PoolsError, GapInputError, ClockError):
        return _failed(state, "input_rejected")

    fresh = _ordered_rows(prepared, selection, post, horizon)
    submitted = tuple(item.fact.candidate_id for item in prepared)
    if continuing:
        # A later horizon does not re-rank. The stored selection row stays put.
        fresh = tuple(row for row in fresh if row.stage != "selection" and row not in working.outcomes)
        stored = working.candidate_ids
        evidence = working.evidence
    else:
        stored = working.candidate_ids + submitted
        evidence = _stamp_evidence(working.evidence, tuple(item.fact for item in prepared))
    outcomes = working.outcomes + fresh
    horizons = _stamp_horizons(working.candidate_horizons, submitted, horizon)
    new_state = PipelineState(working.book, outcomes, working.swings, stored, horizons, evidence)
    reviews = tuple((item.fact.candidate_id, _review(item)) for item in prepared)
    return PipelineStep(True, selection.reason, new_state, extend_result, selection, reviews)


def extend_swings(
    state: PipelineState,
    candles: Sequence[Candle],
    marks: Sequence[SwingMark],
    *,
    as_of: datetime | str,
) -> PipelineStep:
    """Append swing origins and caller-supplied confirmations.

    A write-once refusal or a missing origin leaves the state object unchanged.
    Plateau growth appends a new origin row and does not rewrite the earlier anchor.
    """
    if any(not isinstance(item, SwingMark) for item in marks):
        return _failed(state, "input_rejected")
    try:
        horizon = parse_utc(as_of)
        origins = swing_origins(candles, as_of=horizon)
    except (ClockError, PoolsError):
        return _failed(state, "input_rejected")

    grouped: dict[tuple[str, int], list[SwingOrigin]] = {}
    for origin in origins:
        grouped.setdefault((origin.kind, origin.anchor_index), []).append(origin)
    local = state.swings
    added: list[StageOutcome] = []
    ordered_marks = tuple(sorted(marks, key=lambda item: (item.kind, item.anchor_index, item.confirmation_index)))
    for mark in ordered_marks:
        matches = grouped.get((mark.kind, mark.anchor_index), [])
        if len(matches) != 1:
            reason = "swing_origin_missing" if not matches else "ambiguous_swing_origin"
            return _failed(state, reason)
        try:
            confirmed = confirm_swing(
                local,
                matches[0],
                mark.confirmation_index,
                candles,
                as_of=horizon,
            )
        except PoolsError:
            return _failed(state, "input_rejected")
        if confirmed.reason == "confirmation_write_once":
            return _failed(state, "confirmation_write_once")
        if not confirmed.ok and confirmed.reason != "confirmation_bar_not_closed":
            return _failed(state, confirmed.reason)
        local = confirmed.book
        status = "pending" if confirmed.reason == "confirmation_bar_not_closed" else "qualified"
        availability = None if confirmed.swing is None else confirmed.swing.confirmation_time
        added.append(
            _outcome(
                f"{mark.kind}:{mark.anchor_index}",
                "swing_confirmation",
                status,
                confirmed.reason,
                ("K-STRUCT-02", "K-STRUCT-03"),
                matches[0].pivot_time,
                availability,
                (
                    ("anchor_index", str(matches[0].anchor_index)),
                    ("confirmation_index", str(mark.confirmation_index)),
                    ("level", format(matches[0].level, "f")),
                ),
            )
        )

    for origin in origins:
        added.append(
            _outcome(
                f"{origin.kind}:{origin.anchor_index}",
                "swing_origin",
                "qualified",
                "anchor_recorded",
                (origin.rule_id,),
                origin.pivot_time,
                horizon,
                (
                    ("anchor_index", str(origin.anchor_index)),
                    ("plateau_last_index", str(origin.plateau_last_index)),
                    ("level", format(origin.level, "f")),
                ),
            )
        )
    levels: dict[tuple[str, Decimal], list[SwingOrigin]] = {}
    for origin in origins:
        levels.setdefault((origin.kind, origin.level), []).append(origin)
    for (kind, level), group in sorted(levels.items(), key=lambda item: (item[0][0], item[0][1])):
        if len(group) < 2:
            continue
        tie = latest_equal_pivot(group)
        status = "qualified" if tie.ok else "rejected"
        chosen = "" if tie.pivot is None else str(tie.pivot.anchor_index)
        added.append(
            _outcome(
                f"{kind}:{format(level, 'f')}",
                "swing_tie",
                status,
                tie.reason,
                (tie.rule_id,),
                None if tie.pivot is None else tie.pivot.pivot_time,
                horizon,
                (
                    ("latest_anchor", chosen),
                    ("anchors", ",".join(str(item.anchor_index) for item in group)),
                ),
            )
        )
    for swing in available_swings(local, horizon):
        origin = swing.origin
        added.append(
            _outcome(
                f"{origin.kind}:{origin.anchor_index}",
                "swing_visible",
                "qualified",
                "confirmation_closed",
                (swing.rule_id,),
                origin.pivot_time,
                swing.confirmation_time,
                (("anchor_index", str(origin.anchor_index)),),
            )
        )
    merged = _merge(state.outcomes, tuple(added))
    if merged == state.outcomes and local == state.swings:
        return PipelineStep(True, "unchanged", state)
    new_state = PipelineState(
        state.book,
        merged,
        local,
        state.candidate_ids,
        state.candidate_horizons,
        state.evidence,
    )
    return PipelineStep(True, "accepted", new_state)


def _failed(state: PipelineState, reason: str) -> PipelineStep:
    return PipelineStep(False, reason, state)


def _refuse_identities(state: PipelineState, identities: Sequence[str]) -> str | None:
    if any(not isinstance(item, str) or not item for item in identities):
        return "identity_missing"
    if len(set(identities)) != len(identities):
        return "duplicate_candidate"
    if any(item in state.candidate_ids for item in identities):
        return "retrospective_candidate"
    return None


def _refuse_rerun(state: PipelineState, facts: Sequence[PoolFacts], horizon: datetime) -> str | None:
    """Allow the same candidate only at a strictly later horizon.

    The stored PoolFacts snapshot must match. Competition ids stay refused.
    A new id mixed into a continuation is refused so the stored competition is not reopened.
    """
    identities = [item.candidate_id for item in facts]
    if len(set(identities)) != len(identities):
        return "duplicate_candidate"
    continuing: list[PoolFacts] = []
    fresh = False
    for fact in facts:
        if _horizon_of(state, fact.candidate_id) is not None:
            continuing.append(fact)
        elif fact.candidate_id in state.candidate_ids:
            return "retrospective_candidate"
        else:
            fresh = True
    if continuing and fresh:
        return "provenance_mismatch"
    if not continuing:
        return None
    if _selection_disagrees(state, continuing):
        return "provenance_mismatch"
    for fact in continuing:
        if _evidence_conflict(state, fact) or _provenance_conflict(state, fact):
            return "provenance_mismatch"
        prior = _horizon_of(state, fact.candidate_id)
        if prior is None or horizon <= prior:
            return "retrospective_candidate"
    return None


def _horizon_of(state: PipelineState, identity: str) -> datetime | None:
    for key, stamp in state.candidate_horizons:
        if key == identity:
            return parse_utc(stamp)
    return None


def _stamp_horizons(
    current: tuple[tuple[str, str], ...],
    identities: Sequence[str],
    horizon: datetime,
) -> tuple[tuple[str, str], ...]:
    found = dict(current)
    stamp = horizon.isoformat()
    for identity in identities:
        found[identity] = stamp
    return tuple(sorted(found.items()))


def _first_row(state: PipelineState, candidate_id: str, stage: str) -> StageOutcome | None:
    for row in state.outcomes:
        if row.candidate_id == candidate_id and row.stage == stage:
            return row
    return None


def _prov(row: StageOutcome, key: str) -> str | None:
    for name, value in row.provenance:
        if name == key:
            return value
    return None


def _selection_disagrees(state: PipelineState, facts: Sequence[PoolFacts]) -> bool:
    seen = set()
    for fact in facts:
        row = _first_row(state, fact.candidate_id, "selection")
        if (
            row is None
            or _first_row(state, fact.candidate_id, "sweep") is None
            or _first_row(state, fact.candidate_id, "lifecycle") is None
        ):
            return True
        seen.add(
            (
                _prov(row, "winner_id"),
                _prov(row, "selection_status"),
                _prov(row, "winning_tier"),
                row.reason,
                row.rule_ids,
            )
        )
    return len(seen) != 1


def _freeze_fact(fact: PoolFacts) -> PoolFacts:
    """Copy sequence fields so the snapshot does not alias a caller list."""
    three = None if fact.three is None else tuple(fact.three)
    return replace(
        fact,
        candles=tuple(fact.candles),
        quotes=tuple(fact.quotes),
        poi_candles=tuple(fact.poi_candles),
        three=three,
        minutes=tuple(fact.minutes),
        gaps=tuple(fact.gaps),
        markers=tuple(fact.markers),
        closures=tuple(tuple(pair) for pair in fact.closures),
    )


def _snapshot(fact: PoolFacts) -> PoolFacts:
    try:
        return _freeze_fact(fact)
    except TypeError:
        return fact


def _stamp_evidence(
    current: tuple[tuple[str, PoolFacts], ...],
    facts: Sequence[PoolFacts],
) -> tuple[tuple[str, PoolFacts], ...]:
    found = dict(current)
    for fact in facts:
        if fact.candidate_id not in found:
            found[fact.candidate_id] = _snapshot(fact)
    return tuple(sorted(found.items()))


def _evidence_of(state: PipelineState, identity: str) -> PoolFacts | None:
    for key, snapshot in state.evidence:
        if key == identity:
            return snapshot
    return None


def _evidence_conflict(state: PipelineState, fact: PoolFacts) -> bool:
    """The original PoolFacts must match. Only as_of is allowed to move."""
    stored = _evidence_of(state, fact.candidate_id)
    if stored is None:
        return True
    return _snapshot(fact) != stored


def _provenance_conflict(state: PipelineState, fact: PoolFacts) -> bool:
    lifecycle = _first_row(state, fact.candidate_id, "lifecycle")
    sweep = _first_row(state, fact.candidate_id, "sweep")
    if lifecycle is None or sweep is None:
        return True
    for key, value in _identity(fact):
        if _prov(lifecycle, key) != value:
            return True
    if isinstance(fact.sweep_index, bool) or not isinstance(fact.sweep_index, int):
        return True
    if _prov(sweep, "sweep_index") != str(fact.sweep_index):
        return True
    if fact.sweep_index < 0 or fact.sweep_index >= len(fact.candles):
        return True
    wick = fact.candles[fact.sweep_index]
    if sweep.event_time != wick.open_time:
        return True
    wick_facts = (
        ("wick_open", format(wick.open, "f")),
        ("wick_high", format(wick.high, "f")),
        ("wick_low", format(wick.low, "f")),
        ("wick_close", format(wick.close, "f")),
        ("wick_close_time", wick.close_time.isoformat()),
    )
    for key, value in wick_facts:
        if _prov(sweep, key) != value:
            return True
    prior_confirmation = _prov(sweep, "confirmation_time")
    if prior_confirmation:
        stored_index = _prov(sweep, "confirmation_index")
        if stored_index is None or not stored_index.isdigit():
            return True
        index = int(stored_index)
        if index >= len(fact.candles):
            return True
        if fact.candles[index].close_time.isoformat() != prior_confirmation:
            return True
    return False


def _remembered_selection(state: PipelineState, prepared: Sequence[_Prepared]) -> TierSelection | None:
    row = _first_row(state, prepared[0].fact.candidate_id, "selection")
    if row is None or not row.rule_ids:
        return None
    winner = _prov(row, "winner_id") or ""
    tier = _prov(row, "winning_tier") or ""
    status = _prov(row, "selection_status") or ""
    return TierSelection(
        row.rule_ids[0],
        status,
        row.reason,
        winner or None,
        tier or None,
        tuple(item.candidate for item in prepared),
    )


def _seal_causal(state: PipelineState, result: ExtendResult) -> PipelineState:
    if result.book is state.book:
        return state
    previous = len(state.book.decisions)
    added = tuple(
        _outcome(
            decision.identity,
            "causal",
            _decision_status(decision),
            decision.reason,
            (decision.rule_id,),
            None,
            decision.batch_time,
            (("kind", "batch"),),
        )
        for decision in result.book.decisions[previous:]
    )
    return PipelineState(
        result.book,
        state.outcomes + added,
        state.swings,
        state.candidate_ids,
        state.candidate_horizons,
        state.evidence,
    )


def _decision_status(decision: Decision) -> str:
    if decision.status in _STATES:
        return decision.status
    if decision.status == "accepted":
        return "qualified"
    return "rejected"


def _prepare(
    fact: PoolFacts,
    horizon: datetime,
    evaluator: DisplacementEvaluator,
) -> _Prepared:
    pool = fact.pool
    prefix = _identity(fact)
    consumption = consumption_before_sweep(
        pool,
        fact.candles,
        fact.sweep_index,
        as_of=horizon,
    )
    sweep = observe_sweep(pool, fact.candles, fact.sweep_index, as_of=horizon)
    wick = fact.candles[fact.sweep_index]
    if fact.raid_time is None:
        reference = RaidReference(_RAID_RULE, False, "reference_missing", pool.side, None, None)
    else:
        reference = pre_raid_reference(pool.side, fact.raid_time, fact.quotes)
    poi = _poi(fact, horizon)
    qualification = lifecycle_qualification(
        pool,
        sweep_index=fact.sweep_index,
        consumed=consumption.consumed,
        context=fact.context,
        poi=poi,
        reference_ok=reference.ok,
    )
    distance, distance_note = _distance_of(fact, reference)
    early = (
        _outcome(
            fact.candidate_id,
            "consumption",
            "rejected" if consumption.consumed else "qualified",
            consumption.reason,
            (consumption.rule_id,),
            sweep.timing.event_time,
            None,
            prefix + (("index", "" if consumption.index is None else str(consumption.index)),),
        ),
        _outcome(
            fact.candidate_id,
            "sweep",
            _sweep_status(sweep.status),
            sweep.reason,
            sweep.rule_ids,
            sweep.timing.event_time,
            sweep.timing.availability_time if sweep.timing.knowable else None,
            prefix
            + (
                (
                    "confirmation_time",
                    ""
                    if sweep.timing.availability_time is None
                    else sweep.timing.availability_time.isoformat(),
                ),
                ("knowable", "true" if sweep.timing.knowable else "false"),
                ("sweep_index", str(fact.sweep_index)),
                ("confirmation_index", str(sweep.timing.confirmation_index)),
                ("wick_open", format(wick.open, "f")),
                ("wick_high", format(wick.high, "f")),
                ("wick_low", format(wick.low, "f")),
                ("wick_close", format(wick.close, "f")),
                ("wick_close_time", wick.close_time.isoformat()),
            ),
        ),
        _outcome(
            fact.candidate_id,
            "raid_reference",
            _reference_status(reference),
            reference.reason,
            (reference.rule_id,),
            reference.quote_time,
            None,
            prefix
            + (
                ("price", "" if reference.price is None else format(reference.price, "f")),
                ("reference_side", reference.side),
            ),
        ),
    )
    if poi is not None:
        early = early + (
            _outcome(
                fact.candidate_id,
                "poi",
                _poi_status(poi),
                poi.reason,
                ("U-TF-SEQ",),
                sweep.timing.event_time,
                None,
                prefix
                + (
                    ("touch_index", "" if poi.touch_index is None else str(poi.touch_index)),
                    (
                        "applied_to_lifecycle",
                        "true" if pool.tier == "m5_internal" else "false",
                    ),
                ),
            ),
        )
    early = early + (
        _outcome(
            fact.candidate_id,
            "lifecycle",
            _lifecycle_status(qualification.status),
            qualification.reasons[0] if qualification.reasons else qualification.status,
            qualification.rule_ids,
            sweep.timing.event_time,
            horizon if qualification.status == "yes" else None,
            prefix
            + (
                ("qualification", qualification.status),
                ("reasons", ",".join(qualification.reasons)),
                ("distance_note", distance_note),
            ),
        ),
    )
    observation = fact.delivery if fact.delivery is not None else DeliveryObservation(pool.timeframe)
    verdict = evaluator.evaluate(observation)
    structure_status = "unspecified"
    structure_reason = "fvg_structure_unspecified"
    continuity_status = None
    continuity_reason = None
    composite_status = None
    composite_reason = None
    if fact.three is not None:
        if len(fact.three) != 3:
            raise GapInputError("three candles are required")
        assessed = assess_three_candle(
            fact.three[0],
            fact.three[1],
            fact.three[2],
            fact.minutes,
            as_of=horizon,
            gaps=fact.gaps,
            markers=fact.markers,
            closures=fact.closures,
        )
        structure_status = assessed.structure_status
        structure_reason = assessed.reason
        continuity_status = assessed.continuity.status
        continuity_reason = assessed.continuity.reason
        failed = [row for row in assessed.composite if row.status == "failed"]
        chosen = failed[0] if failed else assessed.composite[0] if assessed.composite else None
        if chosen is not None:
            composite_status = chosen.status
            composite_reason = chosen.reason
    entry, fill, quoted_reason = _quote(fact, horizon)
    age = gap_age(fact.completed_native_candles)
    return _Prepared(
        fact,
        early,
        Candidate(pool, qualification.status, distance, qualification.reasons),
        verdict,
        observation,
        entry,
        fill,
        structure_status,
        continuity_status,
        continuity_reason,
        composite_status,
        composite_reason,
        structure_reason,
        sweep.timing.event_time,
        sweep.timing.availability_time if sweep.timing.knowable else None,
        quoted_reason,
        age.reason,
        age.rule_id,
    )


def _finish(item: _Prepared, selection: TierSelection, horizon: datetime) -> tuple[StageOutcome, ...]:
    fact = item.fact
    prefix = _identity(fact)
    winner = selection.winner_id or ""
    selected = "true" if winner == fact.candidate_id else "false"
    rows = [
        _outcome(
            fact.candidate_id,
            "displacement",
            item.verdict.status,
            item.verdict.reason,
            (item.verdict.rule_id,),
            item.sweep_event,
            item.sweep_availability,
            prefix
            + (
                ("production_qualified", "true" if item.verdict.production_qualified else "false"),
                ("selected", selected),
            ),
        )
    ]
    if fact.delivery is not None and (
        fact.delivery.body_ratio is not None or fact.delivery.range_over_prior_atr is not None
    ):
        report = provisional_baseline_report(
            timeframe=fact.delivery.timeframe,
            body_ratio=fact.delivery.body_ratio,
            range_over_prior_atr=fact.delivery.range_over_prior_atr,
        )
        hit = report.provisional_baseline_hit
        token = "none" if hit is None else "true" if hit else "false"
        rows.append(
            _outcome(
                fact.candidate_id,
                "provisional_screen",
                report.status,
                report.reason,
                (report.rule_id,),
                item.sweep_event,
                None,
                prefix
                + (
                    ("provisional_baseline_hit", token),
                    ("production_qualified", "false"),
                ),
            )
        )
    if fact.three is not None:
        continuity_status = _continuity_status(item.continuity_status)
        rows.append(
            _outcome(
                fact.candidate_id,
                "continuity",
                continuity_status,
                item.continuity_reason or "continuity_missing",
                ("K-CAUSAL-01",),
                item.sweep_event,
                horizon if continuity_status == "qualified" else None,
                prefix,
            )
        )
        if item.composite_reason is not None:
            composite_status = _continuity_status(item.composite_status)
            rows.append(
                _outcome(
                    fact.candidate_id,
                    "composite",
                    composite_status,
                    item.composite_reason,
                    ("K-CAUSAL-01",),
                    item.sweep_event,
                    horizon if composite_status == "qualified" else None,
                    prefix,
                )
            )
    structure_stage = "qualified" if item.structure_status == "discovered" else "indeterminate"
    rows.append(
        _outcome(
            fact.candidate_id,
            "fvg_structure",
            structure_stage,
            item.structure_reason,
            ("K-ENTRY-03",),
            item.sweep_event,
            None,
            prefix + (("discovered_bounds", "none"), ("structure_status", item.structure_status)),
        )
    )
    rows.append(
        _outcome(
            fact.candidate_id,
            "gap_age",
            "pending",
            item.age_reason,
            (item.age_rule,),
            item.sweep_event,
            None,
            prefix + (("expired", "none"),),
        )
    )
    entry_status, entry_reason = _entry_status(item)
    rows.append(
        _outcome(
            fact.candidate_id,
            "entry",
            entry_status,
            entry_reason,
            ("K-ENTRY-04",),
            None if item.entry is None else item.entry.available_time,
            None if item.entry is None else item.entry.available_time,
            prefix
            + (
                ("limit", "" if item.entry is None or item.entry.limit is None else format(item.entry.limit, "f")),
                ("effect", "quote_only"),
            ),
        )
    )
    if item.fill is not None:
        rows.append(
            _outcome(
                fact.candidate_id,
                "fill",
                _fill_status(item.fill.status),
                item.fill.reason,
                (item.fill.rule_id,),
                None,
                None,
                prefix + (("side", item.fill.side), ("effect", "quote_only"), ("setup_effect", "none")),
            )
        )
    review = _review(item)
    tier_status = _tier_status(review)
    rows.append(
        _outcome(
            fact.candidate_id,
            "tier0",
            tier_status,
            review.reasons[0] if review.reasons else "reviewed",
            review.rule_ids,
            item.sweep_event,
            horizon if review.setup_accepted else None,
            prefix
            + (
                ("setup_accepted", "true" if review.setup_accepted else "false"),
                ("selected", selected),
                ("winner_id", winner),
                ("reasons", ",".join(review.reasons)),
            ),
        )
    )
    for rule_id, reason in _UNRESOLVED:
        rows.append(
            _outcome(
                fact.candidate_id,
                "blocker",
                "indeterminate",
                reason,
                (rule_id,),
                item.sweep_event,
                None,
                prefix + (("evaluated", "false"), ("result", "blocked")),
            )
        )
    return tuple(rows)


def _ordered_rows(
    prepared: Sequence[_Prepared],
    selection: TierSelection,
    post: Sequence[tuple[StageOutcome, ...]],
    horizon: datetime,
) -> tuple[StageOutcome, ...]:
    rows: list[StageOutcome] = []
    for item in prepared:
        rows.extend(item.early)
    rows.extend(_selection_rows(selection, horizon))
    for extra in post:
        rows.extend(extra)
    return tuple(rows)


def _selection_rows(selection: TierSelection, horizon: datetime) -> tuple[StageOutcome, ...]:
    preserved = ",".join(item.pool.pool_id for item in selection.candidates)
    rows = []
    for item in selection.candidates:
        status, reason = _competition_status(selection, item.pool.pool_id)
        rows.append(
            _outcome(
                item.pool.pool_id,
                "selection",
                status,
                reason,
                (selection.rule_id,),
                None,
                horizon if status == "qualified" else None,
                (
                    ("candidate_id", item.pool.pool_id),
                    ("pool_id", item.pool.pool_id),
                    ("source_category", item.pool.source_category),
                    ("timeframe", item.pool.timeframe),
                    ("tier", item.pool.tier),
                    ("side", item.pool.side),
                    ("winner_id", selection.winner_id or ""),
                    ("winning_tier", selection.winning_tier or ""),
                    ("selection_status", selection.status),
                    ("preserved", preserved),
                    ("qualification", item.qualification),
                ),
            )
        )
    return tuple(rows)


def _review(item: _Prepared) -> Tier0Assessment:
    return assess_tier0(
        item.fact.symbol,
        evaluator=_BoundEvaluator(item.verdict),
        observation=item.observation,
        entry=item.entry,
        fill=item.fill,
        structure_status=item.structure_status,
    )


def _quote(
    fact: PoolFacts,
    horizon: datetime,
) -> tuple[EntryQuote | None, FillAssessment | None, str | None]:
    lower = fact.selected_low
    upper = fact.selected_high
    timeframe = fact.selected_timeframe
    opened = fact.c3_open
    closed = fact.c3_close
    present = (
        lower is not None,
        upper is not None,
        bool(timeframe),
        opened is not None,
        closed is not None,
    )
    if not any(present):
        fill = None
        if fact.fill_side is not None:
            fill = assess_limit_fill(
                side=fact.fill_side,
                limit=None,
                bid=fact.fill_bid,
                ask=fact.fill_ask,
            )
        return None, fill, "bounds_not_selected"
    if not all(present) or lower is None or upper is None or opened is None or closed is None:
        return None, None, "bounds_incomplete"
    quoted = selected_gap_quote(
        low=lower,
        high=upper,
        timeframe=timeframe or "",
        c3_open_time=opened,
        c3_close_time=closed,
        as_of=horizon,
        prior_atr=fact.prior_atr,
        atr_available_time=fact.atr_available_time,
        side=fact.fill_side,
        bid=fact.fill_bid,
        ask=fact.fill_ask,
        completed_native_candles=fact.completed_native_candles,
    )
    return quoted.entry, quoted.fill, quoted.reason


def _poi(fact: PoolFacts, horizon: datetime) -> PoiInteraction | None:
    pool = fact.pool
    supplied = fact.poi_zone is not None or fact.poi_context_valid is not None
    if pool.tier != "m5_internal" and not supplied:
        return None
    candles = fact.poi_candles if fact.poi_candles else fact.candles
    return assess_poi_interaction(
        zone=fact.poi_zone,
        context_valid=fact.poi_context_valid,
        candles=candles,
        sweep_index=fact.sweep_index,
        as_of=horizon,
    )


def _distance_of(fact: PoolFacts, reference: RaidReference) -> tuple[Decimal | None, str]:
    measured = reference_distance(fact.pool.level, reference)
    caller = _number(fact.distance)
    if caller is not None and measured is not None and caller != measured:
        return None, "distance_conflict"
    if caller is not None:
        return caller, "caller_distance"
    if measured is not None:
        return measured, "reference_distance"
    return None, "distance_missing"


def _number(value: Decimal | int | None) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        raise PoolsError("distance")
    number = Decimal(value)
    if not number.is_finite():
        raise PoolsError("distance")
    return number


def _identity(fact: PoolFacts) -> tuple[tuple[str, str], ...]:
    pool = fact.pool
    return (
        ("candidate_id", fact.candidate_id),
        ("pool_id", pool.pool_id),
        ("source_category", pool.source_category),
        ("timeframe", pool.timeframe),
        ("tier", pool.tier),
        ("side", pool.side),
        ("symbol", fact.symbol),
        ("level", format(pool.level, "f")),
        ("confirmed_index", str(pool.confirmed_index)),
        ("pool_confirmation_time", pool.confirmation_time.isoformat()),
    )


def _competition_status(selection: TierSelection, pool_id: str) -> tuple[str, str]:
    if selection.status == "selected" and selection.winner_id == pool_id:
        return "qualified", selection.reason
    if selection.status == "selected":
        return "rejected", "not_selected"
    if selection.status == "unresolved":
        return "pending", selection.reason
    return "rejected", selection.reason


def _continuity_status(status: str | None) -> str:
    if status == "passed":
        return "qualified"
    if status == "failed":
        return "rejected"
    return "indeterminate"


def _sweep_status(status: str) -> str:
    if status == "raid_observed":
        return "qualified"
    if status == "pending_confirmation":
        return "pending"
    return "rejected"


def _reference_status(reference: RaidReference) -> str:
    if reference.ok:
        return "qualified"
    if reference.reason == "reference_missing":
        return "pending"
    return "rejected"


def _poi_status(poi: PoiInteraction) -> str:
    if poi.ok:
        return "qualified"
    if poi.reason in {"poi_context_unresolved", "forming_sweep_bar"}:
        return "pending"
    return "rejected"


def _lifecycle_status(status: str) -> str:
    if status == "yes":
        return "qualified"
    if status == "no":
        return "rejected"
    return "pending"


def _entry_status(item: _Prepared) -> tuple[str, str]:
    if item.quoted_reason == "bounds_not_selected":
        return "pending", "bounds_not_selected"
    if item.quoted_reason == "bounds_incomplete":
        return "rejected", "bounds_incomplete"
    if item.entry is None:
        return "rejected", item.quoted_reason or "entry_missing"
    if item.entry.status == "ready":
        return "qualified", item.entry.reason
    if item.entry.status == "unavailable":
        return "pending", item.entry.reason
    return "rejected", item.entry.reason


def _fill_status(status: str) -> str:
    if status == "quote_reaches_limit":
        return "qualified"
    if status in {"quote_missing", "unavailable"}:
        return "pending"
    return "rejected"


def _tier_status(review: Tier0Assessment) -> str:
    if review.setup_accepted:
        return "qualified"
    if "instrument_not_traded" in review.reasons:
        return "rejected"
    if review.delivery.status == "pending":
        return "pending"
    return "indeterminate"


def _outcome(
    candidate_id: str,
    stage: str,
    status: str,
    reason: str,
    rule_ids: tuple[str, ...],
    event_time: datetime | None,
    availability_time: datetime | None,
    provenance: tuple[tuple[str, str], ...],
) -> StageOutcome:
    if status not in _STATES:
        raise PipelineError("stage status is outside the closed set")
    return StageOutcome(
        candidate_id,
        stage,
        status,
        reason,
        rule_ids,
        event_time,
        availability_time,
        provenance,
    )


def _merge(
    existing: tuple[StageOutcome, ...],
    fresh: tuple[StageOutcome, ...],
) -> tuple[StageOutcome, ...]:
    seen = set(existing)
    added = [item for item in fresh if item not in seen]
    return existing + tuple(added)

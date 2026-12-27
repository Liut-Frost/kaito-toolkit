"""Fail-closed demo execution gateway.

A demo identity is the triple broker, server, and account fingerprint.
The shipped configuration contains one verified Exness demo triple.
A missing fingerprint fails closed. Live and real modes are rejected.
A generic execution flag cannot change that.

Order and modify stay blocked. K-RISK-REL caps the structural distance
at 10 pips, the buffer beyond invalidation at 5 pips, and the total
entry-to-stop distance at 15 pips. A buy anchor is the low of the
originating sell-side sweep. A sell anchor is the high of the originating
buy-side sweep. submit does not receive that provenance, so order and
modify stay fail closed. This module does not calculate a position size.

The default account reader and the default transport perform no I/O.
No mutation tool is wired from here.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Protocol

DEMO_EXECUTION_SCOPE = "demo-execution"
MARKET_DATA_READ_SCOPE = "market-data-read"

ACCOUNT_METADATA_UNAVAILABLE = "account_metadata_unavailable"
ACCOUNT_METADATA_INCOMPLETE = "account_metadata_incomplete"
ACCOUNT_METADATA_STALE = "account_metadata_stale"
ACCOUNT_MODE_NOT_DEMO = "account_mode_not_demo"
LIVE_ACCOUNT_REJECTED = "live_account_rejected"
DEMO_ACTIVATION_PENDING = "demo_activation_pending"
FINGERPRINT_MISSING = "fingerprint_missing"
IDENTITY_MISMATCH = "identity_mismatch"
MISSING_EXECUTION_SCOPE = "missing_execution_scope"
STOP_ANCHOR_UNRESOLVED = "stop_anchor_unresolved"
STOP_SIDE_MISMATCH = "stop_side_mismatch"
STOP_DISTANCE_EXCEEDS_CAP = "stop_distance_exceeds_cap"
STOP_DISTANCE_INCONSISTENT = "stop_distance_inconsistent"
STOP_DISTANCE_INVALID = "stop_distance_invalid"
ENTRY_NOT_AT_CE = "entry_not_at_ce"
PIP_METADATA_UNAVAILABLE = "pip_metadata_unavailable"
TARGET_MISMATCH = "target_mismatch"
PROTECTIVE_STOP_VALIDATED = "protective_stop_validated"
RISK_RELATIONSHIP = "structural_10_buffer_5_total_15"
STRUCTURAL_STOP_MAX_PIPS = 10
BUFFER_MAX_PIPS = 5
TOTAL_SL_MAX_PIPS = 15
REWARD_R_MULTIPLE = 3
_BUY = "buy"
_SELL = "sell"
_SELL_SIDE = "sell_side"
_BUY_SIDE = "buy_side"
_SWEEP_LOW = "sweep_low"
_SWEEP_HIGH = "sweep_high"
EXECUTION_TRANSPORT_UNAVAILABLE = "execution_transport_unavailable"
LOCAL_DEMO_AUTHORIZED = "local_demo_authorized"
EXECUTION_FLAG_INVALID = "execution_flag_invalid"
UNRECOGNIZED_OPERATION = "unrecognized_operation"

_MUTATIONS = frozenset({"order", "modify", "cancel", "close"})
_RISK_BLOCKED = frozenset({"order", "modify"})
_KNOWN_SCOPES = frozenset({DEMO_EXECUTION_SCOPE, MARKET_DATA_READ_SCOPE})
_LIVE_MODES = frozenset({"live", "real"})
_FINGERPRINT = re.compile(r"[0-9a-f]{12}")


def _finite_decimal(value: object) -> Decimal | None:
    """Convert one int, Decimal, or finite float. A bool is rejected."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, int):
        number = Decimal(value)
    elif isinstance(value, float):
        if not math.isfinite(value):
            return None
        number = Decimal(str(value))
    else:
        return None
    if not number.is_finite():
        return None
    return number


def _positive_decimal(value: object) -> Decimal | None:
    """Return a positive finite decimal.

    An int, a Decimal, a finite float, or a decimal string is accepted.
    Zero, a bool, a blank string, and a non-finite value are rejected.
    """
    if isinstance(value, str):
        text = value.strip()
        if text == "":
            return None
        try:
            number = Decimal(text)
        except InvalidOperation:
            return None
        if not number.is_finite() or number <= 0:
            return None
        return number
    number = _finite_decimal(value)
    if number is None or number <= 0:
        return None
    return number


def validate_stop_distances(
    structural_pips: object,
    buffer_pips: object,
    total_pips: object,
) -> str | None:
    """Check K-RISK-REL pip caps.

    The total is the structural distance plus the buffer. Each distance
    must be a positive int, Decimal, or finite float. A string is invalid
    here. Structural distance is at most 10 pips, the buffer is at most 5
    pips, and the total is at most 15 pips. None means the counts satisfy
    those caps. This function does not return a price, a size, or an order.
    """
    structural = _finite_decimal(structural_pips)
    buffer = _finite_decimal(buffer_pips)
    total = _finite_decimal(total_pips)
    if (
        structural is None
        or buffer is None
        or total is None
        or structural <= 0
        or buffer <= 0
        or total <= 0
    ):
        return STOP_DISTANCE_INVALID
    if (
        structural > Decimal(STRUCTURAL_STOP_MAX_PIPS)
        or buffer > Decimal(BUFFER_MAX_PIPS)
        or total > Decimal(TOTAL_SL_MAX_PIPS)
    ):
        return STOP_DISTANCE_EXCEEDS_CAP
    if structural + buffer != total:
        return STOP_DISTANCE_INCONSISTENT
    return None


@dataclass(frozen=True)
class SweepProvenance:
    """One originating liquidity sweep. Any other extreme is not this anchor."""

    sweep_id: str
    pool_side: str
    extreme_kind: str
    extreme_price: object
    unambiguous: bool
    fresh: bool
    candidate_count: int


@dataclass(frozen=True)
class InstrumentPipMetadata:
    """Caller-supplied pip size. This package stores no symbol pip table."""

    symbol: str
    pip_size: object


@dataclass(frozen=True)
class ProtectiveStopEvaluation:
    """A risk quote. accepted does not authorize an order or a position size."""

    accepted: bool
    reason: str
    target_price: Decimal | None
    reward_multiple: Decimal | None


def _reject_stop(reason: str) -> ProtectiveStopEvaluation:
    return ProtectiveStopEvaluation(False, reason, None, None)


def _provenance_reason(side: str, provenance: SweepProvenance | None) -> str | None:
    if side not in (_BUY, _SELL) or not isinstance(provenance, SweepProvenance):
        return STOP_ANCHOR_UNRESOLVED
    if not isinstance(provenance.sweep_id, str) or provenance.sweep_id.strip() == "":
        return STOP_ANCHOR_UNRESOLVED
    if provenance.unambiguous is not True or provenance.fresh is not True:
        return STOP_ANCHOR_UNRESOLVED
    if isinstance(provenance.candidate_count, bool) or provenance.candidate_count != 1:
        return STOP_ANCHOR_UNRESOLVED
    if side == _BUY:
        expected = (_SELL_SIDE, _SWEEP_LOW)
    else:
        expected = (_BUY_SIDE, _SWEEP_HIGH)
    if (provenance.pool_side, provenance.extreme_kind) != expected:
        return STOP_ANCHOR_UNRESOLVED
    return None


def _metadata_pip_size(metadata: InstrumentPipMetadata | None) -> Decimal | None:
    if not isinstance(metadata, InstrumentPipMetadata):
        return None
    if not isinstance(metadata.symbol, str) or metadata.symbol.strip() == "":
        return None
    return _positive_decimal(metadata.pip_size)


def evaluate_protective_stop(
    *,
    side: str,
    entry: object,
    anchor: object,
    stop: object,
    structural_pips: object,
    buffer_pips: object,
    total_pips: object,
    fvg_low: object,
    fvg_high: object,
    provenance: SweepProvenance | None,
    pip_metadata: InstrumentPipMetadata | None,
    target: object | None = None,
) -> ProtectiveStopEvaluation:
    """Validate one buy or sell protective stop and its 1:3 target.

    The buy anchor is the low of the one originating sell-side sweep, and
    the stop is below that low. The sell anchor is the high of the one
    originating buy-side sweep, and the stop is above that high. Entry is
    the midpoint of the supplied FVG. Distances must be positive and inside
    the 10, 5, and 15 pip caps. A missing pip size is not replaced. This
    result is not an order and it has no position size.
    """
    provenance_reason = _provenance_reason(side, provenance)
    if provenance_reason is not None:
        return _reject_stop(provenance_reason)
    pip_size = _metadata_pip_size(pip_metadata)
    if pip_size is None:
        return _reject_stop(PIP_METADATA_UNAVAILABLE)
    entry_price = _positive_decimal(entry)
    anchor_price = _positive_decimal(anchor)
    stop_price = _positive_decimal(stop)
    gap_low = _positive_decimal(fvg_low)
    gap_high = _positive_decimal(fvg_high)
    extreme_price = _positive_decimal(provenance.extreme_price) if provenance is not None else None
    if None in (entry_price, anchor_price, stop_price, gap_low, gap_high, extreme_price):
        return _reject_stop(STOP_DISTANCE_INVALID)
    assert entry_price is not None
    assert anchor_price is not None
    assert stop_price is not None
    assert gap_low is not None
    assert gap_high is not None
    assert extreme_price is not None
    if gap_low >= gap_high or entry_price != (gap_low + gap_high) / 2:
        return _reject_stop(ENTRY_NOT_AT_CE)
    if anchor_price != extreme_price:
        return _reject_stop(STOP_ANCHOR_UNRESOLVED)
    if side == _BUY:
        if not (entry_price > anchor_price and stop_price < anchor_price):
            return _reject_stop(STOP_SIDE_MISMATCH)
        structural_price = entry_price - anchor_price
        buffer_price = anchor_price - stop_price
    else:
        if not (entry_price < anchor_price and stop_price > anchor_price):
            return _reject_stop(STOP_SIDE_MISMATCH)
        structural_price = anchor_price - entry_price
        buffer_price = stop_price - anchor_price
    derived_structural = structural_price / pip_size
    derived_buffer = buffer_price / pip_size
    derived_total = structural_price + buffer_price
    derived_total_pips = derived_total / pip_size
    supplied_structural = _positive_decimal(structural_pips)
    supplied_buffer = _positive_decimal(buffer_pips)
    supplied_total = _positive_decimal(total_pips)
    supplied = validate_stop_distances(supplied_structural, supplied_buffer, supplied_total)
    derived = validate_stop_distances(derived_structural, derived_buffer, derived_total_pips)
    if supplied == STOP_DISTANCE_INVALID or derived == STOP_DISTANCE_INVALID:
        return _reject_stop(STOP_DISTANCE_INVALID)
    if supplied == STOP_DISTANCE_EXCEEDS_CAP or derived == STOP_DISTANCE_EXCEEDS_CAP:
        return _reject_stop(STOP_DISTANCE_EXCEEDS_CAP)
    if (
        supplied == STOP_DISTANCE_INCONSISTENT
        or derived == STOP_DISTANCE_INCONSISTENT
        or supplied_structural != derived_structural
        or supplied_buffer != derived_buffer
        or supplied_total != derived_total_pips
    ):
        return _reject_stop(STOP_DISTANCE_INCONSISTENT)
    reward = Decimal(REWARD_R_MULTIPLE) * derived_total
    if side == _BUY:
        target_price = entry_price + reward
    else:
        target_price = entry_price - reward
    if target is not None and _positive_decimal(target) != target_price:
        return _reject_stop(TARGET_MISMATCH)
    return ProtectiveStopEvaluation(
        True,
        PROTECTIVE_STOP_VALIDATED,
        target_price,
        Decimal(REWARD_R_MULTIPLE),
    )


def redact_identifier(value: str | None) -> str:
    """Return a short fingerprint. The raw identifier is not retained."""
    if value is None:
        return "unset"
    text = value.strip()
    if text == "":
        return "unset"
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return "sha256:" + digest


def _clean_text(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text == "":
        return None
    return text


def _clean_fingerprint(value: str | None) -> str | None:
    text = _clean_text(value)
    if text is None or _FINGERPRINT.fullmatch(text) is None:
        return None
    return text


@dataclass(frozen=True)
class DemoIdentity:
    """Broker, server, and account fingerprint. A loose string is not an identity.

    fingerprint is 12 lowercase hex characters. A raw login cannot be stored here.
    """

    broker: str
    server: str
    fingerprint: str

    def __post_init__(self) -> None:
        broker = _clean_text(self.broker)
        server = _clean_text(self.server)
        fingerprint = _clean_fingerprint(self.fingerprint)
        if broker is None or server is None or fingerprint is None:
            raise ValueError("demo identity requires broker, server, and a 12-hex fingerprint")
        object.__setattr__(self, "broker", broker)
        object.__setattr__(self, "server", server)
        object.__setattr__(self, "fingerprint", fingerprint)


VERIFIED_EXNESS_DEMO = DemoIdentity(
    broker="Exness (KE) Limited",
    server="ExnessKE-MT5Trial10",
    fingerprint="78f17a97e099",
)


@dataclass(frozen=True)
class DemoExecutionConfig:
    """Structured demo identities. None selects the verified Exness triple.

    An explicit empty set means activation is pending. There is no live-enable field.
    """

    demo_identities: frozenset[DemoIdentity] | None = None

    def __post_init__(self) -> None:
        if self.demo_identities is None:
            chosen: frozenset[DemoIdentity] = frozenset({VERIFIED_EXNESS_DEMO})
        else:
            chosen = self.demo_identities
        cleaned: list[DemoIdentity] = []
        for item in chosen:
            if not isinstance(item, DemoIdentity):
                raise TypeError("demo identities must be DemoIdentity values")
            cleaned.append(item)
        object.__setattr__(self, "demo_identities", frozenset(cleaned))


@dataclass(frozen=True)
class AccountSnapshot:
    """Fresh account metadata supplied by an injected reader.

    mode is accepted only when it is the exact word demo after trimming and
    case folding. Numeric trade-mode codes and other aliases are not demo.
    broker, server, and fingerprint are matched as one triple.
    """

    ok: bool
    mode: str | None
    broker: str | None
    server: str | None
    fingerprint: str | None
    fresh: bool | None


@dataclass(frozen=True)
class TransportResult:
    """Local transport outcome. ok is not a broker fill receipt."""

    ok: bool


class AccountReader(Protocol):
    def read_account(self) -> AccountSnapshot:
        """Return the current account snapshot or raise if it cannot be read."""


class ExecutionTransport(Protocol):
    def dispatch(self, operation: str) -> TransportResult:
        """Accept a mutation name. Implementations must not expect secrets."""


class _UnavailableAccountReader:
    def read_account(self) -> AccountSnapshot:
        return AccountSnapshot(
            ok=False,
            mode=None,
            broker=None,
            server=None,
            fingerprint=None,
            fresh=None,
        )


class _UnavailableTransport:
    def dispatch(self, operation: str) -> TransportResult:
        del operation
        return TransportResult(ok=False)


@dataclass(frozen=True)
class ExecutionDecision:
    """Auditable authorization and result. Free text from callers is omitted."""

    decision: str
    reason: str
    operation: str
    scope: str
    account_mode: str
    account_authorized: bool
    identity_redacted: str
    transport_called: bool
    execution_requested: bool

    def audit_dict(self) -> dict[str, object]:
        return {
            "decision": self.decision,
            "reason": self.reason,
            "operation": self.operation,
            "scope": self.scope,
            "account_mode": self.account_mode,
            "account_authorized": self.account_authorized,
            "identity": self.identity_redacted,
            "transport_called": self.transport_called,
            "execution_requested": self.execution_requested,
        }


def _mode_class(mode: str | None) -> str:
    if not isinstance(mode, str) or mode.strip() == "":
        return "missing"
    key = mode.strip().casefold()
    if key == "demo":
        return "demo"
    if key in _LIVE_MODES:
        return key
    return "other"


def _presented_redaction(broker: str | None, server: str | None, fingerprint: str | None) -> str:
    """Hash a complete presented triple. An unusable fingerprint is not retained."""
    clean_fp = _clean_fingerprint(fingerprint)
    clean_broker = _clean_text(broker)
    clean_server = _clean_text(server)
    if clean_fp is None or clean_broker is None or clean_server is None:
        return "unset"
    canonical = clean_broker + "\n" + clean_server + "\n" + clean_fp
    return redact_identifier(canonical)


class DemoExecutionGateway:
    """Single mutation entry for order, modify, cancel, and close.

    submit is the only public mutation method. Research code has no second
    entry on this object. The execution_requested flag is recorded and then
    ignored: it cannot authorize a live account or skip a failed check.
    """

    def __init__(
        self,
        config: DemoExecutionConfig | None = None,
        reader: AccountReader | None = None,
        transport: ExecutionTransport | None = None,
    ) -> None:
        self._config = config if config is not None else DemoExecutionConfig()
        self._reader = reader if reader is not None else _UnavailableAccountReader()
        self._transport = transport if transport is not None else _UnavailableTransport()
        self._records: list[ExecutionDecision] = []

    @property
    def records(self) -> tuple[dict[str, object], ...]:
        return tuple(item.audit_dict() for item in self._records)

    def submit(
        self,
        operation: str,
        *,
        scope: str,
        execution_requested: bool = False,
    ) -> ExecutionDecision:
        if not isinstance(execution_requested, bool):
            return self._record(
                reason=EXECUTION_FLAG_INVALID,
                operation="unrecognized",
                scope="unrecognized",
                account_mode="missing",
                account_authorized=False,
                identity_redacted="unset",
                transport_called=False,
                execution_requested=False,
            )

        operation_label = operation if operation in _MUTATIONS else "unrecognized"
        scope_label = scope if scope in _KNOWN_SCOPES else "unrecognized"
        if operation not in _MUTATIONS:
            return self._record(
                reason=UNRECOGNIZED_OPERATION,
                operation=operation_label,
                scope=scope_label,
                account_mode="missing",
                account_authorized=False,
                identity_redacted="unset",
                transport_called=False,
                execution_requested=execution_requested,
            )
        if scope != DEMO_EXECUTION_SCOPE:
            return self._record(
                reason=MISSING_EXECUTION_SCOPE,
                operation=operation_label,
                scope=scope_label,
                account_mode="missing",
                account_authorized=False,
                identity_redacted="unset",
                transport_called=False,
                execution_requested=execution_requested,
            )

        snapshot, failed = self._read_snapshot()
        if failed or snapshot is None or not snapshot.ok:
            return self._record(
                reason=ACCOUNT_METADATA_UNAVAILABLE,
                operation=operation_label,
                scope=scope_label,
                account_mode="missing",
                account_authorized=False,
                identity_redacted="unset",
                transport_called=False,
                execution_requested=execution_requested,
            )

        mode = _mode_class(snapshot.mode)
        broker = _clean_text(snapshot.broker)
        server = _clean_text(snapshot.server)
        fingerprint = _clean_fingerprint(snapshot.fingerprint)
        identity_redacted = _presented_redaction(snapshot.broker, snapshot.server, snapshot.fingerprint)
        if mode == "missing" or broker is None or server is None:
            return self._record(
                reason=ACCOUNT_METADATA_INCOMPLETE,
                operation=operation_label,
                scope=scope_label,
                account_mode=mode,
                account_authorized=False,
                identity_redacted="unset",
                transport_called=False,
                execution_requested=execution_requested,
            )
        if snapshot.fresh is not True:
            return self._record(
                reason=ACCOUNT_METADATA_STALE,
                operation=operation_label,
                scope=scope_label,
                account_mode=mode,
                account_authorized=False,
                identity_redacted=identity_redacted,
                transport_called=False,
                execution_requested=execution_requested,
            )
        if mode in _LIVE_MODES:
            return self._record(
                reason=LIVE_ACCOUNT_REJECTED,
                operation=operation_label,
                scope=scope_label,
                account_mode=mode,
                account_authorized=False,
                identity_redacted=identity_redacted,
                transport_called=False,
                execution_requested=execution_requested,
            )
        if mode != "demo":
            return self._record(
                reason=ACCOUNT_MODE_NOT_DEMO,
                operation=operation_label,
                scope=scope_label,
                account_mode=mode,
                account_authorized=False,
                identity_redacted=identity_redacted,
                transport_called=False,
                execution_requested=execution_requested,
            )
        if fingerprint is None:
            return self._record(
                reason=FINGERPRINT_MISSING,
                operation=operation_label,
                scope=scope_label,
                account_mode=mode,
                account_authorized=False,
                identity_redacted="unset",
                transport_called=False,
                execution_requested=execution_requested,
            )
        if not self._config.demo_identities:
            return self._record(
                reason=DEMO_ACTIVATION_PENDING,
                operation=operation_label,
                scope=scope_label,
                account_mode=mode,
                account_authorized=False,
                identity_redacted=identity_redacted,
                transport_called=False,
                execution_requested=execution_requested,
            )
        matched = any(
            item.broker == broker and item.server == server and item.fingerprint == fingerprint
            for item in self._config.demo_identities
        )
        if not matched:
            return self._record(
                reason=IDENTITY_MISMATCH,
                operation=operation_label,
                scope=scope_label,
                account_mode=mode,
                account_authorized=False,
                identity_redacted=identity_redacted,
                transport_called=False,
                execution_requested=execution_requested,
            )
        if operation in _RISK_BLOCKED:
            return self._record(
                reason=STOP_ANCHOR_UNRESOLVED,
                operation=operation_label,
                scope=scope_label,
                account_mode=mode,
                account_authorized=True,
                identity_redacted=identity_redacted,
                transport_called=False,
                execution_requested=execution_requested,
            )

        called = True
        try:
            outcome = self._transport.dispatch(operation)
        except Exception:
            outcome = None
        if outcome is None or not isinstance(outcome, TransportResult) or not outcome.ok:
            return self._record(
                reason=EXECUTION_TRANSPORT_UNAVAILABLE,
                operation=operation_label,
                scope=scope_label,
                account_mode=mode,
                account_authorized=True,
                identity_redacted=identity_redacted,
                transport_called=called,
                execution_requested=execution_requested,
            )
        return self._record(
            reason=LOCAL_DEMO_AUTHORIZED,
            operation=operation_label,
            scope=scope_label,
            account_mode=mode,
            account_authorized=True,
            identity_redacted=identity_redacted,
            transport_called=True,
            execution_requested=execution_requested,
            decision="accepted",
        )

    def _read_snapshot(self) -> tuple[AccountSnapshot | None, bool]:
        try:
            snapshot = self._reader.read_account()
        except Exception:
            return None, True
        if not isinstance(snapshot, AccountSnapshot):
            return None, True
        return snapshot, False

    def _record(
        self,
        *,
        reason: str,
        operation: str,
        scope: str,
        account_mode: str,
        account_authorized: bool,
        identity_redacted: str,
        transport_called: bool,
        execution_requested: bool,
        decision: str = "rejected",
    ) -> ExecutionDecision:
        record = ExecutionDecision(
            decision=decision,
            reason=reason,
            operation=operation,
            scope=scope,
            account_mode=account_mode,
            account_authorized=account_authorized,
            identity_redacted=identity_redacted,
            transport_called=transport_called,
            execution_requested=execution_requested,
        )
        self._records.append(record)
        return record

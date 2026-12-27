"""Focused tests for the local demo execution gateway."""

from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

from kaito_execution import (
    ACCOUNT_METADATA_INCOMPLETE,
    ACCOUNT_METADATA_STALE,
    ACCOUNT_METADATA_UNAVAILABLE,
    ACCOUNT_MODE_NOT_DEMO,
    BUFFER_MAX_PIPS,
    DEMO_ACTIVATION_PENDING,
    FINGERPRINT_MISSING,
    LOCAL_DEMO_AUTHORIZED,
    DEMO_EXECUTION_SCOPE,
    EXECUTION_TRANSPORT_UNAVAILABLE,
    IDENTITY_MISMATCH,
    LIVE_ACCOUNT_REJECTED,
    MARKET_DATA_READ_SCOPE,
    MISSING_EXECUTION_SCOPE,
    RISK_RELATIONSHIP,
    STOP_ANCHOR_UNRESOLVED,
    STOP_DISTANCE_EXCEEDS_CAP,
    STOP_DISTANCE_INCONSISTENT,
    STOP_DISTANCE_INVALID,
    STRUCTURAL_STOP_MAX_PIPS,
    TOTAL_SL_MAX_PIPS,
    UNRECOGNIZED_OPERATION,
    VERIFIED_EXNESS_DEMO,
    validate_stop_distances,
    AccountSnapshot,
    DemoExecutionConfig,
    DemoExecutionGateway,
    DemoIdentity,
    ExecutionDecision,
)
from kaito_execution.gateway import TransportResult

_FAKE_TOKEN = "bearer-token-GAMMA-should-not-appear"
_FAKE_LOGIN = "login-DELTA-should-not-appear"
_RAW_LOGIN = "12345678"
_FAKE_SERVER = "server-EPSILON-should-not-appear"
_JUSTMARKETS_BROKER = "Just Global Markets Ltd."
_JUSTMARKETS_SERVER = "JustMarkets-Demo"
_PACKAGE = Path(__file__).resolve().parents[2] / "kaito_execution"
_NEEDLES = (
    "MT5_MCP_TOKEN",
    "MetaTrader5",
    "TwelveData",
    "twelvedata",
    "sse_client",
    "order_send",
    "trade_close",
    "socket",
    "urllib",
    "requests",
    "EXECUTION_AUTHORIZED",
    "getenv",
    "environ",
)


class RecordingTransport:
    def __init__(self, ok: bool = True, explode: bool = False) -> None:
        self.operations: list[str] = []
        self.ok = ok
        self.explode = explode

    def dispatch(self, operation: str) -> TransportResult:
        self.operations.append(operation)
        if self.explode:
            raise RuntimeError(_FAKE_TOKEN + _FAKE_LOGIN + _FAKE_SERVER)
        return TransportResult(ok=self.ok)


class StaticReader:
    def __init__(self, snapshot: AccountSnapshot) -> None:
        self.snapshot = snapshot
        self.calls = 0

    def read_account(self) -> AccountSnapshot:
        self.calls += 1
        return self.snapshot


class BoomReader:
    def read_account(self) -> AccountSnapshot:
        raise RuntimeError(_FAKE_TOKEN + " " + _FAKE_LOGIN + " " + _FAKE_SERVER)


def _exness(**overrides: object) -> AccountSnapshot:
    fields: dict[str, object] = {
        "ok": True,
        "mode": "demo",
        "broker": VERIFIED_EXNESS_DEMO.broker,
        "server": VERIFIED_EXNESS_DEMO.server,
        "fingerprint": VERIFIED_EXNESS_DEMO.fingerprint,
        "fresh": True,
    }
    fields.update(overrides)
    return AccountSnapshot(**fields)  # type: ignore[arg-type]


def _gateway(
    snapshot: AccountSnapshot | None = None,
    identities: frozenset[DemoIdentity] | None = None,
    transport: RecordingTransport | None = None,
    reader: StaticReader | None = None,
    empty_config: bool = False,
) -> tuple[DemoExecutionGateway, RecordingTransport]:
    chosen = transport if transport is not None else RecordingTransport()
    chosen_reader = reader if reader is not None else StaticReader(
        snapshot if snapshot is not None else _exness()
    )
    if empty_config:
        config = DemoExecutionConfig(demo_identities=frozenset())
    elif identities is None:
        config = DemoExecutionConfig()
    else:
        config = DemoExecutionConfig(demo_identities=identities)
    return (
        DemoExecutionGateway(config=config, reader=chosen_reader, transport=chosen),
        chosen,
    )


class DemoGatewayTests(unittest.TestCase):
    def _assert_redacted(self, gateway: DemoExecutionGateway, *blobs: object) -> None:
        payload = json.dumps({"records": gateway.records, "extra": blobs}, default=str)
        for secret in (
            _FAKE_TOKEN,
            _FAKE_LOGIN,
            _RAW_LOGIN,
            _FAKE_SERVER,
            VERIFIED_EXNESS_DEMO.fingerprint,
            VERIFIED_EXNESS_DEMO.broker,
            VERIFIED_EXNESS_DEMO.server,
        ):
            self.assertNotIn(secret, payload)

    def test_approved_demo_identity_is_authorized_for_cancel(self) -> None:
        gateway, transport = _gateway()
        decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE, execution_requested=False)
        self.assertEqual(decision.decision, "accepted")
        self.assertEqual(decision.reason, LOCAL_DEMO_AUTHORIZED)
        self.assertTrue(decision.account_authorized)
        self.assertEqual(decision.account_mode, "demo")
        self.assertEqual(transport.operations, ["cancel"])
        self.assertTrue(decision.transport_called)
        self.assertTrue(decision.identity_redacted.startswith("sha256:"))
        self._assert_redacted(gateway, decision.audit_dict())

    def test_close_uses_the_same_submit_entry(self) -> None:
        gateway, transport = _gateway()
        decision = gateway.submit("close", scope=DEMO_EXECUTION_SCOPE)
        self.assertEqual(decision.decision, "accepted")
        self.assertEqual(transport.operations, ["close"])

    def test_live_account_rejected_even_when_execution_flag_is_set(self) -> None:
        gateway, transport = _gateway(snapshot=_exness(mode="LIVE"))
        decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE, execution_requested=True)
        self.assertEqual(decision.reason, LIVE_ACCOUNT_REJECTED)
        self.assertEqual(decision.account_mode, "live")
        self.assertFalse(decision.account_authorized)
        self.assertEqual(decision.decision, "rejected")
        self.assertEqual(transport.operations, [])
        self.assertFalse(decision.transport_called)
        self.assertTrue(decision.execution_requested)
        self._assert_redacted(gateway, decision.audit_dict())

    def test_real_account_rejected_even_if_identity_is_configured(self) -> None:
        gateway, transport = _gateway(snapshot=_exness(mode="real"))
        decision = gateway.submit("close", scope=DEMO_EXECUTION_SCOPE, execution_requested=True)
        self.assertEqual(decision.reason, LIVE_ACCOUNT_REJECTED)
        self.assertEqual(decision.account_mode, "real")
        self.assertEqual(transport.operations, [])

    def test_identity_mismatch_rejected(self) -> None:
        gateway, transport = _gateway(snapshot=_exness(fingerprint="abcdefabcdef"))
        decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE)
        self.assertEqual(decision.reason, IDENTITY_MISMATCH)
        self.assertFalse(decision.account_authorized)
        self.assertEqual(transport.operations, [])
        self._assert_redacted(gateway, decision.audit_dict())

    def test_unavailable_reader_is_rejected_and_redacted(self) -> None:
        transport = RecordingTransport()
        gateway = DemoExecutionGateway(
            config=DemoExecutionConfig(),
            reader=BoomReader(),
            transport=transport,
        )
        decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE)
        self.assertEqual(decision.reason, ACCOUNT_METADATA_UNAVAILABLE)
        self.assertEqual(decision.identity_redacted, "unset")
        self.assertEqual(transport.operations, [])
        self._assert_redacted(gateway, decision.audit_dict())

    def test_failed_snapshot_is_unavailable_even_if_fields_look_complete(self) -> None:
        gateway, transport = _gateway(snapshot=_exness(ok=False))
        decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE)
        self.assertEqual(decision.reason, ACCOUNT_METADATA_UNAVAILABLE)
        self.assertEqual(decision.identity_redacted, "unset")
        self.assertEqual(transport.operations, [])

    def test_missing_account_fields_rejected(self) -> None:
        gateway, transport = _gateway(
            snapshot=AccountSnapshot(
                ok=True, mode=None, broker=None, server=None, fingerprint=None, fresh=True
            )
        )
        decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE)
        self.assertEqual(decision.reason, ACCOUNT_METADATA_INCOMPLETE)
        self.assertEqual(transport.operations, [])
        blank, blank_transport = _gateway(
            snapshot=AccountSnapshot(
                ok=True, mode="  ", broker="  ", server="  ", fingerprint="  ", fresh=True
            )
        )
        self.assertEqual(
            blank.submit("close", scope=DEMO_EXECUTION_SCOPE).reason,
            ACCOUNT_METADATA_INCOMPLETE,
        )
        self.assertEqual(blank_transport.operations, [])

    def test_stale_or_uncertain_freshness_rejected(self) -> None:
        stale, stale_transport = _gateway(snapshot=_exness(fresh=False))
        self.assertEqual(
            stale.submit("cancel", scope=DEMO_EXECUTION_SCOPE).reason,
            ACCOUNT_METADATA_STALE,
        )
        unknown, unknown_transport = _gateway(snapshot=_exness(fresh=None))
        self.assertEqual(
            unknown.submit("cancel", scope=DEMO_EXECUTION_SCOPE).reason,
            ACCOUNT_METADATA_STALE,
        )
        self.assertEqual(stale_transport.operations, [])
        self.assertEqual(unknown_transport.operations, [])

    def test_missing_scope_and_read_scope_rejected_without_account_read(self) -> None:
        reader = StaticReader(_exness())
        transport = RecordingTransport()
        gateway = DemoExecutionGateway(config=DemoExecutionConfig(), reader=reader, transport=transport)
        missing = gateway.submit("cancel", scope="not-a-scope")
        read_scope = gateway.submit("order", scope=MARKET_DATA_READ_SCOPE, execution_requested=True)
        self.assertEqual(missing.reason, MISSING_EXECUTION_SCOPE)
        self.assertEqual(missing.scope, "unrecognized")
        self.assertEqual(read_scope.reason, MISSING_EXECUTION_SCOPE)
        self.assertEqual(read_scope.scope, MARKET_DATA_READ_SCOPE)
        self.assertEqual(reader.calls, 0)
        self.assertEqual(transport.operations, [])

    def test_unconfirmed_mode_alias_is_not_demo(self) -> None:
        gateway, transport = _gateway(snapshot=_exness(mode="ACCOUNT_TRADE_MODE_DEMO"))
        decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE, execution_requested=True)
        self.assertEqual(decision.reason, ACCOUNT_MODE_NOT_DEMO)
        self.assertEqual(decision.account_mode, "other")
        self.assertEqual(transport.operations, [])

    def test_empty_config_keeps_activation_pending(self) -> None:
        gateway, transport = _gateway(empty_config=True)
        decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE, execution_requested=True)
        self.assertEqual(decision.reason, DEMO_ACTIVATION_PENDING)
        self.assertFalse(decision.account_authorized)
        self.assertEqual(transport.operations, [])
        self._assert_redacted(gateway, decision.audit_dict())

    def test_order_and_modify_fail_closed_while_anchor_is_unnamed(self) -> None:
        gateway, transport = _gateway()
        order = gateway.submit("order", scope=DEMO_EXECUTION_SCOPE, execution_requested=True)
        modify = gateway.submit("modify", scope=DEMO_EXECUTION_SCOPE)
        self.assertEqual(order.reason, STOP_ANCHOR_UNRESOLVED)
        self.assertEqual(modify.reason, STOP_ANCHOR_UNRESOLVED)
        self.assertTrue(order.account_authorized)
        self.assertTrue(modify.account_authorized)
        self.assertEqual(order.decision, "rejected")
        self.assertEqual(modify.decision, "rejected")
        self.assertFalse(order.transport_called)
        self.assertFalse(modify.transport_called)
        self.assertEqual(transport.operations, [])
        self.assertEqual([item["reason"] for item in gateway.records], [
            STOP_ANCHOR_UNRESOLVED,
            STOP_ANCHOR_UNRESOLVED,
        ])
        blocked_fields = (
            "size",
            "price",
            "stop",
            "stop_price",
            "risk_distance",
            "target",
            "lots",
            "volume",
            "buffer",
        )
        for decision in (order, modify):
            audit = decision.audit_dict()
            for field in blocked_fields:
                self.assertNotIn(field, audit)
            self.assertNotIn(TOTAL_SL_MAX_PIPS, audit.values())
            self.assertNotIn(STRUCTURAL_STOP_MAX_PIPS, audit.values())
            self.assertNotIn(BUFFER_MAX_PIPS, audit.values())
            self.assertNotIn(25, audit.values())

    def test_default_gateway_fails_closed_without_transport_call(self) -> None:
        gateway = DemoExecutionGateway()
        decision = gateway.submit("close", scope=DEMO_EXECUTION_SCOPE)
        self.assertEqual(decision.reason, ACCOUNT_METADATA_UNAVAILABLE)
        self.assertFalse(decision.transport_called)
        self.assertEqual(gateway.records[0]["transport_called"], False)

    def test_refusing_transport_is_not_an_authorization(self) -> None:
        gateway, transport = _gateway(transport=RecordingTransport(ok=False))
        decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE)
        self.assertEqual(decision.reason, EXECUTION_TRANSPORT_UNAVAILABLE)
        self.assertTrue(decision.account_authorized)
        self.assertTrue(decision.transport_called)
        self.assertEqual(decision.decision, "rejected")
        self.assertEqual(transport.operations, ["cancel"])

    def test_transport_exception_is_redacted(self) -> None:
        gateway, transport = _gateway(transport=RecordingTransport(explode=True))
        decision = gateway.submit("close", scope=DEMO_EXECUTION_SCOPE)
        self.assertEqual(decision.reason, EXECUTION_TRANSPORT_UNAVAILABLE)
        self.assertTrue(decision.transport_called)
        self.assertEqual(transport.operations, ["close"])
        self._assert_redacted(gateway, decision.audit_dict())

    def test_mutations_have_no_bypass_surface(self) -> None:
        import kaito_execution as package

        for name in (
            "order",
            "modify",
            "cancel",
            "close",
            "order_send",
            "trade_close_single_position",
            "connect",
        ):
            self.assertNotIn(name, package.__all__)
            self.assertFalse(hasattr(package, name))
        public = [name for name in dir(DemoExecutionGateway) if not name.startswith("_")]
        self.assertEqual(public, ["records", "submit"])
        for operation in ("order", "modify", "cancel", "close"):
            self.assertFalse(hasattr(DemoExecutionGateway, operation))

    def test_raw_secrets_are_not_echoed_as_operation_or_scope(self) -> None:
        gateway, transport = _gateway()
        decision = gateway.submit(_FAKE_TOKEN, scope=_FAKE_SERVER)
        self.assertEqual(decision.reason, UNRECOGNIZED_OPERATION)
        self.assertEqual(decision.operation, "unrecognized")
        self.assertEqual(decision.scope, "unrecognized")
        self.assertEqual(transport.operations, [])
        self._assert_redacted(gateway, decision.audit_dict())

    def test_non_bool_execution_flag_is_rejected(self) -> None:
        gateway, transport = _gateway()
        decision = gateway.submit(
            "cancel",
            scope=DEMO_EXECUTION_SCOPE,
            execution_requested="true",  # type: ignore[arg-type]
        )
        self.assertEqual(decision.decision, "rejected")
        self.assertNotEqual(decision.reason, LOCAL_DEMO_AUTHORIZED)
        self.assertEqual(transport.operations, [])

    def test_package_source_has_no_broker_client(self) -> None:
        sources = sorted(_PACKAGE.glob("*.py"))
        self.assertEqual([path.name for path in sources], ["__init__.py", "gateway.py"])
        combined = "\n".join(path.read_text(encoding="utf-8") for path in sources)
        for needle in _NEEDLES:
            self.assertNotIn(needle, combined, needle)
        self.assertIn(STOP_ANCHOR_UNRESOLVED, combined)
        self.assertNotIn("stop_relationship_unresolved", combined)
        self.assertIn("def submit", combined)
        self.assertIn(VERIFIED_EXNESS_DEMO.fingerprint, combined)
        self.assertNotIn("JustMarkets", combined)
        self.assertNotIn(_RAW_LOGIN, combined)
        self.assertNotIn("trade_math", combined)
        self.assertNotIn("build_trade_plan", combined)
        self.assertNotIn("option_b", combined)
        self.assertNotIn("PROTECTIVE_DISTANCE_CEILING_PIPS", combined)

    def test_audit_dict_is_the_decision_record(self) -> None:
        gateway, _transport = _gateway()
        decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE)
        self.assertIsInstance(decision, ExecutionDecision)
        self.assertEqual(gateway.records, (decision.audit_dict(),))
        self.assertNotIn(_FAKE_LOGIN, json.dumps(decision.audit_dict()))
        self.assertNotIn(VERIFIED_EXNESS_DEMO.fingerprint, json.dumps(decision.audit_dict()))

    def test_shipped_config_is_only_the_verified_exness_triple(self) -> None:
        config = DemoExecutionConfig()
        self.assertEqual(config.demo_identities, frozenset({VERIFIED_EXNESS_DEMO}))
        self.assertEqual(VERIFIED_EXNESS_DEMO.broker, "Exness (KE) Limited")
        self.assertEqual(VERIFIED_EXNESS_DEMO.server, "ExnessKE-MT5Trial10")
        self.assertEqual(VERIFIED_EXNESS_DEMO.fingerprint, "78f17a97e099")

    def test_exact_exness_identity_is_accepted_only_when_fresh_demo(self) -> None:
        gateway, transport = _gateway()
        decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE)
        self.assertEqual(decision.decision, "accepted")
        self.assertEqual(decision.reason, LOCAL_DEMO_AUTHORIZED)
        self.assertEqual(transport.operations, ["cancel"])
        stale, stale_transport = _gateway(snapshot=_exness(fresh=False))
        self.assertEqual(
            stale.submit("cancel", scope=DEMO_EXECUTION_SCOPE).reason,
            ACCOUNT_METADATA_STALE,
        )
        self.assertEqual(stale_transport.operations, [])

    def test_wrong_broker_server_or_fingerprint_rejected(self) -> None:
        cases = (
            _exness(broker="Other Broker Ltd."),
            _exness(server="ExnessKE-MT5Trial11"),
            _exness(fingerprint="abcdefabcdef"),
        )
        for snapshot in cases:
            gateway, transport = _gateway(snapshot=snapshot)
            decision = gateway.submit("close", scope=DEMO_EXECUTION_SCOPE, execution_requested=True)
            self.assertEqual(decision.reason, IDENTITY_MISMATCH)
            self.assertFalse(decision.account_authorized)
            self.assertEqual(transport.operations, [])
            self._assert_redacted(gateway, decision.audit_dict())

    def test_missing_fingerprint_rejects_justmarkets_and_exness_shapes(self) -> None:
        justmarkets = AccountSnapshot(
            ok=True,
            mode="demo",
            broker=_JUSTMARKETS_BROKER,
            server=_JUSTMARKETS_SERVER,
            fingerprint=None,
            fresh=True,
        )
        exness_without_fp = _exness(fingerprint=None)
        raw_login = _exness(fingerprint=_RAW_LOGIN)
        for snapshot in (justmarkets, exness_without_fp, raw_login):
            gateway, transport = _gateway(snapshot=snapshot)
            decision = gateway.submit("cancel", scope=DEMO_EXECUTION_SCOPE, execution_requested=True)
            self.assertEqual(decision.reason, FINGERPRINT_MISSING)
            self.assertEqual(decision.identity_redacted, "unset")
            self.assertEqual(transport.operations, [])
            self._assert_redacted(gateway, decision.audit_dict())
        with self.assertRaises(ValueError):
            DemoIdentity(
                broker=_JUSTMARKETS_BROKER,
                server=_JUSTMARKETS_SERVER,
                fingerprint="",
            )

    def test_loose_string_is_not_a_demo_identity(self) -> None:
        with self.assertRaises(TypeError):
            DemoExecutionConfig(demo_identities=frozenset({"ExnessKE-MT5Trial10"}))  # type: ignore[arg-type]

    def test_total_stop_cap_is_15_pips(self) -> None:
        self.assertEqual(RISK_RELATIONSHIP, "structural_10_buffer_5_total_15")
        self.assertEqual(STRUCTURAL_STOP_MAX_PIPS, 10)
        self.assertEqual(BUFFER_MAX_PIPS, 5)
        self.assertEqual(TOTAL_SL_MAX_PIPS, 15)
        self.assertEqual(STRUCTURAL_STOP_MAX_PIPS + BUFFER_MAX_PIPS, TOTAL_SL_MAX_PIPS)
        self.assertNotEqual(TOTAL_SL_MAX_PIPS, 25)
        package = __import__("kaito_execution")
        self.assertNotIn("STOP_RELATIONSHIP_UNRESOLVED", dir(package))
        self.assertNotIn("PROTECTIVE_DISTANCE_CEILING_PIPS", dir(package))
        self.assertIsNone(validate_stop_distances(10, 5, 15))
        self.assertIsNone(validate_stop_distances(9.5, 4.5, 14))
        self.assertEqual(validate_stop_distances(0, 0, 0), STOP_DISTANCE_INVALID)
        self.assertEqual(validate_stop_distances(10, 0, 10), STOP_DISTANCE_INVALID)
        for rejected in (
            (11, 4, 15),
            (10, 6, 16),
            (10, 15, 25),
            (10, 5, 25),
        ):
            self.assertEqual(validate_stop_distances(*rejected), STOP_DISTANCE_EXCEEDS_CAP)
        for not_positive in ((0, 15, 15), (25, 0, 25), (10, -1, 9)):
            self.assertEqual(validate_stop_distances(*not_positive), STOP_DISTANCE_INVALID)
        self.assertEqual(validate_stop_distances(8, 5, 15), STOP_DISTANCE_INCONSISTENT)
        self.assertEqual(validate_stop_distances(10, 5, 14), STOP_DISTANCE_INCONSISTENT)
        for invalid in (
            (-1, 5, 4),
            (10, -1, 9),
            (True, 5, 6),
            (10, 5, float("nan")),
            (10, 5, "15"),
            (None, 5, 5),
        ):
            self.assertEqual(validate_stop_distances(*invalid), STOP_DISTANCE_INVALID)

    def test_valid_pip_counts_do_not_authorize_an_order_or_a_size(self) -> None:
        gateway, transport = _gateway()
        result = validate_stop_distances(10, 5, 15)
        self.assertIsNone(result)
        order = gateway.submit("order", scope=DEMO_EXECUTION_SCOPE, execution_requested=True)
        self.assertEqual(order.reason, STOP_ANCHOR_UNRESOLVED)
        self.assertEqual(transport.operations, [])
        self.assertNotIn("size", order.audit_dict())
        self.assertNotIn("price", order.audit_dict())
        self.assertNotIn(25, order.audit_dict().values())

    def test_submit_rejects_anchor_direction_and_size(self) -> None:
        gateway, transport = _gateway()
        with self.assertRaises(TypeError):
            gateway.submit(
                "order",
                scope=DEMO_EXECUTION_SCOPE,
                stop_anchor=1.1,  # type: ignore[call-arg]
                size=0.01,  # type: ignore[call-arg]
            )
        with self.assertRaises(TypeError):
            gateway.submit(
                "modify",
                scope=DEMO_EXECUTION_SCOPE,
                direction="long",  # type: ignore[call-arg]
                entry=1.1,  # type: ignore[call-arg]
                buffer_pips=BUFFER_MAX_PIPS,  # type: ignore[call-arg]
            )
        self.assertEqual(transport.operations, [])
        self.assertEqual(gateway.records, ())

    def test_gateway_source_does_not_calculate_size_or_stop(self) -> None:
        tree = ast.parse((_PACKAGE / "gateway.py").read_text(encoding="utf-8"))
        function_names = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        for banned in (
            "position_size",
            "calculate_position_size",
            "order_size",
            "stop_price",
            "protective_stop",
            "risk_distance",
            "reward_price",
            "target_price",
            "build_trade_plan",
            "compute_structural_sl",
        ):
            self.assertNotIn(banned, function_names)
        submit = next(node for node in function_names if node == "submit")
        self.assertEqual(submit, "submit")
        submit_def = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "submit"
        )
        accepted = [arg.arg for arg in submit_def.args.args]
        accepted.extend(arg.arg for arg in submit_def.args.kwonlyargs)
        self.assertEqual(accepted, ["self", "operation", "scope", "execution_requested"])
        self.assertIsNone(submit_def.args.vararg)
        self.assertIsNone(submit_def.args.kwarg)
        risk_names = {
            "STRUCTURAL_STOP_MAX_PIPS",
            "BUFFER_MAX_PIPS",
            "TOTAL_SL_MAX_PIPS",
        }
        functions = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
        }
        self.assertIn("validate_stop_distances", functions)

        def loaded_risk_names(node: ast.AST) -> list[str]:
            return [
                item.id
                for item in ast.walk(node)
                if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Load) and item.id in risk_names
            ]

        self.assertEqual(loaded_risk_names(functions["submit"]), [])
        self.assertEqual(
            sorted(loaded_risk_names(functions["validate_stop_distances"])),
            ["BUFFER_MAX_PIPS", "STRUCTURAL_STOP_MAX_PIPS", "TOTAL_SL_MAX_PIPS"],
        )
        for name, node in functions.items():
            if name != "validate_stop_distances":
                self.assertEqual(loaded_risk_names(node), [])
        constants = [
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
        ]
        self.assertNotIn(25, constants)


if __name__ == "__main__":
    unittest.main()

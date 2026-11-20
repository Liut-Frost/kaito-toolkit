# Stage 1.1D — Gate B Design

**Status:** DESIGN DRAFT — NOT AUTHORIZED
**Date:** 2026-11-20

## 1. Purpose

Gate B is a metadata-only inspection of the designated Exness MetaTrader 5 demo terminal.

It establishes terminal, account and configured-symbol identity before any separately authorized timestamp calibration or historical data retrieval.

Gate B does not retrieve historical rates or ticks.

## 2. Authorization boundary

- Gate A remains FROZEN.
- Gate B remains NOT_AUTHORIZED.
- Gates C and D remain NOT_AUTHORIZED.
- This document does not authorize MT5 initialization or connection.
- A separate, explicit user approval is required before any Gate B execution.
- Approval must bind the exact terminal executable, executable SHA-256, expected demo server and expected portable data path.
- Authorization is single-use and expires after one execution attempt or 30 minutes, whichever comes first.

## 2A. Durable authorization consumption

Before any MT5 API call, the wrapper must:

1. Validate the authorization record, its identity, expiry and all required inputs.
2. Verify the protected evidence directory and its required access controls.
3. Atomically create a persistent, exclusive authorization-consumption marker using the authorization's unique ID.
4. Stop if the marker already exists, cannot be created atomically, or cannot be verified.
5. Treat the authorization as consumed permanently once the marker is created, including after a crash or failed initialization.

The marker must contain only the minimum information needed to identify the consumed authorization. It must not contain credentials or sensitive account information.

A consumed authorization must never be deleted, reset or reused.

## 2B. Terminal process race and identity

The zero-process check before initialization is a required precondition, not a guarantee that another process cannot appear immediately afterward.

The wrapper must therefore:

- Require zero `terminal64.exe` processes immediately before initialization.
- Stop without calling `initialize()` if any such process is present.
- After successful initialization, require exactly one `terminal64.exe` process in total.
- Verify that process against the authorized executable path and SHA-256.
- Capture its PID, process start time and executable identity.
- Stop validation if the process is missing, duplicated, ambiguous, mismatched or its identity cannot be captured.
- Still perform the mandatory single shutdown attempt after successful initialization.
- Never terminate, restart, reconfigure or switch a process.
- After shutdown, verify that the same captured process remains alive with the same identity.
- Treat a missing or invalid process snapshot as inconclusive/failure, never as a pass.

## 3. Terminal launch risk

The Python MT5 initialize operation may launch a terminal when needed. Calling initialize without parameters does not establish attach-only behavior.

The design therefore uses detection and containment, not a claim that launching can be prevented.

Required controls:

1. Use an explicitly designated terminal executable.
2. Require portable mode explicitly: `portable=True`.
3. Require a pre-approved expected portable data path.
4. Verify executable path and executable hash.
5. Require zero `terminal64.exe` processes before initialization. If any are present, stop without calling initialize().
6. Require a dedicated portable terminal configured for demo use only.
7. Require the expected portable data path to be supplied in the authorization before initialization.
8. After successful initialization, require exactly one matching `terminal64.exe` process and capture its process ID, start time and executable identity.
9. Verify the returned terminal path and `data_path` internally against the authorized executable and expected portable data path. Stop on mismatch. Never write raw local paths to evidence.
10. Do not claim initialization cannot launch a terminal; verify and contain the resulting process.

The script must never terminate, restart, reconfigure or switch the terminal process or account.

## 4. Execution sequence

1. Validate the separate authorization record, its identity, expiry and all required inputs.
2. Verify the protected evidence directory access controls. Atomically consume the authorization's unique ID using an exclusive-create persistent marker before any MT5 API call. Stop if marker creation or verification fails, or if the ID was already consumed. A consumed authorization remains consumed after every failure or crash.
3. Validate the designated executable path and SHA-256. Confirm the expected demo server and portable data path are bound in the authorization.
4. Require zero `terminal64.exe` processes immediately before initialization. If any are present, stop without calling `initialize()`.
5. Call `initialize()` exactly once, explicitly passing `portable=True` and the designated executable path.
6. If initialization fails, capture permitted failure information and stop. Do not retry and do not call `shutdown()`.
7. Immediately after successful initialization, activate the mandatory protected lifecycle and cleanup scope. Every subsequent validation operation must be covered by this lifecycle.
8. Within the protected validation scope, require exactly one `terminal64.exe` process in total. Verify its executable path and SHA-256 against the authorized identity. Capture its PID, process start time and executable identity. If the process is missing, duplicated, ambiguous, mismatched or cannot be captured, fail validation and proceed to the one mandatory shutdown attempt.
9. Call `version()` once.
10. Call `terminal_info()` once. Compare the terminal path against the authorized executable's installation directory and `data_path` against the expected portable data path. Do not persist raw paths.
11. Call `account_info()` once.
12. Confirm DEMO environment and expected server before inspecting any symbol.
13. Inspect exact configured symbols in order: `EURUSDm`, `GBPUSDm`, `DXYm`. Require `visible=true` and `select=true` for each returned symbol. Stop immediately on the first missing, ambiguous, failed or unselected symbol. Never change Market Watch.
14. In the mandatory `finally` cleanup, attempt `shutdown()` exactly once after successful initialization, regardless of validation outcome. Record a false return or exception as a cleanup failure. Never retry shutdown. Preserve the original validation failure if cleanup also fails.
15. After the shutdown attempt, verify that exactly one matching terminal process remains alive and that its PID, start time and executable identity match the captured post-initialization snapshot. If no valid snapshot exists, record the result as inconclusive/failure, never pass.
16. Finalize allowlisted, redacted evidence and calculate its SHA-256. Record validation, cleanup, post-shutdown verification and evidence-finalization failures separately. No failure may trigger another shutdown attempt.

## 5. API call budget

| API | Maximum | Conditions |
|---|---:|---|
| `initialize()` | 1 | Explicit `portable=True` and designated executable path |
| `version()` | 1 | After successful initialization |
| `terminal_info()` | 1 | After successful initialization |
| `account_info()` | 1 | Before symbol inspection |
| `symbol_info()` | 3 | Exact symbols only; stop on first failure |
| `last_error()` | At most once per execution attempt | Shared limit across validation and cleanup failures; never call a second time |
| `shutdown()` | 1 | Exactly once after successful initialization, on every exit path |

No other MT5 API calls are permitted.

## 6. Account and symbol requirements

The account must be confirmed as DEMO and match the expected server before any `symbol_info()` call.

Only these exact symbols may be inspected:

- `EURUSDm`
- `GBPUSDm`
- `DXYm`

No aliasing, `symbols_get()` or `symbol_select()` is permitted.

All three symbols must already be available in Market Watch. Each returned symbol record must report `visible=true` and `select=true`; otherwise stop immediately without attempting to change Market Watch.

DXYm remains blocked from later rate validation until its product identity and trading schedule are supported by an official Exness specification.

## 7. Evidence

Evidence must follow the frozen Gate A policy:

- JSON format.
- `validation/evidence` directory.
- SHA-256 integrity sidecars.
- 90-day retention from validation completion.
- `PROJECT_OWNER_SYSTEM_AND_LOCAL_ADMINISTRATORS` access policy.
- Git exclusion.

Do not record credentials, account financial values, raw account identifiers or raw sensitive local paths.

For local paths, record match outcomes and hashes rather than raw path strings.

## 8. Shutdown semantics

The shutdown API closes the Python API connection to the terminal. The design must not claim that it guarantees preservation of every terminal session property.

The script must never terminate the terminal process.

Immediately after successful initialization, the wrapper must activate a protected lifecycle that guarantees one cleanup attempt on every subsequent exit path.

The cleanup mechanism must:

1. Attempt `shutdown()` exactly once.
2. Record a false return or exception as a shutdown failure.
3. Never retry shutdown, even if the first attempt fails.
4. Never call shutdown if initialization failed.
5. Preserve the original validation exception if shutdown also fails.
6. Record cleanup failure separately without masking the original validation result.

Post-shutdown process verification and evidence finalization occur after the shutdown attempt. Their failures must be recorded and must never trigger a second shutdown attempt.

The post-shutdown process check must confirm that exactly one matching terminal process remains alive and that its PID, start time and executable identity match the valid post-initialization snapshot.

If the snapshot was not successfully captured, post-shutdown identity verification is inconclusive and Gate B cannot pass.

The wrapper must not terminate, restart, reconfigure or switch the terminal process or account.

## 9. Enumeration verification

Enumeration values must be verified against both:

1. Official MQL5 documentation.
2. The installed MetaTrader5 Python package source or stubs, read as text without importing the package.

Record the raw integer and resolved identifier. Unknown values, disagreement or unsupported mappings must stop or flag the relevant check.

No guessed or hardcoded enum value may be used for the DEMO decision.

## 10. Stop conditions

- Wrong terminal, executable or process identity.
- Wrong account environment or server.
- Missing, ambiguous or unselected configured symbol.
- Unresolved DXYm product identity.
- Unexpected terminal launch or process change.
- Portable data-path mismatch.
- Initialization failure.
- Enum mapping unresolved or inconsistent.
- Credential or sensitive data exposure.
- Evidence ACL or integrity failure.
- Any prohibited API call or trading activity.
- Any need to modify frozen Stage 1.1C rules.

## 11. Explicitly out of scope

- Historical rates or ticks.
- Timestamp calibration.
- Broad data collection.
- Symbol selection or configuration changes.
- Trading, orders, positions or market book.
- Terminal termination or restart.
- Changes to Gate A or Stage 1.1C.
# Gate B Synthetic Regression Test Specification

Status: DESIGN ONLY — NOT AUTHORIZED

All tests must use synthetic fixtures or mocks. Tests must not initialize MT5 or connect to a terminal.

## Authorization tests

- Reject status other than NOT_AUTHORIZED unless a valid separate approval is supplied.
- Reject missing executable path, executable hash, expected server or expected data path.
- Reject expired authorization.
- Reject an authorization already consumed by an execution attempt.
- Reject authorization older than 30 minutes.
- Confirm no API call occurs during authorization validation failure.

## Terminal containment tests

- Require zero terminal64.exe processes before initialization.
- Reject any existing terminal64.exe process without calling initialize().
- Confirm no pre-existing process can be accepted based only on executable path or hash.
- After successful initialization, require exactly one matching terminal64.exe process.
- Reject executable path mismatch.
- Reject executable hash mismatch.
- Confirm the expected portable data path is supplied in the authorization before initialization.
- Reject portable data-path mismatch after terminal_info().
- Confirm terminal path and data_path are compared internally against authorization expectations.
- Confirm raw terminal path and data_path strings never appear in serialized evidence.
- Confirm initialize receives portable=True.
- Confirm initialize is called no more than once.
- Confirm initialization failure causes immediate stop, no retry and no shutdown call.
- Inject failures after successful initialization at process validation, version, terminal_info, path validation, account_info and symbol_info.
- Confirm every post-initialization failure triggers exactly one shutdown attempt.
- Confirm successful validation also triggers exactly one shutdown attempt.
- Confirm a failed shutdown is recorded and is never retried.
- Confirm no process termination, restart or configuration change is attempted.
- Capture process ID, start time and executable identity after successful initialization.
- Confirm the post-shutdown process ID, start time and executable identity match the post-initialization snapshot.
- Confirm the terminal process remains alive after shutdown.

## Authorization consumption marker tests

- Validate authorization identity, expiry and required inputs before attempting marker creation.
- Invalid authorization causes no marker creation and no MT5 API call.
- Verify the protected evidence-directory access controls before marker creation.
- Marker creation uses atomic exclusive-create semantics and never overwrites an existing marker.
- Simultaneous attempts using the same authorization ID result in at most one successful marker creation.
- An existing marker rejects the authorization without any MT5 API call.
- Marker creation failure, ambiguous creation result or failed verification rejects the attempt without any MT5 API call.
- Confirm the marker contains only authorization ID, UTC consumption timestamp and authorization-record digest.
- Confirm credentials and sensitive account data are absent from the marker.
- Simulate a crash after marker creation but before initialization; confirm the authorization remains consumed.
- Confirm an initialization failure does not restore or release the consumed authorization.
- Confirm a subsequent attempt using the same authorization ID is rejected.
- Confirm execution never deletes, resets, overwrites or reuses a consumption marker.
## Terminal process race and identity tests

- Confirm the pre-initialization process check requires zero terminal64.exe processes.
- Simulate a terminal process appearing after the zero-process check but before initialization; do not claim the pre-check prevented the race.
- If the post-initialization process count is greater than one, fail validation and attempt shutdown exactly once.
- A post-initialization process count of zero fails validation and still triggers exactly one shutdown attempt.
- An ambiguous process enumeration result fails validation and still triggers exactly one shutdown attempt.
- Executable path mismatch or executable hash mismatch fails validation and still triggers exactly one shutdown attempt.
- Process identity capture failure fails validation and still triggers exactly one shutdown attempt.
- Confirm no unexpected process is terminated, restarted, reconfigured or closed.
- Confirm post-shutdown verification uses the exact captured post-initialization process ID, start time and executable identity.
- If no valid post-initialization snapshot exists, post-shutdown verification is inconclusive/fail and never pass.
- A process that exits or changes identity before post-shutdown verification fails the verification.
- Confirm shutdown does not itself imply or prove terminal process termination.
## Account tests

- DEMO account with expected server proceeds to symbol inspection.
- REAL account stops before symbol_info.
- CONTEST account stops before symbol_info.
- Wrong server stops before symbol_info.
- Missing account metadata stops before symbol_info.
- Unknown or inconsistent DEMO enum mapping stops before symbol_info.
- Sensitive account values never appear in serialized evidence.

## Symbol tests

- Only EURUSDm, GBPUSDm and DXYm can be queried.
- No aliasing or automatic symbol selection occurs.
- Missing EURUSDm stops before GBPUSDm and DXYm.
- Missing GBPUSDm stops before DXYm.
- Missing DXYm stops immediately.
- A symbol with visible=false stops immediately.
- A symbol with select=false stops immediately.
- No automatic symbol selection or Market Watch correction is attempted.
- Symbol inspection is never attempted before DEMO/server validation.
- Unresolved DXY identity is recorded as unverified and blocks later DXY validation.
- Point/digits consistency is checked.
- Non-positive tick size is flagged.

## API allowlist tests

- Every permitted call is counted.
- Any unlisted API call fails the test.
- copy_rates*, copy_ticks*, symbols_get, symbol_select, orders_get, positions_get and order_send are never called.
- last_error is called only on a permitted failure path and at most once per execution attempt.
- shutdown is called exactly once after successful initialization on every exit path.
- shutdown is not called after failed initialization.
- shutdown is never retried if its call fails.

## Mandatory cleanup and exception tests

- Confirm initialization-success state is set immediately after initialize() succeeds.
- Confirm every subsequent operation is covered by the mandatory try/finally cleanup scope.
- Inject an exception at every post-initialization operation, including process validation, identity capture, version, terminal_info, path validation, account_info, symbol_info and evidence preparation.
- Confirm every injected post-initialization failure triggers exactly one shutdown attempt.
- Confirm successful validation also triggers exactly one shutdown attempt.
- Simulate shutdown returning false; record cleanup failure and do not retry.
- Simulate shutdown raising an exception; record cleanup failure and do not retry.
- When validation and shutdown both fail, preserve the original validation failure and record the cleanup failure separately.
- Confirm no shutdown call occurs after failed initialization.
- Confirm last_error is called at most once per execution attempt, including when shutdown also fails; do not make a second call if it was already used.
## Evidence tests

- Credentials and financial fields are excluded.
- Raw sensitive local paths are excluded.
- Path match results and hashes may be recorded.
- JSON output is valid.
- SHA-256 sidecar matches evidence content.
- Git exclusion is preserved.
- Evidence is written only after the synthetic run completes.
- Evidence ACL failure prevents successful completion.

## Acceptance criteria

All synthetic tests pass, no prohibited API calls occur, no MT5 connection is made, and no Stage 1.1C or frozen Gate A artifact is modified.

# Gate B API Allowlist and Wrapper Design

Status: DESIGN ONLY — NOT AUTHORIZED

## Permitted API calls

| API | Purpose | Restriction |
|---|---|---|
| initialize | Establish Python API connection | Exactly once; explicit terminal path and portable=True |
| version | Read API/terminal version tuple | Once |
| terminal_info | Read allowlisted terminal metadata | Once |
| account_info | Confirm demo account and expected server | Once; redact sensitive values |
| symbol_info(name) | Inspect exact configured symbol | At most once per exact symbol; stop on first failure |
| last_error | Capture initialization or API failure details | Failure path only; at most once per execution attempt |
| shutdown | Close Python API connection | Exactly once after successful initialization, including every subsequent exit path |

## Prohibited API calls and operations

- copy_rates_from_pos
- copy_rates_range
- copy_ticks_from
- copy_ticks_range
- symbols_get
- symbol_select
- orders_get
- positions_get
- order_send
- order_check
- market_book_add
- market_book_get
- chart interaction
- terminal process termination or restart
- terminal configuration changes
- account switching or login automation

No API call outside the allowlist is permitted.

## Terminal metadata allowlist

Only the fields required to establish terminal identity and connection state may be extracted, such as:

- name
- company
- build
- connected
- trade_allowed
- tradeapi_disabled
- ping_last
- maxbars
- path (internal comparison only; never persist raw)
- data_path (internal comparison only; never persist raw)

Sensitive paths must not be written raw to evidence.

## Account metadata allowlist

Required:

- server
- company
- trade_mode
- currency
- leverage
- margin_mode
- login-present boolean

Do not persist login/account number, account name, balance, equity, margin, free margin, profit or credit.

The DEMO check must use enum values verified against official documentation and installed package source/stubs. No guessed numeric constant.

## Symbol metadata allowlist

For each exact symbol:

- name
- path (redacted or reduced to an approved identity result)
- description
- currency_base
- currency_profit
- currency_margin
- digits
- point
- trade_tick_size
- trade_tick_value
- trade_tick_value_profit
- trade_tick_value_loss
- trade_contract_size
- trade_calc_mode
- trade_mode
- trade_exemode
- volume_min
- volume_max
- volume_step
- spread_float
- visible
- select

Do not persist bid, ask, last, current tick time, volume, session high/low or other live quote fields.

## Wrapper behavior

The future wrapper must:

1. Validate the separate authorization record, its identity, expiry and required inputs before any MT5 API call. Atomically consume its unique authorization ID using an exclusive-create persistent marker under the protected, Git-excluded evidence directory. Verify the evidence directory access controls before consumption. If the marker already exists, cannot be created, or cannot be verified, stop without making any MT5 API call. A consumed authorization remains consumed after a crash or failed attempt.
2. Require zero terminal64.exe processes before initialization. If any are present, stop without calling initialize().
3. Pass portable=True explicitly.
4. Confirm the expected portable data path is present in the authorization. After initialization and terminal_info(), compare terminal path and data_path internally against the authorized expectations. Never persist raw paths.
5. Initialize once; never retry.
6. After initialization, require exactly one terminal64.exe process in total. Verify its executable path and hash internally against the authorized executable identity, then capture its process ID, start time and executable identity. If the process count is zero, greater than one, ambiguous, mismatched, or identity capture fails, stop validation; mandatory cleanup still applies.
7. Check DEMO and expected server before symbol inspection.
8. Inspect exact symbols in order. Require visible=true and select=true; stop on the first failure and never change Market Watch.
9. Extract only allowlisted fields; never serialize raw MT5 objects.
10. Redact sensitive values before evidence serialization.
11. Immediately after successful initialization, activate a mandatory try/finally cleanup scope covering every subsequent operation. In finally, attempt shutdown exactly once on every exit path. Record a false return or exception as shutdown failure; never retry. Preserve any original validation exception and record cleanup failure separately. Never call shutdown after failed initialization.
12. After the shutdown attempt, verify that the same captured post-initialization process remains alive with the same process ID, start time and executable identity. If no valid post-initialization identity was captured, record post-shutdown verification as inconclusive/fail; never report it as passed.
13. Emit evidence and SHA-256 sidecars under the frozen Gate A controls.



## Terminal process race and identity requirements

The zero-process pre-initialization check is a stop condition, not a guarantee that another process cannot appear before or during initialization.

- Do not claim that the pre-check prevents process creation or guarantees attach-only behavior.
- After initialization, require exactly one terminal64.exe process in total and verify its executable identity against the authorization.
- A zero count, multiple processes, ambiguous result, executable mismatch, or identity-capture failure is a validation failure.
- Any such post-initialization failure must still pass through the mandatory cleanup scope and trigger exactly one shutdown attempt.
- Do not terminate, restart, reconfigure, or attempt to close any terminal process.
- After the shutdown attempt, compare the same captured process ID, start time and executable identity and confirm that process remains alive.
- If a valid post-initialization process snapshot was not captured, post-shutdown identity verification is inconclusive/fail, never pass.
- Compare executable paths and hashes internally. Do not persist raw Windows paths in evidence.
## Authorization consumption requirements

The future wrapper must enforce single-use authorization through a durable consumption marker.

- Each separately approved authorization must contain a unique, validated authorization ID.
- The marker must be stored under the protected, Git-excluded validation/evidence directory.
- Verify the directory's required access controls before attempting marker creation.
- Create the marker using an exclusive-create operation that fails if the marker already exists. Do not overwrite an existing marker.
- Record only the authorization ID, consumption timestamp in UTC and an authorization-record digest. Do not store credentials or sensitive account data.
- Complete and verify marker creation before the first MT5 API call.
- An existing marker, failed creation, ambiguous result or failed verification is a hard stop.
- Once consumed, the authorization remains consumed even if initialization is never attempted, initialization fails, or the process crashes.
- Never delete, reset or reuse a consumption marker as part of an execution attempt.

## Mandatory cleanup structure

The future wrapper must implement the post-initialization lifecycle using a protected try/finally structure.

- Set the initialization-success state immediately after initialize() returns success.
- Place every subsequent operation inside the protected scope.
- The finally block must attempt shutdown exactly once whenever initialization succeeded.
- Do not place validation branches or early returns outside the cleanup scope after successful initialization.
- A shutdown false return or exception must be recorded as a cleanup failure.
- Do not retry shutdown, even if the first attempt fails.
- Preserve the original validation or execution failure if cleanup also fails. Record both failures independently.
- Do not call shutdown if initialization failed.
No implementation is authorized by this design document.

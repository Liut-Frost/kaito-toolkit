# Kaito Baseline Traceability

| Field | Value |
|---|---|
| Companion to | `strategy/KAITO_BASELINE_SPEC.md` version `1.1.7` |
| Role | Maps each specification ID to inspected source. Version `1.0.0-m1` rows stay in this file. Section 7 is the `1.1.0` reconciliation. Section 8 is the `1.1.1` data-source correction. Section 9 is the `1.1.2` local demo-execution record. Section 10 is the `1.1.3` demo-identity record. Section 11 is the withdrawn `1.1.4` 25-pip reading. Section 12 is the `1.1.5` risk correction. Section 13 is the `1.1.6` sweep-anchor record. Section 14 is the `1.1.7` restoration of the 2026-11-28/29 owner log. |
| Source pin | `kaito-toolkit` `89681fb34e90cd10c31dd8e435066e1c137395c1` |
| Journal pin | `mt5-notion-journal` `053c414c2da657bfe6c64dd617f2c2bba4483884` |
| Tests | `tests/baseline` exists for the Stage 2A candle contract. No test enforces a strategy ID in this table. |

Match means the current production path behaves as the approved rule. A comment, a README line, or an unused helper is not a match.

Line numbers were checked against the source pin above. They describe that commit. They are not a promise about later edits.

There is no function named `scan_fractal_descend`. The scanner entry point is `fractal_descend()`.

## 1. Baseline rules

| ID | Approved meaning | File and function | Actual behavior | Match | Causal / repaint note | Correction later, not in this milestone | Depends on |
|---|---|---|---|---|---|---|---|
| K-INST-01 | Trade EURUSD and GBPUSD only. | `config.example.json` symbols. `main.py` `run_once`, pair loop. | The runner names those two pairs. Engine functions accept any OHLC frame. | Partial | None in the signature. | A future engine rejects other symbols. | Symbol map |
| K-INST-02 | DXY is context, not an entry. Source is U-DXY. | Legacy source-code observation: `data_fetch.py` `compute_synthetic_dxy` line 81 and `fetch_full_dataset` line 119, on the TwelveData path. `fractal_engine.py` `fractal_descend` SMT versus DXY, lines 174–183. | A synthetic series can be built by that legacy path. SMT against it can block a setup. The TwelveData path is non-baseline and not approved for use. | No | The synthetic high and low are formula outputs, not traded highs and lows. | No baseline calculation reads DXY until U-DXY is approved. Do not use the TwelveData fetch as Kaito's market-data source. | U-DXY, K-FAIL-04, K-DATA-01 |
| K-INST-03 | JPY basket, gold, and NAS100 are out of scope. | `config.example.json` `synthetic_dxy_components`. | USDJPY, USDCAD, USDSEK, and USDCHF appear as formula inputs. They are not configured trade symbols. Gold and NAS100 are absent from the runner symbols. | Partial | None for entries. | Do not treat formula weights as trade approval. | K-INST-02 |
| K-DATA-01 | MT5 MCP is the sole approved market-data source and direction for Kaito Toolkit. | No MCP client in `kaito-toolkit` Python. No MCP client in `mt5-notion-journal` `src`. `kaito_baseline/coverage.py` `inspect_repository` sets `live_history` to `not_measured`. | The approved direction is recorded. Completeness of the MCP integration is not verified. Legacy source-code observation: `main.py` lines 19 and 38 call `fetch_full_dataset`. `data_fetch.py` `TwelveDataClient` begins at line 25. `forex-ict/scripts/mt5_smt_fvg_ob.py` imports `MetaTrader5`. Those calls are non-baseline and not approved for use. | No | Those legacy paths are not K-DATA-01. A script location outside the two repositories was previously recorded and was not contacted for this correction. | Do not use TwelveData or the direct `MetaTrader5` scripts as Kaito's market-data source. Do not claim the MT5 MCP integration or its availability is complete. | None |
| K-ENTRY-01 | A liquidity sweep of an eligible `U-TF-SEQ` pool establishes the setup. | `ict_engine.py` `detect_liquidity_sweep` line 667. Called from `fractal_descend` line 159 with `start_index=0`. | Wick through a level, minimum 0.1 ATR, and a body back inside within two bars. Returns the first match from the start of the frame. | Partial | The wick bar is stored. The confirming bar is not stored as a separate availability time. The first historical hit can be stale relative to the latest bar. | The approved pools are `U-TF-SEQ`. The scanner's nearest-level scan is not that hierarchy. The 0.1 ATR extra filter is not an approved rule. | K-CAUSAL-01, U-TF-SEQ, K-POOL-01 |
| K-ENTRY-02 | Displacement confirms the move after the sweep. The 70% body and 1.5× prior Wilder ATR(14) figures are provisional calibration baselines, not production thresholds. | `ict_engine.py` `detect_displacement_legs` line 435. `check_run_displacement_quality` line 388. | Close beyond a swing plus a fair value gap inside the leg. The scanner uses legs to build a 4-hour dealing range. `check_run_displacement_quality` has no production caller. Its 70% body and 1.5 ATR checks are in that unused function. | No | Legs consume swings that were precomputed on the full sample. | Owner record R-02, 2026-11-29, names those two figures as evaluation baselines for H4, M15, M5, and M3. Daily cannot borrow them. Production qualification is a calibration dependency, not an owner question. Do not treat the unused function as the production test. | K-ENTRY-01, K-STRUCT-02 |
| K-ENTRY-03 | The displacement fair value gap is the entry mechanism. A structurally valid three-candle gap with strictly positive width is discoverable. No fixed pip floor. Normalized size is width divided by the prior Wilder ATR(14), and that ATR must exist before C3 opens. The minimum floor stays zero. Maximum age is unresolved. | `ict_engine.py` `detect_fvgs` line 325. `FVG` lines 37–43. | A three-candle gap is detected. The scanner then requires an order block. | No | The gap is knowable when the third candle has closed. `mark_filled_fvgs` can look forward through the rest of the frame. | The approved discovery rule is the 2026-11-28 owner wording. The scanner inequality is not that wording. `U-M1-TRANSITION` stays open. | K-ENTRY-02 |
| K-ENTRY-04 | Entry is the exact 50% midpoint of the displacement gap's full wick-to-wick bounds after the completing bar has closed. A buy-limit fill needs Ask at or below the limit. A sell-limit fill needs Bid at or above the limit. A wick is not a fill. | `ict_engine.py` `HTFPDArray.from_fvg` line 181 sets `ce_50` for tap quality. `OrderBlock.mean_threshold` lines 88–90. `fractal_descend` lines 231–241. | The scanner still records an order-block midpoint or `alt_entry_price` (CISD candle open) as an observation. After that stage `fractal_descend` returns `valid=False` and `trade_plan=None`. `ce_50` is not the entry path. The `FVG` type has no entry-price field. The scanner does not implement FVG 50% entry and does not confirm displacement or FVG entry. | No | Inherits the gap's confirmation time when used. It is not used as entry today. | The approved price is the wick-to-wick midpoint. Ask and Bid fill eligibility is not an OHLC wick test and is not an order. The M5-versus-M3 gap choice stays in section 3.8. | K-ENTRY-03 |
| K-STRUCT-01 | Break of structure is a candle-body close. | `ict_engine.py` `analyze_market_structure` line 762, body-close comparisons from about line 812. | Close is compared with the swing price. | Yes for the comparison | The swing may not yet have been knowable. See K-STRUCT-02. A failed MSS path can also be stored as a BOS. | Keep the body-close test. Apply it only after the swing's confirmation bar. | K-STRUCT-02 |
| K-STRUCT-02 | Swing unavailable until the confirmation bar has closed. Pivot time and confirmation time are distinct. Confirmation index is write-once (H2). | `ict_engine.py` `detect_swings` lines 274–318. `Swing` lines 29–33. | A later index `j` confirms the extreme at `i`. `Swing` stores `i` and does not store `j`. | No | Callers that scan the full frame can treat the swing as known at `i`. No stored confirmation index means write-once cannot be observed. | Store the confirmation index once, when bar `j` has closed, and hide the swing before that close. The code comment is not the authority for this rule. | K-CAUSAL-01, K-STRUCT-03 |
| K-STRUCT-03 | KT-010. One contiguous equal-price plateau is one swing. Anchor is the first candle with `high[i] > high[i-1]` or `low[i] < low[i-1]`. | `detect_swings` lines 301–316. | Observed in current source: the stored index is the first candle of the equal run, after a strict step from the previous candle. The docstring calls this a confirmed Domain 1 spec. | No | Confirmation is still omitted, so the anchor can be read before it is knowable. | The decision matrix is the authority. Do not promote the docstring. Keep the first-candle anchor and store `j` separately. | K-STRUCT-02 |
| K-STRUCT-04 | Swing-tier hierarchy remains in force. External boundaries are strict LTH/LTL only. | `analyze_market_structure` lines 221–231 and 807–880. `StructureState.external_high` and `external_low`. | The code classifies BOS, CHOCH, and MSS and can promote an internal swing into the external slot. It does not name LTH or LTL. | No | External slots can be filled from internal swings at cold start, lines 807–810. That procedure is not the recovered hierarchy. | Record LTH/LTL as the only external boundaries. Do not invent the missing tier names. See U-TIER-ENUM. | K-STRUCT-02 |
| K-STRUCT-05 | C2. Equal-price tie between pivots uses the latest pivot. The plateau anchor stays the first candle. | No latest-pivot tie-break in `detect_swings`. | The plateau keeps index `i`, the first candle. Separate pivots at the same price are both stored. | No | Both pivots are visible once each is confirmed, with no tie-break. | Apply the latest pivot only when the decision is a tie between pivots. Do not move the plateau anchor. | K-STRUCT-03 |
| K-SWEEP-01 | Sweep is wick-based. A buy-side raid-through is high strictly above the pool. A sell-side raid-through is low strictly below the pool. | `detect_liquidity_sweep` line 667. | Penetration uses high or low, with a 0.1 ATR minimum. The stored field is `level_swept`, not the wick extreme. | Yes for the wick test | Availability can be up to two bars later. That time is not a separate field. | Keep the wick test and the strict raid-through inequality. The 0.1 ATR minimum is not the approved raid test. The offset is K-SWEEP-02. | K-STRUCT-02, K-SWEEP-02 |
| K-SWEEP-02 | A2. Two-candle pool rejection. Confirmation index is `sweep_index + 2`. | `detect_liquidity_sweep` lines 667–705. | Wick penetration must be at least 0.1 ATR, then a body must close back inside within two bars. The function returns the wick index only. | No | The 0.1 ATR filter and the body test are not the approved confirmation statement. The return value has no confirmation index. | Confirmation index is `sweep_index + 2`. Availability is the close of that bar. Do not adopt 0.1 ATR. | K-SWEEP-01, K-CAUSAL-01 |
| K-POOL-01 | Decision 2, plus the 2026-11-28 age, equality, and raid-through rules. The consumption window stays a wick touch strictly after `pool.confirmed_index` and strictly before `sweep_index`. M3 monitoring also consumes on exact equality. Ages of 20 completed native candles are calibration baselines. Identity, timeframe, and source category are kept. | No `confirmed_index` symbol in the toolkit Python. | Not implemented. | No | Not measured. | The eligible pools are named by `U-TF-SEQ`. The `1.1.0` sentence that said not to name them is historical. | K-SWEEP-02, U-TF-SEQ |
| U-TF-SEQ | Resolved 2026-11-28 Option C. M15 external confirmed liquidity first. M5 internal confirmed swings and equal highs and lows only inside an active M15 point-of-interest interaction. Demand expects sell-side. Supply expects buy-side. Nearest in the winning tier. Equal-nearest ties fail closed. Candidates are preserved. | `fractal_descend` uses a 4H dealing range and `find_nearest_liquidity_level`. | The legacy scan is not Option C. It does not preserve the losing tier or fail closed on an equal-nearest tie. | No | The 4H filter is `X-H4`. | This liquidity hierarchy is not `U-TIER-ENUM`. The `1.1.6` "not recovered" sentence is historical. | K-POOL-01, K-RAID-01 |
| K-RAID-01 | Pre-raid reference is the Bid immediately before a sell-side raid and the Ask immediately before a buy-side raid. The timestamp is strictly before the raid. Midpoint and close are not proxies. This is not the stop anchor. | No Bid/Ask raid reference in the toolkit Python. | Not implemented. | No | Not measured. | Keep this reference off `K-ANCHOR-01`. | U-TF-SEQ, K-ANCHOR-01 |
| K-FVG-01 | M1. `FVG_REBALANCE` promotion is approved. The transition text was not recovered. | No `FVG_REBALANCE` symbol in the toolkit Python. `detect_fvgs` line 325. `mark_filled_fvgs` line 355. | Three-candle gaps can be marked filled by a later close through the gap. | No | `mark_filled_fvgs` walks forward from the gap. That walk is not the missing promotion text. | Do not invent the before and after states. See U-M1-TRANSITION. Entry stays K-ENTRY-04. | K-ENTRY-03 |
| K-STATE-01 | L2. Pending transitions have no timeout. | No pending-transition timeout in the toolkit Python. | Not implemented. | No | Not measured. | Do not add a timeout. | K-CAUSAL-01 |
| K-STATE-02 | A3 / N2. Cold start is bottom-up. The steps were not recovered. | `analyze_market_structure` lines 807–810 copy internal swings into empty external slots. | A bottom-up assignment exists in code. It is not documented as the approved step list. | No | The copy happens inside a full-sample scan. | Do not treat lines 807–810 as the recovered procedure. See U-COLDSTART. | K-STRUCT-04 |
| K-BOUND-01 | H1. Structural-stop and equal-level trap checks cut off at the closed `ob.cisd_event.index`. | `OrderBlock.cisd_event`. `compute_structural_sl` raises `LegacyStopQuarantined` before a price is returned. | The cutoff remains a causal bound. The helper no longer returns a stop. | No | The old helper could see the whole loaded frame. That body is closed. | The cutoff is not the sweep-extreme anchor and it is not an entry. | K-FAIL-01, K-ANCHOR-01 |
| K-SMT-01 | Decision 3. Two most recent eligible confirmed primary swings of the required kind. Inclusive 300-minute UTC window. S1 older than S2. One-to-one reference pair within 30 UTC minutes, with `S1_ref < S2_ref`. | `smt.py` `check_smt_divergence` line 33. `_recent_extreme` line 25. | The helper keeps up to three earlier swings and picks the price extreme. The other series is scanned from about five bars before the sweep. DXY can be passed in. | No | Swings are not filtered by a stored confirmation time. The window is not 300 UTC minutes and the pair tolerance is not 30 UTC minutes. | Use the UTC windows and the S1/S2 order when a comparison is made. Do not make SMT an entry step. Do not read DXY while U-DXY is unresolved. The divergence price test is U-SMT-TEST. | K-STRUCT-02, K-FAIL-04 |
| K-CAUSAL-01 | Closed bars only. Five exact M1 bars per M5 candle and three per M3 candle. Unique ordered finite OHLC and exact continuity for C1–C2 and C2–C3. Known gaps fail closed. Availability is the canonical UTC close. Same-close events are one atomic batch, validated and deduplicated before evaluation. No invented intra-batch order. Prefix replay is invariant. | No closed-bar filter in `fractal_descend` or `run_model` (`fractal_engine.py` lines 91 and 265). | The fetched frame is passed through, including whatever the fetcher put in the last row. | No | Repeating a call on the same complete frame is deterministic. That does not make each stored timestamp knowable at that timestamp. The function returns one current `SignalResult`, not the historical population. | The replay rule is now specified. It is not implemented. This documentation amendment does not build it. | Data timestamps |
| K-LEVEL-01 | PDH/PDL use New York midnight. | `combinedModule.pine` lines 47–66, `dayofmonth` in `America/New_York`, archive on `isNewDay` at line 225. `find_nearest_liquidity_level` line 590 accepts PDH/PDL arguments. | Pine rolls the calendar day in New York. The Python scanner does not pass PDH/PDL. | No | Sunday prices can enter the Pine daily archive. See K-LEVEL-03. | Future levels roll at New York midnight. Do not adopt a 17:00 day. | Timestamp contract |
| K-LEVEL-02 | Weekly levels are Monday-based. | `combinedModule.pine` lines 52–55, `weekofyear` in `America/New_York`. Weekly block from line 473. | No Monday anchor is set. The weekly block is not valid Pine as written. | No | The week boundary is not established by this code. | Specify Monday 00:00 New York in a future implementation. Do not reuse this Pine as that implementation. | Timestamp contract |
| K-LEVEL-03 | No Sunday daily lines. | `combinedModule.pine` lines 69–72 and 125. | Day separators draw only Monday–Friday. The high/low archive at `isNewDay` is not gated by `isTradingDay`. | Partial | A Sunday range can become the next previous-day high or low. | Archive and drawings both exclude Sunday. | K-LEVEL-01 |
| K-TIME-01 | London Open is the active session. London Close is not. | `session_filter.py` `DEFAULT_KILLZONES` lines 25–61. `config.example.json` killzones. `fractal_descend` lines 107–115. | London Open, New York Open, London Close, and both Silver Bullets are enabled. The check uses the latest M15 timestamp. | No | A sweep outside the session can still sit inside a signal whose latest bar is inside some enabled window. | Baseline enables London Open only, after U-LONDON. Until then K-FAIL-02. | U-LONDON |
| K-TIME-02 | Time qualifies the setup before price entry. | Same killzone check, lines 107–115. | Time is tested once on the newest bar, then the price scan runs. | No | The setup's own decision time is not the timestamp being tested. | Membership is evaluated at the setup decision time. The gate cannot pass while U-LONDON is open. | K-TIME-01 |
| K-TIME-03 | New York rollover is restricted. | No rollover function in the toolkit Python or Pine. | Not implemented. Bounds are not measured. | No | Not measured. | Record only. Fail closed under K-FAIL-03 until U-ROLLOVER is approved. | U-ROLLOVER |
| K-RISK-01 | Structural distance from entry to the sweep extreme is at most 10 pips and must be positive. That distance is not the total stop. | `kaito_execution.gateway` `evaluate_protective_stop` and `STRUCTURAL_STOP_MAX_PIPS`. | The quote checks the cap when a pip size is supplied. The legacy helpers no longer return a stop. | No | A priced quote needs caller-supplied pip metadata. None is stored here. | Fail closed when the sweep or the pip size is missing. | K-ANCHOR-01, K-RISK-REL |
| K-RISK-02 | Buffer beyond the sweep extreme is at most 5 pips and must be positive. | `kaito_execution.gateway` `BUFFER_MAX_PIPS`. `config.example.json` `sl_buffer_pips` is null. `sl_buffer_pips_status` is `legacy_non_authoritative_quarantined`. The former numeric pad `0.0004` is not stored. | The quote checks the cap. `build_trade_plan` no longer applies `0.0004`. The null example value is not a pip count. | No | `0.0004` is not a pip maximum. | Do not adopt `0.0004` and do not convert the quarantined key into a pip count. TwelveData must not be used as Kaito's market-data source. | K-RISK-REL |
| K-RISK-REL | Total entry-to-stop distance is structural distance plus buffer. Structural distance is at most 10 pips, buffer is at most 5 pips, and total is at most 15 pips. A total of 25 pips is not permitted. | `kaito_execution.gateway` `validate_stop_distances` and `evaluate_protective_stop`. | The quote enforces the caps and the sum. It does not return a position size. | No | The caps are counts. Price conversion uses only a supplied pip size. | A passing quote is not an order. | K-ANCHOR-01 |
| K-RISK-03 | Target is a 1:3 multiple of the total entry-to-stop distance. That total includes the buffer and is at most 15 pips. | `kaito_execution.gateway` `evaluate_protective_stop`. `nearest_4h_liquidity_target` remains in `trade_math.py` and is not called by `build_trade_plan`. | A valid quote returns the 1:3 price. The 4H swing target is not authorized. | Partial | The 4H helper can still be called directly. It is not an order path. | The 4H swing target is not the baseline target. | K-RISK-01, K-ANCHOR-01 |

## 2. Non-baseline code

| ID | Status | Where it is required today | Baseline treatment |
|---|---|---|---|
| X-OB | Existing implementation, non-baseline | `identify_order_blocks_from_cisd` line 1042. `fractal_descend` lines 201–241. `mean_threshold` lines 88–90. | Not the entry. K-BOUND-01 names `ob.cisd_event.index` as a cutoff. That cutoff does not make the order block the entry. |
| X-CISD | Existing implementation, non-baseline | `detect_cisd_events` line 936. Required at `fractal_descend` lines 194–199. | Not an entry step. The same cutoff note as X-OB applies. |
| X-SMT | Existing implementation, non-baseline | `smt.py` `check_smt_divergence` line 33. Required at `fractal_descend` lines 166–183. M15 indexes are compared with H4 swings. | Not a mandatory entry gate. When a comparison is made, its causality is K-SMT-01. The legacy mandatory call remains non-baseline. |
| X-SB | Existing implementation, non-baseline | `session_filter.py` lines 44–54. Enabled in `config.example.json`. | Not an active session. |
| X-H4 | Existing implementation, non-baseline | `build_dealing_range` line 506. `relevant_pd_array` line 521. `fractal_descend` lines 117–148 returns no setup without a 4-hour range and an unfilled 4-hour gap. | Not an entry requirement. |
| X-OTE | Not present | No OTE symbol or function in the toolkit Python. | Stays out. |
| X-MSS | Existing structure classification, non-baseline | Inside `analyze_market_structure`. | Not an entry step. |

`m15_post_sweep` is assigned in `fractal_descend` around lines 190–191 and is not used for the CISD call. `build_htf_pd_matrix` at line 1146 has no production caller. Neither fact promotes those paths into the baseline.

`forex-ict/scripts/mt5_smt_fvg_ob.py` prefers the third-party `smartmoneyconcepts` package and can fall back to toolkit primitives. It is a second detector path. It is not Tier 0.

## 3. Execution and product surfaces

| ID | Approved boundary | Source evidence | Meets the boundary today |
|---|---|---|---|
| K-AUTH-01 | Research identity holds no MT5 secret and cannot order, modify, or close. | No research credential type exists in `kaito-toolkit`. | Not implemented. The rule is recorded so later code can be tested against it. |
| K-AUTH-02 | Read-only MT5 credential. The server rejects order, modify, and close for that secret. | `mt5_gateway.py` lines 1–4 and methods at lines 65–70 and 122–136 are a narrow method list on the journal path. They are not this credential. | Not implemented. Method absence is not the server-side reject. |
| K-AUTH-03 | Execution credential is not issued. | The string `EXECUTION_AUTHORIZED` is absent from both repositories. | Not issued. This milestone does not create one. |
| Shared token, non-conformant | A research token must not be a read token and must not be an execution token. | `Nanobot-Workspace\_close_confirmed_positions.py` lines 21, 38, and 54. Outside both git repositories. | Does not conform. This milestone does not edit or run that script. |
| Hermes | Tool-free journal context. No trading secret. | `hermes_sidecar.py` line 83, `toolsets=[]`. `hermes_bridge.py` lines 93–113 hardcode `C:\Users\HP\AppData\Local\hermes`. That directory was absent on the machine at inspection. | The empty toolset matches the "no tools" part. The hardcoded path is not a research credential design. Live Hermes was not connected. |
| Journal page | Future desk surface. Not connected. | `account_dashboard.py` lines 2320 and 2527–2538. Stamp `INTEGRATION RESERVED`. | Unchanged by this milestone. |
| K-FAIL-01 | Missing or substituted sweep provenance fails closed. Caps reject a non-positive distance and any total above 15 pips. No position size. No order from `submit`. | `build_trade_plan` returns `legacy_plan_quarantined`. `compute_structural_sl` raises `LegacyStopQuarantined`. `fractal_descend` does not confirm a plan. `evaluate_protective_stop` returns a quote only. | The legacy executable route is closed. The quote is not an order. |

## 4. Data facts recorded so they are not over-claimed

| Claim | Evidence | Status |
|---|---|---|
| Legacy TwelveData calls in the runner | Legacy source-code observation: `main.py` lines 19 and 38 call `fetch_full_dataset`. `data_fetch.py` `TwelveDataClient` line 25. Historical observation: an earlier `trade_math.py` comment near the plan helper named TwelveData. The current quarantined `build_trade_plan` does not. | Non-baseline. Not approved for use. Must not be used as Kaito's market-data source. |
| MT5 MCP | K-DATA-01. Sole approved market-data source and direction for Kaito Toolkit. | Approved direction. Current implementation and availability are not claimed complete and must be independently verified. |
| MT5 MCP reader inside the two repositories | No MCP client string in `kaito-toolkit` Python. No `MT5_MCP` or `get_chart_history` string in `mt5-notion-journal` `src`. | Repository observation only. This is not evidence that an MCP integration is complete. |
| Direct `MetaTrader5` package scripts | Legacy source-code observation: `forex-ict/scripts/mt5_smt_fvg_ob.py` and `mt5_test.py` import `MetaTrader5`. | Non-baseline. Not MCP. Not approved for use as Kaito's market-data source. |
| MCP scripts outside the two repositories | Earlier inspection recorded clients under `Nanobot-Workspace` aimed at `http://127.0.0.1:22346/mcp`. | Script location only. This correction did not contact the server. Location is not proof of a working history feed. |
| M1, M5, and tick history | Not established by repository code. | Not verified. |
| Spread units and slippage | Journal cost helper states gross-to-net is not a slippage estimate (`performance_metrics.py` `execution_cost_breakdown`). | Spread units not verified. Slippage not stored as its own field. |
| Eligible, skipped, and simulated setups | No writer for that population. | Cannot be recorded today. |
| Stage 2A candle contract | `kaito_baseline` is imported only by `tests/baseline`. `load_bars` keeps bars whose close is at or before `as_of`. | Verified as an unwired data contract. It does not detect a setup and it does not enforce the strategy IDs above. |

## 5. Acceptance checks for version `1.0.0-m1`

These rows are the Milestone 1 record. They are not a claim about the working tree after version `1.1.1`. Section 7 records the `1.1.0` amendment. Section 8 records the data-source correction. The `1.0.0-m1` check "no tests directory" was true on that day. `tests/baseline` was added later by Stage 2A and does not enforce this table. The two rows that call K-RISK-REL unresolved, and the row that says the documents do not join the pip maxima, are that Milestone 1 record. Section 12 is the `1.1.5` cap record. Section 13 is the `1.1.6` anchor record. Section 14 is the `1.1.7` restoration.

| Check | Result |
|---|---|
| Every baseline ID in the specification appears in this table with file, function, match, and causal note. | Pass |
| K-ENTRY-04 names the 50% level of the displacement fair value gap. | Pass |
| X-OB, X-CISD, X-SMT, X-SB, X-H4, X-OTE, and X-MSS are non-baseline or not present. | Pass |
| K-RISK-01 and K-RISK-02 are separate maxima. K-RISK-REL says the relationship is unresolved. | Pass |
| Neither document states a formula that joins the 10-pip maximum and the 15-pip maximum. | Pass |
| `0.0004` is identified as legacy code and is not accepted as either maximum. | Pass |
| K-FAIL-01 forbids stop, risk distance, 1:3 price, size, and orders while the relationship is unresolved. | Pass |
| U-LONDON, U-ROLLOVER, and U-DXY have no invented values. Code clocks are cited as unapproved. | Pass |
| K-AUTH-01, K-AUTH-02, and K-AUTH-03 are separate. The shared `MT5_MCP_TOKEN` close path is recorded as non-conformant. | Pass |
| `kaito-toolkit` Python, Pine, config, journal dashboard, and permissions are unmodified. | Pass. `git diff` is empty. Untracked paths are new `strategy/` and the pre-existing `.venv/`. |

## 6. Remaining blockers

These block later milestones. They do not make this specification incomplete.

| Blocker | Blocks |
|---|---|
| No stored pip size, no position-size rule, and no execution transport | Any broker order, any assumed pip size, and any position size |
| U-LONDON unresolved | Any setup passing the session gate |
| U-ROLLOVER unresolved | Any setup passing rollover handling |
| U-DXY unresolved | Any use of a dollar series |
| Replay rule specified in `K-CAUSAL-01` and not implemented; no strategy tests | Any performance claim |
| No conforming read-only credential | Any live MT5 snapshot |
| No execution credential, by design | Any order path |
| Legacy scanner still implements X-OB, X-CISD, X-SMT, X-SB, and X-H4 | Nothing, as long as it is not treated as Tier 0 |
| U-TIER-ENUM, U-M1-TRANSITION, U-COLDSTART, U-KT014, U-SMT-TEST, KT-009 text, KT-011 text | Any prose or code that would invent those missing sentences. `U-TF-SEQ` is restored in section 14 and is not in this list. Liquidity tiers do not fill `U-TIER-ENUM`. |
| Production displacement qualification | A production displacement pass. The 70% body and 1.5× prior Wilder ATR(14) figures are provisional calibration baselines for H4, M15, M5, and M3. Daily is excluded. This is not an owner question. |
| Fair-value-gap maximum age uncalibrated | Any expiry of a fair value gap |
| No approved buffer default | Choosing a buffer inside the 5-pip maximum |
| K-STRUCT-03 through K-SMT-01 are specified and not implemented | Any Stage 2B module until a separate implementation approval |

## 7. Amendment `1.1.0` (2026-12-26)

Documentation only. No strategy code, test, fixture, config, Pine file, journal file, credential, or permission was edited for this amendment. Stage 2B was not started.

Search result: no file in `kaito-toolkit`, `mt5-notion-journal`, the Nanobot Kaito notes, or the downloaded Kaito briefs contained the KT decision register. `ict_engine.py` is cited as current behavior. It is not the authority for section 3.6.

| Decision | Spec ID | What `1.0.0-m1` had wrong or missing |
|---|---|---|
| KT-010 first-touch plateau anchor | K-STRUCT-03 | Swing geometry was absent. K-STRUCT-02 had only the confirmation delay. |
| Swing-tier hierarchy; strict LTH/LTL external boundaries | K-STRUCT-04 | Absent. The tier list is still U-TIER-ENUM. |
| C2 latest-pivot tie-break | K-STRUCT-05 | Absent. |
| H2 write-once confirmation index; distinct pivot and confirmation times | K-STRUCT-02 | The delay was present. Write-once was absent. |
| M1 `FVG_REBALANCE` promotion | K-FVG-01 | Absent. The transition text is U-M1-TRANSITION. |
| L2 no timeout on pending transitions | K-STATE-01 | Absent. |
| A3 / N2 bottom-up cold start | K-STATE-02 | Absent. The steps are U-COLDSTART. |
| KT-014 / M2 | U-KT014 | Not recoverable. No semantic row was added. |
| A2 confirmation index `sweep_index + 2` | K-SWEEP-02 | K-SWEEP-01 had a later availability bar and no index. The code's 0.1 ATR test was not adopted. |
| Decision 2 permanent pool consumption | K-POOL-01 | Absent. Eligible pools stay unnamed. |
| H1 `ob.cisd_event.index` cutoff | K-BOUND-01 | Absent. K-FAIL-01 and K-RISK-REL are unchanged. |
| Decision 3 UTC SMT causality | K-SMT-01 | X-SMT said only that the legacy gate is not mandatory. The pairing rule was absent. SMT is still not an entry step. |
| Reported M15-external / M5-internal liquidity, and M5 point-of-interest touch before the sweep | U-TF-SEQ | Previously reported. Source wording not recovered. No semantic change. |
| KT-009 and KT-011 as batch names | Named in section 3.6 | No separate sentence was recovered for either ID. |

The `U-TF-SEQ` cell above, and the `K-POOL-01` cell that says eligible pools stay unnamed, are the `1.1.0` search record. Section 14 restores the 2026-11-28 owner wording. Those two cells are not the current rule. `U-TIER-ENUM` remains the missing swing-tier list.

The K-LEVEL-02 correction cell still says a later implementation would use Monday 00:00 New York. That cell is a Milestone 1 note under "Correction later, not in this milestone." The specification rule remains "Monday-based." Version `1.1.0` does not adopt that clock.

The checks below are the `1.1.0` record. Version `1.1.7` later expands `K-ENTRY-02`, `K-ENTRY-03`, and `K-ENTRY-04` and restores `U-TF-SEQ`. Entry remains the 50% level.

| Check | Result |
|---|---|
| Every new section 3.6 ID and every new section 4 ID appears in this file. | Pass, by the rows above. |
| K-ENTRY-01 through K-ENTRY-04 are unchanged in meaning. Entry is still the 50% level of the displacement fair value gap. | Pass for `1.1.0`. Version `1.1.7` adds discovery, wick-to-wick bounds, and fill eligibility. The 50% level remains. |
| X-OB, X-CISD, and X-SMT remain non-baseline as entry requirements. | Pass |
| K-RISK-01, K-RISK-02, and K-RISK-REL are unchanged. No combined stop formula was added. | Pass |
| U-LONDON, U-ROLLOVER, and U-DXY have no new values. | Pass |
| Unrecovered decision text is labeled unrecovered and is not replaced with a code comment or a generic ICT step. | Pass |
| This amendment does not claim that a test suite passed. | Pass |

## 8. Amendment `1.1.1` (2026-12-26)

Documentation only. The user confirmed that MT5 MCP is the sole approved market-data source and direction, and that TwelveData is not approved.

| Sentence removed from `1.1.0` | Replacement |
|---|---|
| Section 6 said this document does not select a data vendor, and that TwelveData remains what `main.py` calls today. | Removed sentence, retained here as audit history only. It is not current policy. K-DATA-01 replaces it. The TwelveData call remains only a legacy source-code observation: non-baseline, not approved for use, and not Kaito's market-data source. |
| The data-facts row "Verified in the runner. Not an approved desk source." | The same files are cited as a legacy source-code observation that must not be used. |

No repository evidence shows an implemented Kaito Toolkit MT5 MCP reader or a verified history sample. `live_history` in `kaito_baseline/coverage.py` is the string `not_measured`. This correction did not run tests, connect to MT5, or edit code. Integration is not claimed complete.

## 9. Amendment `1.1.2` (2026-12-26)

The user authorized a controlled local demo-execution boundary. Strategy rules, K-RISK-REL, K-DATA-01, and the market-data sentences are unchanged. K-AUTH-03 is still not issued. No execution secret is stored in the toolkit.

Section 3 remains the Milestone 1 map. Its close-script line numbers and the sentence "This milestone does not edit or run that script" describe that milestone. They are not a description of the file after this amendment. The K-FAIL-01 cell that says no new execution logic was added is also a Milestone 1 statement.

The table below is the `1.1.2` record. It is not the current `1.1.6` plan-route or identity record. Section 13 is current for the anchor and the quarantined plan route.

| Item | `1.1.2` record |
|---|---|
| Close script | Invocation is disabled in `Nanobot-Workspace\_close_confirmed_positions.py`. The file remains. It does not read a token, open a session, or call a close tool. It does not import `kaito_execution`. |
| Gateway | `kaito_execution.DemoExecutionGateway.submit` is the only mutation entry added by this version. The shipped `DemoExecutionConfig` has an empty demo-identity set. Account activation is pending. |
| Server boundary | MCP server source was not in the inspected repositories. This gateway is a local gate. It is not a server-side credential split. `demo-execution` and `market-data-read` are local scope names only. |
| Live | Live and real modes are rejected. A generic execution flag does not authorize them. No live-enable control was added. |
| K-FAIL-01 | `order` and `modify` return `stop_relationship_unresolved` and do not call a transport. The gateway does not calculate a stop, a buffer placement, a risk distance, a 1:3 price, or a size. Legacy `build_trade_plan` is unchanged and is not this gateway. |
| Tests | `tests/execution` uses fakes. This record does not claim an MT5 call. |

## 10. Amendment `1.1.3` (2026-12-26)

The user verified one Exness demo read: broker `Exness (KE) Limited`, server `ExnessKE-MT5Trial10`, type `demo`, and login fingerprint `78f17a97e099`. JustMarkets demo was reported with broker `Just Global Markets Ltd.` and server `JustMarkets-Demo`, and with no login fingerprint. Strategy rules and K-RISK-REL are unchanged.

The section 9 sentence that the shipped identity set is empty is the `1.1.2` record. It is not the current configuration. The `stop_relationship_unresolved` reason in this section is the `1.1.3` record. The sentence in section 9 that legacy `build_trade_plan` is unchanged is the `1.1.2` record. Section 13 is the current plan-route record.

| Item | `1.1.3` record |
|---|---|
| Exness | `VERIFIED_EXNESS_DEMO` is the only shipped `DemoIdentity`. The raw login is not stored. |
| JustMarkets | Not configured. A snapshot with that broker and server and no fingerprint fails closed with `fingerprint_missing`. |
| Match | Broker, server, and fingerprint must all match. A loose string is rejected. |
| Transport | The default transport still performs no network I/O. `order` and `modify` still return `stop_relationship_unresolved`. |

## 11. Amendment `1.1.4` (2026-12-26) — withdrawn

This section records the withdrawn 25-pip reading. It is not the current risk rule. Section 12 replaces that withdrawn total with the `1.1.5` cap record. Section 13 is the anchor record. Section 14 does not replace that anchor. Section 5 checks that say the relationship is unresolved, and the section 7 check that says K-RISK-REL is unchanged, are the records of those earlier versions.

| Item | Withdrawn reading |
|---|---|
| K-RISK-01 | Structural stop distance maximum remains 10 pips. That maximum is not the final protective-stop distance. |
| K-RISK-02 | Buffer maximum remains 15 pips. |
| K-RISK-REL / U-STOP | Resolved as Option B. The buffer is applied separately beyond the structural invalidation/stop level and is outside the 10-pip structural maximum. The final entry-to-protective-stop distance may exceed 10 pips. It is 25 pips only when both maxima are independently reached. |
| K-RISK-03 | 1:3 of the fully defined risk distance. Defined risk includes the separately applied buffer. The target price stays blocked. |
| U-STOP-ANCHOR | The structural invalidation price and the long/short placement are not named. |
| K-FAIL-01 | `kaito_execution` rejects `order` and `modify` with `stop_anchor_unresolved`. It does not calculate a stop price, a risk distance, a 1:3 price, or a position size. The default transport is not called for those operations. Legacy `build_trade_plan` is unchanged and is not this gateway. |
| Tests | `tests/execution` covers the fail-closed reason with fakes. This record does not claim an MT5 call. |

## 12. Amendment `1.1.5` (2026-12-26)

The user corrected K-RISK-REL. The maximum total stop-loss distance from entry is 15 pips. That total includes a buffer of at most 5 pips beyond the structural invalidation level. Structural distance is at most 10 pips. A total of 25 pips is not permitted. This section is the `1.1.5` cap record. Section 13 names the anchor.

| Item | `1.1.5` record |
|---|---|
| K-RISK-01 | Structural distance from entry to invalidation is at most 10 pips. That maximum is not the total stop. |
| K-RISK-02 | Buffer beyond the structural invalidation level is at most 5 pips. |
| K-RISK-REL / U-STOP | Resolved. The total is structural distance plus buffer. Structural distance is at most 10 pips, buffer is at most 5 pips, and total is at most 15 pips. The buffer is outside the 10-pip structural distance and inside the 15-pip total. |
| K-RISK-03 | 1:3 of the total entry-to-stop distance. That total includes the buffer and is at most 15 pips. The target price stays blocked. |
| U-STOP-ANCHOR | The structural invalidation price and the long/short placement are not named. |
| K-FAIL-01 | `kaito_execution` rejects `order` and `modify` with `stop_anchor_unresolved`. `validate_stop_distances` rejects an over-cap count with `stop_distance_exceeds_cap` and a total that is not the sum of the components with `stop_distance_inconsistent`. It does not calculate a stop price, a risk distance, a 1:3 price, or a position size. Passing counts do not authorize an order. The default transport is not called for `order` or `modify`. Legacy `build_trade_plan` is unchanged and is not this gateway. |
| Identity | JustMarkets stays out. No fingerprint is invented for it. |
| Tests | `tests/execution` covers the 10, 5, and 15 caps, the rejection of a 25-pip total, and the unnamed-anchor block with fakes. This record does not claim an MT5 call. |

## 13. Amendment `1.1.6` (2026-12-26)

The user named the structural stop anchor. Section 12 is the cap record. Its sentence that the anchor and the long/short placement are not named, and its sentence that legacy `build_trade_plan` is unchanged, are the `1.1.5` record. The table below is the `1.1.6` anchor record. Section 14 is the later restoration. The anchor sentences remain current.

| Item | `1.1.6` record |
|---|---|
| K-ANCHOR-01 / U-STOP-ANCHOR | Buy: anchor is the low of the one originating sell-side liquidity sweep, and the stop is below that low by the buffer. Sell: anchor is the high of the one originating buy-side liquidity sweep, and the stop is above that high by the buffer. A swing, displacement extreme, FVG boundary, candle extreme, or other pivot is rejected with `stop_anchor_unresolved`. |
| Entry | Entry remains the 50% level of the supplied FVG. The scanner's order-block entry is still non-baseline and is not authorized as an order. |
| K-RISK-01, K-RISK-02, K-RISK-REL | Positive structural distance at most 10 pips, positive buffer at most 5 pips, total equal to their sum and at most 15 pips. A total of 25 pips is rejected. These are maxima, not defaults. |
| K-RISK-03 | A valid quote returns a 1:3 target measured from the total risk, including the buffer. |
| Pip size | No canonical pip size is stored. `evaluate_protective_stop` fails closed with `pip_metadata_unavailable` unless the caller supplies one. |
| Legacy route | After the legacy order-block stage, `fractal_descend` returns `valid=False` and `trade_plan=None`. `compute_structural_sl` raises `LegacyStopQuarantined` and returns no price. `build_trade_plan` returns a non-executable plan with `valid=False`, no stop, no target, and reason `legacy_plan_quarantined`. Alerts and charts display a stop or a target only when the signal is valid and the plan is valid. |
| Example config | `config.example.json` `sl_buffer_pips` is null. `sl_buffer_pips_status` is `legacy_non_authoritative_quarantined`. The numeric pad `0.0004` is not stored and was not converted into a pip count. |
| Orders | `submit` of `order` and `modify` still does not call a transport. A passing quote is not execution readiness. JustMarkets stays out. This record does not claim an MT5 call. |
| Scanner limit | The current scanner does not implement liquidity sweep, then displacement, then FVG, then entry at the FVG 50% level, and it does not confirm displacement or FVG entry. Strategy detection is not implemented. |

## 14. Amendment `1.1.7` (2026-12-26)

Documentation only. The owner log dated 2026-11-28 and 2026-11-29 was supplied as already approved. This section records it. It does not ask for those decisions again. No code, test, config, broker call, or execution permission is changed. The section 2 sequence remains sweep, then displacement, then fair value gap, then the 50% level. `X-CISD` stays non-baseline. Section 3.8 of the specification is subordinate historical scope.

| Item | `1.1.7` record |
|---|---|
| Search gap | Versions `1.1.0` and `1.1.6` said `U-TF-SEQ` and the eligible pools were unrecovered. That described the 2026-12-26 repository search. It did not describe the Notion owner log. |
| `U-TF-SEQ` | M15 external confirmed liquidity is preferred. M5 internal confirmed swings and equal highs and lows are eligible only inside an active M15 point-of-interest interaction. Demand or low-side context expects a sell-side raid. Supply or high-side context expects a buy-side raid. The parent M15 point of interest is valid in the active Daily, H4, and M15 context. A completed M5 candle wick-touches or overlaps it, and that close is at or before the sweep candle's open. The same M5 candle cannot both first-touch the point of interest and raid. M15 tier wins first. M5 is the fallback only when no M15 candidate qualifies. Nearest in the winning tier. Equal-nearest ties fail closed. All candidates are preserved. Source category, timeframe, and stable identity are kept. This is not `U-TIER-ENUM`. |
| `K-RAID-01` | Sell-side reference is the Bid immediately before the raid. Buy-side reference is the Ask immediately before the raid. The timestamp is strictly before the raid. Midpoint and close are not proxies. The stop anchor remains the sweep low for a buy and the sweep high for a sell. |
| `K-POOL-01` | The 2026-11-25 wick-touch window remains. M3 monitoring also consumes on a completed wick touch or exact equality after confirmation. Raid-through is `high` strictly above the pool for buy-side liquidity and `low` strictly below the pool for sell-side liquidity. Age expiry is separate from `K-SWEEP-02`. Twenty completed M5 candles and twenty completed M3 candles are calibration baselines, not proven optima. |
| `K-ENTRY-03` | A structurally valid three-candle gap with strictly positive width is discoverable. There is no fixed pip floor. Normalized size uses the prior Wilder ATR(14) on the native timeframe, available before C3 opens. The minimum floor stays zero. Maximum age stays unresolved. `U-M1-TRANSITION` stays unresolved. |
| `K-ENTRY-04` | The Tier 0 entry is the exact 50% midpoint of the displacement gap's full wick-to-wick bounds. Buy-limit eligibility requires Ask at or below the limit. Sell-limit eligibility requires Bid at or above the limit. A wick is not a fill. The fill test is not an order. |
| `K-CAUSAL-01` | Five exact M1 bars per M5 candle, three per M3 candle, unique ordered finite OHLC, exact continuity on both gap pairs, fail closed on a known gap, canonical UTC close, same-close atomic batches, validate and deduplicate before evaluation, no invented intra-batch order, and prefix-replay invariance. Composite continuity was approved on 2026-11-29. |
| `K-ENTRY-02` | The 70% body and 1.5× prior Wilder ATR(14) values are provisional evaluation baselines for H4, M15, M5, and M3. Daily is excluded. Production qualification remains a calibration dependency. |
| Section 3.8 | The M5 CISD linker and the M3 refinement, liquidity, and chain contracts stay historical. They are not Tier 0 gates. M3 is not mandatory. |
| Still open | `U-LONDON`, `U-ROLLOVER`, `U-DXY`, `U-TIER-ENUM`, `U-M1-TRANSITION`, `U-COLDSTART`, `U-KT014`, `U-SMT-TEST`, KT-009 text, KT-011 text, fair-value-gap maximum age, canonical pip size, and a buffer default. |

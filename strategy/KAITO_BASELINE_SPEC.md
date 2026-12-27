# Kaito Baseline Specification

| Field | Value |
|---|---|
| Document ID | `kaito-baseline` |
| Version | `1.1.7` |
| Status | Canonical strategy authority. Version `1.1.6` names the sweep-extreme stop anchor. Version `1.1.7` restores owner-approved 2026-11-28/29 pool, FVG, continuity, and replay rules that the 2026-12-26 repository search had marked unrecovered. It does not authorize strategy detection, Stage 2B, or live execution. |
| Date | 2026-12-26. Version `1.0.0-m1` was written the same day. Version `1.1.0` reconciles decisions accepted on 2026-11-25. Version `1.1.1` records the approved market-data direction. Version `1.1.2` records the authorized local demo-execution boundary. Version `1.1.3` records the verified Exness demo identity. Version `1.1.4` recorded a withdrawn 25-pip reading. Version `1.1.5` corrects that reading. Version `1.1.6` names the sweep-extreme anchor. Version `1.1.7` records the 2026-11-28/29 owner log. |
| Scope | Historical Milestone 1 scope was this file and `strategy/TRACEABILITY.md` only. Version `1.1.6` also records the quarantined legacy plan route already present in the scanner helpers, alerts, and charts. Version `1.1.7` is documentation only. It does not authorize strategy detection, Stage 2B, or live execution. |
| Source pin | `kaito-toolkit` `89681fb34e90cd10c31dd8e435066e1c137395c1` |
| Journal pin | `mt5-notion-journal` `053c414c2da657bfe6c64dd617f2c2bba4483884`, inspected, not modified |
| Authority | Approved Kaito decisions stated in this document. The 2026-11-25 decision matrix reconciled here is part of that authority. The owner-approved design log dated 2026-11-28 and 2026-11-29, recovered from the project progress record, is part of that authority for the rules this version restores. Existing code is evidence of what is built. Existing code is not authority. |
| Supersedes | `1.1.6` for the sentences that say `U-TF-SEQ` was not recovered and that eligible sweep pools remain unnamed. The 10, 5, and 15 pip caps, `K-ANCHOR-01`, the section 2 entry sequence, `X-CISD`, and the market-data sentences stay in force. Every earlier rule that this version does not explicitly amend remains in force. |

This document is the source of truth for the approved Kaito strategy. Code must become traceable to it. Code must not silently become the source of strategy truth.

Historical Milestone 1 statement: Milestone 1 creates this statement. It does not change `fractal_engine.py`, `ict_engine.py`, `smt.py`, `session_filter.py`, `trade_math.py`, `main.py`, data fetch, MT5 clients, credentials, databases, or the journal dashboard. Version `1.1.6` later quarantines the executable plan route in those scanner helpers, in alerts, and in charts. That later change is recorded in sections 3.5, 5.1, and 6. It does not implement strategy detection.

## 1. How to read this document

Each rule has a stable ID, a status, an approved meaning, and a pointer to the traceability record.

Status values:

| Status | Meaning |
|---|---|
| Approved baseline | Part of Tier 0. Only the user can change it. |
| Approved principle | The principle is Tier 0. A numeric or clock bound is still unresolved. |
| Supporting context | May be studied. It is not an entry requirement. |
| Existing implementation, non-baseline | Present in code. It is not Tier 0. |
| Not present | Not found in the inspected source. It stays out of Tier 0. |
| Unresolved | The user has not approved a value or a relationship. No module may invent one. |

Fail closed means: do not emit a stop, a risk distance, a target price, an order, or a pass decision. Record the unresolved ID as the reason. Do not substitute a legacy formula.

## 2. Tier 0 entry

The authoritative entry model is:

**Liquidity sweep, then displacement, then fair value gap, then entry at the 50% level of that fair value gap.**

| Step | ID | Meaning |
|---|---|---|
| 1 | K-ENTRY-01 | A liquidity sweep establishes the setup. |
| 2 | K-ENTRY-02 | Displacement confirms the move. The 70% body and 1.5× prior Wilder ATR(14) figures are provisional evaluation baselines only. They are not production thresholds. |
| 3 | K-ENTRY-03 | The fair value gap created by that displacement is the entry mechanism. A structurally valid three-candle gap with strictly positive width is discoverable. |
| 4 | K-ENTRY-04 | The entry price is the exact 50% midpoint of that fair value gap's full wick-to-wick bounds, after the bar that completes the gap has closed. |

An order block may form inside the same price sequence. Its presence does not replace the fair value gap and does not create a second required entry. Kaito uses the fair value gap for entry.

K-ENTRY-02. Owner record R-02, 2026-11-29. A net body of 70% of the run range, and a run range of at least 1.5 times the prior Wilder ATR(14), were approved only as provisional evaluation and calibration baselines. The calibration protocol covers H4, M15, M5, and M3. Daily cannot borrow another timeframe's thresholds. Production qualification of displacement is pending. That pending qualification is an implementation and calibration dependency. It is not an open owner decision, and this version does not ask for the thresholds to be approved again. The unused scanner function that contains those checks is not the production test.

K-ENTRY-03. Owner decision, 2026-11-28. Any structurally valid three-candle fair value gap with strictly positive width is discoverable. There is no fixed pip floor. The normalized size is the gap width divided by the prior Wilder ATR(14) on the gap's native timeframe. That ATR must be available before candle C3 opens. The minimum-size floor stays zero until empirical calibration and a separate approval. Age is counted in completed candles of the native timeframe. The maximum age is not calibrated and stays unresolved. This discovery rule does not define the `FVG_REBALANCE` states in `U-M1-TRANSITION`. The decision label `M1` on `K-FVG-01` is not a one-minute bar rule. The scanner's three-candle inequality is not adopted as this wording.

K-ENTRY-04. Owner decision, 2026-11-28, kept by the 2026-12-26 sequence. The entry is the exact 50% midpoint of the selected fair value gap's full wick-to-wick bounds. For Tier 0, that gap is the displacement gap in section 2. A buy-limit fill is eligible only when Ask is less than or equal to the limit. A sell-limit fill is eligible only when Bid is greater than or equal to the limit. An OHLC wick through the midpoint does not prove an executable fill. This fill test does not place, modify, or cancel an order. The historical choice between an M5 gap and an M3 child gap is section 3.8. It is not a Tier 0 requirement.

The following are not Tier 0, whether or not the current scanner requires them:

| Item | ID | Status |
|---|---|---|
| Order-block entry, including the order-block midpoint and the CISD candle open | X-OB | Existing implementation, non-baseline |
| CISD as an entry requirement | X-CISD | Existing implementation, non-baseline |
| SMT as a mandatory gate | X-SMT | Existing implementation, non-baseline |
| Silver Bullet windows | X-SB | Existing implementation, non-baseline |
| 4-hour dealing-range filter as an entry requirement | X-H4 | Existing implementation, non-baseline |
| OTE | X-OTE | Not present |
| MSS as a required entry step | X-MSS | Existing structure classification, non-baseline |

`fractal_descend()` in `fractal_engine.py` is a legacy scanner. It is not this baseline. Traceability records what it actually does. Historical statements through version `1.1.5`, including Stage 2A, did not authorize a change to that scanner. Version `1.1.6` changes only the plan-authorization tail: after the legacy order-block stage, `fractal_descend` returns an invalid signal and no `TradePlan`. That change does not implement Tier 0 detection. The current scanner does not implement liquidity sweep, then displacement, then fair value gap, then entry at the FVG 50% level, and it does not confirm displacement or FVG entry. The order-block midpoint and the CISD candle open remain observations only.

## 3. Approved rules

### 3.1 Instruments

| ID | Status | Approved meaning |
|---|---|---|
| K-INST-01 | Approved baseline | Traded instruments are EURUSD and GBPUSD. |
| K-INST-02 | Supporting context. Source unresolved. | DXY is supporting market context. It is not a traded entry instrument. The symbol, feed, and any synthetic construction are unresolved. See U-DXY. |
| K-INST-03 | Approved baseline | The JPY basket, gold, and NAS100 are out of scope. They are not approved trades. Weights inside a synthetic dollar formula are not approval to trade those markets. |

Detector functions that accept any OHLC frame do not approve the symbol in that frame.

### 3.2 Structure and sweep

| ID | Status | Approved meaning |
|---|---|---|
| K-STRUCT-01 | Approved baseline | A break of structure requires a candle-body close beyond the relevant swing. A wick through the swing is not a break of structure. |
| K-STRUCT-02 | Approved baseline | A swing is unavailable until its confirmation bar has closed. Pivot time and confirmation time are distinct. The confirmation index is write-once: later bars do not revise it. Geometry and the anchor candle are K-STRUCT-03. |
| K-SWEEP-01 | Approved baseline | A liquidity sweep is wick-based. The sweep event time is the wick. If a later bar is required before the sweep is knowable, that later bar is the availability time. The two times stay distinct. The confirmation offset is K-SWEEP-02. A buy-side raid-through is a high strictly above the pool level. A sell-side raid-through is a low strictly below the pool level. That inequality is separate from the two-candle confirmation. |
| K-CAUSAL-01 | Approved baseline | A decision at time T uses only closed bars available at T. Forming bars are excluded. Events are not repainted when later bars arrive. Each M5 candle requires five exact underlying M1 bars, and each M3 candle requires three. For both fair-value-gap pairs, C1–C2 and C2–C3, the bars are unique, ordered, and finite OHLC with exact minute continuity. A known gap, closure, or marker fails closed. Composite continuity was owner-approved on 2026-11-29. A completed candle becomes available at its canonical UTC close. Events that share a close form one atomic timestamp batch. The full batch is ingested, validated, and deduplicated before evaluation. No order inside that timestamp is invented. A strictly-before rule stays strictly-before. Replay of a prefix repeats the decisions that prefix supported. This rule does not claim that a one-minute history sample is present in the repository. |

### 3.3 Levels and time

| ID | Status | Approved meaning |
|---|---|---|
| K-LEVEL-01 | Approved baseline | Previous day high and previous day low use the New York midnight day boundary. A 17:00 New York day is not this rule. |
| K-LEVEL-02 | Approved baseline | Weekly levels are Monday-based. |
| K-LEVEL-03 | Approved baseline | Sunday is not a daily line. Sunday prices do not define the previous day high or previous day low. |
| K-TIME-01 | Approved principle. Clocks unresolved. | The active entry session is London Open. London and New York remain context. London Close is not part of the active baseline. Silver Bullet is not part of the active baseline. Exact clock bounds are U-LONDON. |
| K-TIME-02 | Approved principle | Time qualifies a setup before price entry is eligible. A price pattern outside the approved session is not an eligible baseline setup. The session clocks are U-LONDON, so this gate cannot pass a setup yet. |
| K-TIME-03 | Approved principle. Bounds unresolved. | New York rollover restrictions apply. The start and end of the restricted window are U-ROLLOVER. No clock from a generic prompt is adopted. |

### 3.4 Risk

K-RISK-01 and K-RISK-02 are the two components of the total stop. Version `1.1.5` corrects K-RISK-REL. The maximum total stop-loss distance from entry is 15 pips. That total includes a buffer of at most 5 pips beyond the structural invalidation level. The structural distance from entry to invalidation is at most 10 pips. Each of those distances must be positive. The maxima are not default distances. A total of 25 pips is not permitted. Version `1.1.6` names the anchor.

| ID | Status | Approved meaning |
|---|---|---|
| K-RISK-01 | Approved baseline | The structural distance from entry to the structural invalidation level is at most 10 pips. This distance is not the final entry-to-protective-stop distance. |
| K-RISK-02 | Approved baseline | The buffer beyond the structural invalidation level is at most 5 pips. |
| K-RISK-REL | Resolved. User correction, 2026-12-26. | The total entry-to-protective-stop distance is the structural distance plus the buffer. The structural distance is at most 10 pips. The buffer is at most 5 pips. The total is at most 15 pips. The buffer sits beyond the structural invalidation level, so it is outside the 10-pip structural distance and inside the 15-pip total. A total of 25 pips is not permitted. Version `1.1.4` recorded that withdrawn total and is not the current rule. |
| K-RISK-03 | Approved baseline | The target is a 1:3 reward multiple of the fully defined risk distance. Defined risk is the total entry-to-protective-stop distance. That total includes the buffer and is at most 15 pips. The target price is entry plus that reward on a buy, and entry minus that reward on a sell. It is calculated only when the sweep anchor, the FVG midpoint, the side, the buffer, and a supplied pip size are all valid. |

K-ANCHOR-01. User decision, 2026-12-26. For a buy, after a sell-side liquidity sweep, bullish displacement, and an FVG, entry remains the 50% level of that FVG. The structural invalidation anchor is the low of that exact liquidity sweep. The protective stop is below that sweep low by the supplied buffer. For a sell, after a buy-side liquidity sweep, bearish displacement, and an FVG, entry remains the 50% level of that FVG. The structural invalidation anchor is the high of that exact liquidity sweep. The protective stop is above that sweep high by the supplied buffer. A swing high, a swing low, a displacement extreme, an FVG boundary, a candle high, a candle low, or any other pivot is not this anchor. If the originating sweep is missing, ambiguous, stale, or not a single identified sweep, the result is fail closed with reason `stop_anchor_unresolved`. This rule does not add a setup test and it does not change sweep, displacement, or FVG detection.

K-RAID-01. Owner decision, 2026-11-28. The reference that identifies which pool was raided is the Bid immediately before the raid for sell-side liquidity, and the Ask immediately before the raid for buy-side liquidity. That timestamp is strictly before the raid. A midpoint or a close is not this reference. `K-RAID-01` is not `K-ANCHOR-01`. The stop anchor remains the sweep low on a buy and the sweep high on a sell.

The legacy price distance `0.0004` is not the 10-pip structural maximum, it is not the 5-pip buffer maximum, and it is not the 15-pip total. `config.example.json` does not store that numeric pad. `sl_buffer_pips` is null, and `sl_buffer_pips_status` is `legacy_non_authoritative_quarantined`. That null is not a pip count and not an approved buffer. No canonical pip size is stored for an instrument. A priced check without a supplied pip size fails closed with reason `pip_metadata_unavailable`. The gateway does not assume a pip size.

No path may treat the 10-pip structural maximum as the final protective-stop distance. No path may use 25 pips as a stop distance. The 15-pip figure is the hard total cap. It is not a default stop, a price, a position size, or an order. The 10-pip figure and the 5-pip figure are component maxima. They are not default distances.

### 3.5 Fail closed

| ID | Status | Required behavior |
|---|---|---|
| K-FAIL-01 | Approved baseline | The anchor rule is K-ANCHOR-01. A missing, ambiguous, stale, or substituted sweep fails closed with reason `stop_anchor_unresolved`. A buy stop that is not below the sweep low, or a sell stop that is not above the sweep high, fails closed with reason `stop_side_mismatch`. A distance that is not positive fails closed with reason `stop_distance_invalid`. A structural distance above 10 pips, a buffer above 5 pips, or a total above 15 pips fails closed with reason `stop_distance_exceeds_cap`. A total that is not the structural distance plus the buffer fails closed with reason `stop_distance_inconsistent`. A supplied target that is not the 1:3 price fails closed with reason `target_mismatch`. No path may calculate a position size. A passing risk quote is not an order. `submit` of `order` and `modify` does not call a transport. A total of 25 pips is not permitted. |
| K-FAIL-02 | Approved baseline | While U-LONDON is unresolved, the London Open gate cannot return eligible. |
| K-FAIL-03 | Approved baseline | While U-ROLLOVER is unresolved, rollover handling cannot return eligible. |
| K-FAIL-04 | Approved baseline | While U-DXY is unresolved, no baseline calculation may consume a DXY series or a synthetic dollar series. |

Version `1.1.6` fail-closed behavior is the risk quote in `kaito_execution.evaluate_protective_stop` and the closed legacy plan route. After the legacy order-block stage, `fractal_descend` returns `valid=False` and `trade_plan=None`. `compute_structural_sl` raises `LegacyStopQuarantined` and returns no price. `build_trade_plan` returns a non-executable plan: `valid=False`, no stop, no target, and reason `legacy_plan_quarantined`. Alerts and charts display a stop or a target only when the signal is valid and the plan is valid. The quote is not an order. The scanner's remaining detection is not evidence that a fail-closed Tier 0 stop exists, and it is not an implementation of strategy detection. The current scanner does not implement liquidity sweep, then displacement, then fair value gap, then entry at the FVG 50% level, and it does not confirm displacement or FVG entry. Historical Milestone 1 and Stage 2A statements that this specification does not change the legacy scanner describe those earlier versions. They are not the current `1.1.6` plan-route record.

### 3.6 Decisions accepted 2026-11-25 and omitted from version 1.0.0-m1

These rules were already approved. Version `1.1.0` records them. It does not ask for them to be approved again. It does not copy them from `ict_engine.py`. A repository search on 2026-12-26 did not find a separate KT decision file in the trees it searched. That search did not include the Notion owner log. The wording below is the authorized 2026-11-25 decision matrix. Where that matrix names a decision and does not state its procedure, this section records the name and section 4 records the missing procedure. No generic ICT step is supplied in its place. The liquidity sequence in `U-TF-SEQ` is not one of those missing procedures. Version `1.1.7` restores it from the 2026-11-28 owner log.

Batch 1, accepted 2026-11-25, under KT-013, KT-010, and KT-009. KT-009 is named in that batch. No separate KT-009 sentence was recovered.

| ID | Decision | Status | Approved meaning |
|---|---|---|---|
| K-STRUCT-03 | KT-010 | Approved baseline | A contiguous equal-price plateau is one swing. The canonical anchor is the first qualifying candle. A swing high qualifies at the first candle where `high[i] > high[i-1]`. A swing low qualifies at the first candle where `low[i] < low[i-1]`. |
| K-STRUCT-04 | KT-013 / KT-010 / KT-009 | Approved baseline | The approved swing-tier hierarchy remains in force. External boundaries are strict LTH/LTL only. |
| K-STRUCT-05 | C2 | Approved baseline | An equal-price tie between pivots uses the latest pivot. This tie-break does not move the K-STRUCT-03 anchor off the first candle of one contiguous plateau. |
| K-FVG-01 | M1 | Approved decision name | `FVG_REBALANCE` promotion is approved. |
| K-STATE-01 | L2 | Approved baseline | Pending transitions have no timeout. |
| K-STATE-02 | A3 / N2 | Approved decision name | Cold start uses a bottom-up hierarchy. |

Batch 2, KT-014 / M2, was previously authorized. Its rule text was not in the matrix and was not found in the repository. It is U-KT014. This version adds no M2 behavior.

Batch 3, approved 2026-11-25, under KT-015 and KT-011. KT-011 is named in that batch. No separate KT-011 sentence was recovered.

| ID | Decision | Status | Approved meaning |
|---|---|---|---|
| K-SWEEP-02 | A2 | Approved baseline | Pool rejection is a two-candle confirmation. The confirmation index is `sweep_index + 2`. The sweep remains unknowable until that confirmation bar has closed. Its availability time is the close of that bar. Its event time remains the wick bar named by K-SWEEP-01. |
| K-POOL-01 | Decision 2, reconciled 2026-11-28 | Approved baseline | A pool is permanently consumed by any wick touch strictly after `pool.confirmed_index` and strictly before `sweep_index`. Consumption does not depend on whether the pool otherwise qualifies. For M3 monitoring, a completed M3 wick touch or exact level equality after confirmation also consumes the pool. A buy-side raid-through is `high` strictly above the pool level. A sell-side raid-through is `low` strictly below the pool level. Age expiry is separate from the two-candle confirmation in `K-SWEEP-02`. The calibration baseline is 20 completed M5 candles for an M5 external pool and 20 completed M3 candles for an M3 internal pool. Those ages are calibration baselines, not empirically proven optima. Each pool keeps its source category, timeframe, and stable identity. The pool is confirmed before the raid, unconsumed, causal, and inside its age baseline. |
| K-BOUND-01 | H1 | Approved baseline | A structural-stop check and an equal-level trap check use the closed `ob.cisd_event.index` as their cutoff. |
| K-SMT-01 | Decision 3 | Approved baseline | An SMT comparison is causal in UTC. It uses the two most recent eligible confirmed primary swings of the required kind. The window is an inclusive 300 minutes in UTC. S1 is the older swing and S2 is the newer swing. Reference pairing is one-to-one, within 30 UTC minutes, and `S1_ref < S2_ref`. |

K-STRUCT-04 does not list the tier names or the promotion steps. Those sentences were not recovered. See U-TIER-ENUM.

K-FVG-01 does not define the state before promotion or the state after promotion. See U-M1-TRANSITION. It does not change K-ENTRY-03 or K-ENTRY-04. Entry remains the 50% level of the displacement fair value gap.

K-STATE-02 does not define the cold-start steps. See U-COLDSTART.

The sentence in version `1.1.0` and version `1.1.6` that eligible sweep pools remain unnamed recorded a repository search that did not include the 2026-11-28 owner log. It is not the current rule. `U-TF-SEQ` names the pools. The M3 age and the M3 equality-consumption sentence in `K-POOL-01` apply when an M3 pool is monitored. Section 3.8 keeps that monitoring subordinate. It is not a Tier 0 requirement.

K-BOUND-01 does not choose the stop anchor. K-ANCHOR-01 does. The `ob.cisd_event.index` cutoff is not the sweep low or the sweep high. K-BOUND-01 does not make an order block or a CISD event the entry. K-ENTRY-01 through K-ENTRY-04 are unchanged in sequence. X-OB and X-CISD stay non-baseline as entry requirements.

K-SMT-01 is the causal comparison rule when a comparison is made. It does not insert SMT into the entry sequence. X-SMT remains the legacy scanner's mandatory gate, and that gate is still not Tier 0. K-SMT-01 does not state the price test that classifies divergence, and it does not resolve U-DXY. While U-DXY is unresolved, K-FAIL-04 still forbids a baseline calculation from consuming a DXY series.

`U-TF-SEQ`. Owner decision, 2026-11-28, Option C. This is a liquidity-pool hierarchy. It is not `U-TIER-ENUM`, and it does not name LTH or LTL swing tiers. M15 external confirmed liquidity is preferred. M5 internal confirmed swing highs and swing lows, and equal-high and equal-low pools, are also eligible only inside an active M15 point-of-interest interaction. A demand or low-side context expects a sell-side raid. A supply or high-side context expects a buy-side raid. Each pool keeps its source category, timeframe, and stable identity. The pool is confirmed before the raid, unconsumed, causal, and age-valid under `K-POOL-01`.

The parent M15 point of interest is valid and eligible in the active Daily, H4, and M15 context. A completed M5 candle must wick-touch or overlap that point of interest, and that candle's close is at or before the sweep candle's open. One M5 candle that both first-touches the point of interest and raids liquidity is ambiguous and is rejected.

Competing pools use the M15 external tier first. The M5 internal tier is the fallback only when no M15 external candidate qualifies. The winner is the nearest pool inside the winning tier. An equal-nearest tie fails closed. Every candidate is preserved. The pre-raid reference is `K-RAID-01`, not the stop anchor.

Version `1.1.0` said this sequence had no recovered wording because the 2026-12-26 repository search did not find it. That search result remains true for the trees it named. The owner log supplies the wording, so this version records it and does not ask for the same decision again.

### 3.7 Market data

| ID | Status | Approved meaning |
|---|---|---|
| K-DATA-01 | Approved baseline | MT5 MCP is the sole approved market-data source and the sole approved data direction for Kaito Toolkit. |

Legacy implementation fact: `main.py` currently calls TwelveData through `fetch_full_dataset`. This path is not approved and must not be used as Kaito's market-data source. `data_fetch.TwelveDataClient` and the `forex-ict/scripts` `MetaTrader5` imports are the same class of legacy implementation. None of them is K-DATA-01.

The current MT5 MCP implementation and availability must be independently verified. This specification does not claim integration is complete. `kaito_baseline` records `live_history` as `not_measured`. No MCP client is present in `kaito-toolkit` or in `mt5-notion-journal` `src`. This version does not connect to MT5.

### 3.8 Historical Setup Linker and M3 refinement (2026-11-28/29)

This section preserves the owner-approved Setup Linker. It is subordinate historical scope. It is not a Tier 0 entry requirement. The current entry sequence remains section 2: liquidity sweep, then displacement, then fair value gap, then the 50% level. The 2026-12-26 sequence supersedes CISD as a required entry gate. It does not erase the pool, fair-value-gap discovery, continuity, and replay rules restored in this version. `X-CISD` stays non-baseline. M3 refinement is not mandatory.

M5 sweep to CISD, 2026-11-28/29. The CISD reference run is post-raid only. The reference is the open of the first qualifying directional run. A doji breaks the run. Confirmation is a strict body close strictly after the two-candle sweep confirmation. Pairing is one-to-one with the most recent eligible unpaired sweep. Fair-value-gap candle C1 opens at or after the raid open. Candle C3 closes at or after the linked CISD confirmation. The same close is allowed. Direction agrees. The CISD candle may be fair-value-gap candle C2. The first qualifying fair value gap for that CISD wins and is immutable.

M3 refinement, 2026-11-28. It runs only after a complete, valid, and eligible M5 parent and M5 fair value gap. The M3 chain is causal and after the parent gap. The M3 gap is fully contained in the parent M5 gap. Direction agrees. The first complete eligible child wins and locks. There is no replacement and no fallback after selection. A child is invalid when its parent is invalid.

M3 liquidity, 2026-11-28. M5 external pools that belong to the selected parent come first. M3 internal swing and equal-level pools inside that parent M5 gap are the fallback only when no eligible M5 external pool exists. Direction follows the parent. Nearest-in-tier selection uses the strict pre-raid Bid or Ask from `K-RAID-01`. An equal-nearest tie fails closed. A pool is not borrowed from another parent.

M3 chain, 2026-11-28. It mirrors the M5 sweep, CISD, and fair-value-gap contract. Two subsequent M3 candles confirm the sweep. The maximum pool age is 20 completed M3 candles, tagged as a calibration baseline. The CISD is raid-anchored. A doji breaks the run. The body close is strict and after sweep confirmation. Pairing is one-to-one. Fair-value-gap candle C1 is post-raid, and C3 closes at or after the CISD close. The first eligible gap wins, and that gap is fully contained in the parent M5 gap.

Inside this linker, an absent M3 child used the immutable M5 gap, and a selected M3 child used the immutable M3 gap. Section 2 does not require that choice.

## 4. Unresolved decisions

`U-STOP`, `U-STOP-ANCHOR`, and `U-TF-SEQ` are resolved. The other items in the table are preserved on purpose. Values are not supplied for them. The 2026-11-28 liquidity tiers do not resolve `U-TIER-ENUM`.

| ID | Topic | What is approved | What remains unresolved |
|---|---|---|---|
| U-STOP | Resolved with K-RISK-REL. User correction, 2026-12-26. | The total entry-to-protective-stop distance is the structural distance plus the buffer. Structural distance is at most 10 pips. The buffer beyond invalidation is at most 5 pips. The total is at most 15 pips. A total of 25 pips is not permitted. | Nothing in this distance question. The anchor is the resolved `U-STOP-ANCHOR` row. |
| U-STOP-ANCHOR | Resolved with K-ANCHOR-01. User decision, 2026-12-26. | Buy: the anchor is the low of the originating sell-side liquidity sweep, and the protective stop is below that low by the buffer. Sell: the anchor is the high of the originating buy-side liquidity sweep, and the protective stop is above that high by the buffer. Entry remains the FVG 50% level. The pre-raid Bid or Ask in `K-RAID-01` is not this anchor. | Nothing in the anchor question. A sweep that cannot be identified unambiguously still fails closed with `stop_anchor_unresolved`. No canonical pip size is stored. The buffer has no approved default. |
| U-LONDON | London Open bounds | London Open is the only active entry session | Start time, end time, and timezone expression of that window |
| U-ROLLOVER | New York rollover | A restriction applies | Start, end, and which dates or weekdays it covers |
| U-DXY | Dollar context | DXY may be context and is not a traded entry | Symbol name, broker suffix, feed, and whether any synthetic series is allowed |
| U-TIER-ENUM | Swing-tier enumeration | K-STRUCT-04: the hierarchy is in force, and external boundaries are strict LTH/LTL only | The swing-tier names and the promotion steps. Not recovered from a decision record on 2026-12-26. The resolved `U-TF-SEQ` liquidity tiers are a different hierarchy and do not fill this row. |
| U-M1-TRANSITION | `FVG_REBALANCE` promotion | K-FVG-01: the promotion is approved | The state before promotion and the state after promotion. Not recovered |
| U-COLDSTART | Bottom-up cold start | K-STATE-02: cold start is bottom-up | The cold-start steps. Not recovered |
| U-KT014 | KT-014 / M2 | Previously authorized | The rule text. Not present in the 2026-12-26 matrix and not found in either repository |
| U-TF-SEQ | Resolved. Owner decision, 2026-11-28, Option C. | M15 external confirmed liquidity is preferred. M5 internal confirmed swings and equal highs and lows are eligible only inside an active M15 point-of-interest interaction. Demand expects a sell-side raid. Supply expects a buy-side raid. M15 tier first, then M5 only if no M15 candidate qualifies. Nearest in the winning tier. Equal-nearest ties fail closed. Candidates are preserved. The pre-raid reference is `K-RAID-01`. | Nothing in this liquidity-sequence question. Version `1.1.6` said the wording was not recovered. That sentence was the repository-search gap. It is not the current rule. This row does not resolve `U-TIER-ENUM`. |
| U-SMT-TEST | SMT divergence classification | K-SMT-01 pairing, order, and UTC windows | The price comparison that classifies divergence. Not stated in the recovered matrix or in the 2026-11-28/29 log supplied for this version |

The following stay unresolved. This version does not fill them, and it does not treat them as newly open questions: `U-LONDON`, `U-ROLLOVER`, `U-DXY`, `U-TIER-ENUM`, `U-M1-TRANSITION`, `U-COLDSTART`, `U-KT014`, `U-SMT-TEST`, the separate KT-009 sentence, the separate KT-011 sentence, the fair-value-gap maximum age, the canonical pip-size source, and a default buffer inside the 5-pip maximum. Provisional displacement thresholds are recorded under `K-ENTRY-02` and are not a row in this table.

The clock values present in `session_filter.py` and `config.example.json` are implementation details of the legacy scanner. They are not the resolution of U-LONDON. The comment in `session_filter.py` that calls those windows standard ICT does not approve them. No provisional window from 2026-11-26 is adopted.

`data_fetch.compute_synthetic_dxy` is not the resolution of U-DXY.

## 5. Execution isolation

Three authorities exist. They use three different credentials. A credential is execution-capable when a server will accept an order placement, an order modification, or a position close from it. A client that chooses not to call those tools is not a credential boundary.

| ID | Authority | Credential | Allowed | Forbidden |
|---|---|---|---|---|
| K-AUTH-01 | Research | Research identity. No MT5 secret. | Read this specification, local snapshots, the journal extract, and write a future trial ledger. Hermes, when later connected, uses this side with no trading tools. | Any MT5 token, terminal password, trading login, order, modification, or close. |
| K-AUTH-02 | Read-only MT5 | A separate read-only credential, not issued by this milestone. | Bars, symbol specifications, and account or deal history, only from a future snapshot writer that loads this secret. | Order placement, order modification, and position closing. The server must reject those calls for this credential even if the terminal reports trading as allowed. |
| K-AUTH-03 | Execution | A third credential. Not issued in Milestone 1 and not issued by the current roadmap through the desk UI milestone. | None now. A later demo stage would require a new user approval, a separate process, and a deterministic risk gate. | Being stored in the research tree, being loaded by the read-only writer, or being given to Hermes. |

A research token must not be the read-only token. A research token must not be an execution token. The read-only token must not be an execution token.

Version `1.1.2` does not change this credential table. K-AUTH-03 remains unissued. The local gateway in section 5.1 is not that credential, and its shipped configuration authorizes no account.

**Historical source, inspected before version `1.1.2`.** `Nanobot-Workspace\_close_confirmed_positions.py` read `MT5_MCP_TOKEN` and called `trade_close_single_position`. The script continued when `mcp_trade_allowed` was true. One bearer secret was used for account reads and for a position close. That pattern was not K-AUTH-01, K-AUTH-02, or K-AUTH-03. Those inspection line numbers are not repeated here, because version `1.1.2` replaces that invocation.

**Verified in current source.** `mt5_gateway.py` exposes `account_info`, `history_deals_get`, and `symbol_info` only. That method list is narrow. It is not by itself the read-only credential in K-AUTH-02, because the underlying terminal login was not proven incapable of trading. Live permission was not checked.

This milestone does not rotate tokens, edit environment files, change `mcp_trade_allowed`, or connect to MT5.

**Version `1.1.2`.** `Nanobot-Workspace\_close_confirmed_positions.py` remains on disk and is not an execution route. Invocation fails before a network call, a token read, or an account lookup. The file does not import the toolkit gateway. Other Nanobot scripts are unchanged. This version does not delete the file, rotate a credential, edit an environment file, or connect to MT5.

### 5.1 Local demo-execution boundary

The user authorized this boundary on 2026-12-26. Demo execution is an intended development capability for verification and backtesting. This section does not issue the K-AUTH-03 credential. No execution secret is stored in the research tree. `kaito_execution` does not read `MT5_MCP_TOKEN`.

| Rule | Record |
|---|---|
| Demo identity | A demo identity is the triple broker, server, and 12-hex account fingerprint. The shipped `DemoExecutionConfig` contains one verified triple: broker `Exness (KE) Limited`, server `ExnessKE-MT5Trial10`, fingerprint `78f17a97e099`. The raw login is not stored. `JustMarkets-Demo` has no exposed fingerprint and is not in the configuration. A missing or non-hex fingerprint fails closed. Server name alone does not authorize an account. An explicit empty identity set still fails closed with `demo_activation_pending`. |
| Live execution | Live and real account modes are rejected, including when the caller sets a generic execution flag. This version adds no live-enable switch. The demo path cannot authorize a live account. |
| Where the gate sits | The MCP server implementation was not in `kaito-toolkit` or `mt5-notion-journal`. The gate is `kaito_execution.DemoExecutionGateway.submit`. That is as close as the available source permits. This local gate is not an independent server-side deny. Separate read and demo-execution server credentials could not be configured. |
| Local scopes | `demo-execution` is the only mutation scope the gateway accepts. `market-data-read` is rejected. Market-data reads are not methods of this gateway. The scope split is local. It is not a second server credential. |
| Fresh account check | An execution-scoped request reads account metadata before a mutation is dispatched. A failed read, a missing mode, a missing broker, a missing server, a missing fingerprint, freshness that is not true, a mode other than `demo`, an empty identity set, or a triple that is not in the configured set fails closed. Unconfirmed mode aliases are not treated as demo. The audit stores a hash of a complete triple, never a raw login. |
| Single route | `order`, `modify`, `cancel`, and `close` are arguments of `submit`. The package exports no separate mutation function. |
| K-FAIL-01 | `order` and `modify` return `stop_anchor_unresolved` and do not call a transport. `submit` does not accept a sweep, a price, or a size. `evaluate_protective_stop` is the risk quote. It requires one fresh unambiguous sweep, the FVG midpoint, the matching stop side, positive distances inside the 10, 5, and 15 caps, and a caller-supplied pip size. A passing quote returns the 1:3 target and does not authorize an order or a position size. |
| Legacy plan route | After the legacy order-block stage, `fractal_descend` returns `valid=False` and `trade_plan=None`. It does not call `build_trade_plan` or `compute_structural_sl`. `trade_math.build_trade_plan` returns a non-executable plan: `valid=False`, `stop_loss=None`, `take_profit=None`, and reason `legacy_plan_quarantined`. `ict_engine.compute_structural_sl` raises `LegacyStopQuarantined` and does not return a price. Alerts and charts display stop and target prices only when the signal is valid and the plan is valid. The old helpers used an order-block pad or a nearby swing plus a fixed price distance. That is not K-ANCHOR-01. Changing their arithmetic would replace scanner detection semantics, so the executable route is closed instead. This quarantine does not implement Tier 0 detection. The current scanner does not confirm displacement or FVG entry. |
| Transport | The default reader and the default transport perform no network I/O. A cancel or close that passes the local checks still receives `execution_transport_unavailable` until a transport is supplied by a later approved change. This version does not connect to MT5 and does not send an order. |
| Disabled script | The standalone close file named above is not a second route into this gateway. |

## 6. What this version explicitly does not do

- It records the `K-CAUSAL-01` replay rule and does not implement strategy detection or replay. Historical Stage 2A added candle-contract tests under `tests/baseline` and did not change the legacy scanner. Those tests do not enforce the strategy IDs in this document. Version `1.1.1` added no tests. Version `1.1.2` adds `tests/execution` for the local demo gateway. Those tests use fakes. They do not enforce the strategy IDs in this document and they do not connect to MT5. Version `1.1.7` changes only this file and `strategy/TRACEABILITY.md`.
- Historical versions through `1.1.5` did not change the legacy scanner's signals or alerts. Version `1.1.6` quarantines the executable plan route only. After the legacy order-block stage, `fractal_descend` returns an invalid signal and no `TradePlan`. `compute_structural_sl` raises `LegacyStopQuarantined`. `build_trade_plan` returns a non-executable quarantined plan. Alerts and charts gate plan display. The current scanner still does not implement liquidity sweep, then displacement, then fair value gap, then entry at the FVG 50% level, and it does not confirm displacement or FVG entry.
- Legacy implementation fact: `main.py` currently calls TwelveData. This path is not approved and must not be used as Kaito's market-data source. The sole approved source/direction is MT5 MCP. The current MT5 MCP implementation and availability must be independently verified; this specification does not claim integration is complete.
- It does not declare one-minute history, five-minute history, tick history, spread units, or slippage as available in the repository. Those samples are not verified. The decision label M1 in K-FVG-01 is not a statement about one-minute bars. `K-CAUSAL-01` separately counts underlying one-minute bars for continuity. That count does not claim a verified history sample exists.
- It does not authorize an Expert Advisor or a live order. Version `1.1.2` records the local demo-execution gateway in section 5.1. Version `1.1.3` pins the verified Exness demo triple and leaves JustMarkets unauthorized. That record does not send a demo order. Live execution stays unreachable through the demo path.
- It does not fill the reserved Kaito Toolkit page in the journal. That page remains `INTEGRATION RESERVED` at `account_dashboard.py` lines 2527–2538.

## 7. Approval record

| Version | Decision | Result |
|---|---|---|
| `1.0.0-m1` | User approved Milestone 1 after the execution-isolation correction and the separate stop/buffer correction. | This document and `strategy/TRACEABILITY.md` are created. No other repository behavior is changed. |
| `1.1.0` | User required the omitted 2026-11-25 decisions to be reconciled. The instruction is the decision matrix for this amendment. | Documentation only. Section 3.6 and section 4 record the recovered rules and the unrecovered wording. No Python, Pine, configuration, test, journal, credential, or permission file is changed. Stage 2B is not started. |
| `1.1.1` | User confirmed the approved market-data direction is MT5 MCP only. TwelveData is not approved. | Documentation only. Section 3.7 and section 6. No claim that an MCP read path or a history sample exists in the repositories. No other files are changed. Stage 2B is not started. |
| `1.1.2` | User authorized a controlled demo-execution boundary. Live execution stays disabled. | Local gateway `kaito_execution` and focused fakes under `tests/execution`. Shipped demo identities are empty, so account activation remains pending. K-AUTH-03 is not issued. No live-enable switch. The standalone close script's direct invocation is disabled. No MT5 connection and no order are made by this version. Strategy rules are unchanged. Stage 2B is not started. |
| `1.1.3` | User supplied a verified Exness demo read and required broker, server, and fingerprint together. | The shipped identity set is that one Exness triple. JustMarkets stays out because its fingerprint was not exposed. K-RISK-REL is unchanged. No execution transport is connected. Strategy rules are unchanged. Stage 2B is not started. |
| `1.1.4` | A prior instruction recorded K-RISK-REL as a 25-pip total. | Withdrawn by version `1.1.5`. That reading added a 15-pip buffer to the 10-pip structural distance. It is not the current rule. |
| `1.1.5` | User corrected K-RISK-REL. The maximum total stop-loss distance from entry is 15 pips. That total includes a buffer of at most 5 pips beyond structural invalidation. Structural distance is at most 10 pips. | A total of 25 pips is not permitted. This row is the cap record. Version `1.1.6` names the anchor. No execution transport is connected. Stage 2B is not started. JustMarkets stays out. |
| `1.1.6` | User named the structural stop anchor. | Buy anchor is the originating sell-side sweep low, with the stop below it. Sell anchor is the originating buy-side sweep high, with the stop above it. Entry stays the FVG 50% level. The 10, 5, and 15 caps stay maxima. Legacy plan routes are quarantined. The scanner does not implement the Tier 0 entry sequence. No execution transport is connected. Stage 2B is not started. JustMarkets stays out. |
| `1.1.7` | The owner log dated 2026-11-28/29 was supplied as already approved. The same decisions are not asked again. | Documentation only. `U-TF-SEQ` and the eligible pool families are restored. `K-POOL-01`, `K-ENTRY-03`, `K-ENTRY-04`, `K-CAUSAL-01`, and `K-RAID-01` record the recovered rules. Section 3.8 keeps the CISD Setup Linker and M3 refinement as subordinate history. `X-CISD` stays non-baseline. The section 2 sequence is unchanged. No code, test, config, broker, or execution path is changed. |

Provenance for `1.1.0`. On 2026-12-26 the canonical files, both repositories, the journal docs, the Nanobot Kaito notes, and the downloaded Kaito briefs were searched for `KT-009`, `KT-010`, `KT-013`, `KT-014`, `KT-015`, `KT-011`, and `FVG_REBALANCE`. No decision register containing those IDs was found. The amendment uses the user's authorized matrix. It does not treat `ict_engine.py` as the source of these rules.

Provenance for `1.1.1`. The user stated that the approved data-source direction is MT5 MCP only, and that TwelveData is not that source. Repository evidence used for the non-implementation statement: `main.py` lines 19 and 38 still call `fetch_full_dataset`; `data_fetch.py` defines `TwelveDataClient`; no MCP client string was found in `kaito-toolkit` Python or in `mt5-notion-journal` `src`; `kaito_baseline.coverage.inspect_repository` sets `live_history` to `not_measured`. This amendment did not contact a server.

Provenance for `1.1.2`. The user authorized a controlled demo-execution boundary and corrected the policy that demo execution is an intended development capability. The same inspection found no MCP server implementation in either repository and no demo-account registry in toolkit source. The gateway therefore shipped with an empty identity set and a transport that does not perform network I/O. K-FAIL-01 and K-RISK-REL are unchanged. This version does not fill an unresolved strategy decision.

Provenance for `1.1.3`. A later read-only account check verified the Exness demo triple recorded in section 5.1. The same check reported JustMarkets demo without a login fingerprint. The shipped identity set is only the Exness triple. The default transport still performs no network I/O.

Provenance for `1.1.4`. That version recorded a 25-pip total. Version `1.1.5` withdraws it. The `1.1.4` sentence is not the current risk rule.

Provenance for `1.1.5`. The user corrected K-RISK-REL. The maximum total stop-loss distance from entry is 15 pips. That total includes a buffer of at most 5 pips beyond the structural invalidation level. The structural distance is at most 10 pips. Version `1.1.6` names the anchor that this paragraph left open.

Provenance for `1.1.6`. The user named the buy and sell sweep extremes as the structural stop anchor and kept the FVG 50% entry. The repository has no canonical pip size, so a priced quote fails closed unless the caller supplies one. The plan-authorization tail is quarantined: after the legacy order-block stage, `fractal_descend` returns an invalid signal and no `TradePlan`; `compute_structural_sl` raises `LegacyStopQuarantined`; `build_trade_plan` returns a non-executable quarantined plan; alerts and charts gate plan display. A later documentation correction removed the numeric `0.0004` pad from `config.example.json` and left `sl_buffer_pips` null with status `legacy_non_authoritative_quarantined`. That null is not a pip count. This record does not connect an execution transport. It does not add JustMarkets. It does not change sweep, displacement, or FVG detection. The current scanner does not implement the Tier 0 entry sequence and does not confirm displacement or FVG entry. The `1.1.6` sentence that `U-TF-SEQ` had no recovered wording is the repository-search result. Version `1.1.7` supersedes that sentence.

Provenance for `1.1.7`. The supplied owner log dated 2026-11-28 and 2026-11-29 is recorded here because strategy decision-making for those items was already complete. This version restores `U-TF-SEQ`, the pool families, `K-POOL-01` age and raid-through rules, fair-value-gap discovery, the wick-to-wick 50% entry, Ask and Bid fill eligibility, and the `K-CAUSAL-01` continuity and replay rule. Section 3.8 keeps the CISD linker and M3 refinement as subordinate history. The 2026-12-26 entry sequence remains sweep, then displacement, then fair value gap, then the 50% level. The 70% body and 1.5× prior Wilder ATR(14) figures stay provisional. This version does not implement detection, does not connect to MT5, and does not issue K-AUTH-03.

A later change to Tier 0 behavior, to `U-LONDON`, to `U-ROLLOVER`, to `U-DXY`, or to any further credential authority requires a new user approval and a new version of this document. Agents and backtests cannot write that version. `U-TIER-ENUM`, `U-M1-TRANSITION`, `U-COLDSTART`, `U-KT014`, and `U-SMT-TEST` stay open because the supplied log did not contain their missing text. `U-TF-SEQ` is no longer in that open list. Version `1.1.7` does not issue K-AUTH-03 and it does not enable live execution.

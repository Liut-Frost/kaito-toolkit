# MODEL SPECIFICATION v3 - REVISION 3

## Kaito ICT Trading Model and Deterministic Structure Engine

**Status:** KAITO-APPROVED SPECIFICATION BASELINE; 2026-11-24 SUPPLEMENTAL DECISIONS INCORPORATED — HERMES REVIEW OF SUPPLEMENTAL AMENDMENTS PENDING
**Supersedes:** MODEL_SPEC v2 as the approved specification baseline; historical v2 remains preserved and unchanged
**Historical reference:** MODEL_SPEC v2 must remain preserved and unchanged
**Base text:** Complete Revision 2 text supplied by Kaito on 2026-11-23, preserved below as the historical body
**Implementation status:** NOT AUTHORIZED

---

## Document Authority and Reading Rules

This specification defines two separate layers:

1. **Trading Strategy:** The rules governing bias, POI selection, entry conditions, risk, and trade management.
2. **Deterministic Structure Engine:** A causal event-and-state provider responsible for identifying market structure, swings, liquidity, displacement, and PD-array interactions.

The structure engine must not make trading-strategy decisions. Strategy changes must not silently alter structural definitions or state invariants.

### Provenance labels

Every architectural requirement uses one of these labels:

- **[CANONICAL ICT]** — a structural or conceptual definition originating from ICT methodology.
- **[KAITO ENGINEERING CONTRACT]** — an explicit Kaito-approved implementation, causality, or state-management rule.
- **[PROVISIONAL / PENDING]** — a proposal, unconfirmed interpretation, or unresolved decision.

Where a requirement combines sources, each individual rule must carry its own provenance.

### Authority

- Kaito's explicitly approved trading rules are authoritative.
- This specification records those rules and their implementation contracts.
- Existing code is evidence of current implementation, not automatic authority over the intended model.
- No contributor may silently resolve a pending decision.
- Hermes is an independent reviewer and challenger, not an authority to change Kaito's rules.

---

# 1. Scope, Data and System Boundaries

## 1.1 Instruments

- Primary instrument: EURUSD (`EURUSDm`).
- GBPUSD (`GBPUSDm`) is a later extension.
- DXY (`DXYm`) is used for SMT context.
- Data source: Exness MT5.

**[KAITO ENGINEERING CONTRACT]** MT5 is the intended market-data source. Do not assume TwelveData remains part of the target architecture.

## 1.2 Timeframes

Existing strategy documentation identifies:

- Daily and H4: higher-timeframe context and POIs.
- M15: setup identification.
- M5 and M3: lower-timeframe entry execution.

**[PROVISIONAL / PENDING]** Exact permitted entry timeframes and any timeframe-specific variations require final strategy confirmation.

## 1.3 Time handling

**[KAITO ENGINEERING CONTRACT]**

- Convert broker timestamps to UTC.
- Convert UTC to `America/New_York` wherever New York time is required.
- Never use a fixed UTC offset for New York time.
- The trading day begins at 00:00 New York local time.
- Higher-timeframe candles are usable only after they have closed.

**[PROVISIONAL / PENDING]** Exness server-time offset and daylight-saving behaviour must be measured and verified before time-sensitive strategy rules are implemented.

## 1.4 Architecture boundary

The structure engine provides:

- Confirmed swings and structural classifications.
- Internal and external structure events.
- Liquidity pools and sweep events.
- Displacement-leg information.
- HTF PD-array interaction information.
- Active dealing-range information.
- Causal timestamps and event metadata.

The strategy layer consumes these outputs to determine bias, POI relevance, entries, stops, targets, and trade eligibility.

The structure engine must not independently authorize trades.

---

# 2. Trading Strategy

This section defines trading decisions. It must consume structure-engine outputs rather than redefine their underlying structural logic.

## 2.1 Directional bias

**[CONFIRMED — EXISTING STRATEGY]**

- Bias is bullish or bearish.
- Bias remains in place until a qualifying reversal changes it.
- A bias flip is based on a closed H4 candle taking out the relevant previous swing point.
- Wick-only breaks do not qualify as body-close breaks.

**[PROVISIONAL / PENDING]**

- Exact H4 swing definition and parameters.
- Initial bias at the beginning of a backtest.
- Whether the structure engine's external MSS event is the sole bias-flip authority or whether the strategy retains an additional H4-specific confirmation.

## 2.2 Daily POI selection

**[CONFIRMED — EXISTING STRATEGY]**

At the beginning of the New York trading day:

- Identify bias-aligned Daily PD arrays and liquidity.
- Bearish bias: consider buy-side liquidity above price and bearish Daily FVGs.
- Bullish bias: consider sell-side liquidity below price and bullish Daily FVGs.
- All qualifying liquidity may count; the nearest has priority.

Candidate liquidity includes previous-day and previous-week highs/lows, equal highs/lows, and Daily/H4 swing points.

**[PROVISIONAL / PENDING]** Exact inclusion and ranking rules for session highs/lows and other liquidity categories require confirmation.

## 2.3 POI reachability

The existing strategy describes reachability as contextual rather than a fixed pip distance.

Potential inputs:

- Remaining session time.
- Average Daily Range.
- Range already travelled during the current New York day.
- Immediate opposing structure or PD arrays.

**[PROVISIONAL / PENDING]** ADR period, reachability formula, time thresholds, and the precise meaning of immediate opposing structure remain unresolved.

## 2.4 H4 POI selection

**[CONFIRMED — EXISTING STRATEGY]**

- Search for bias-aligned liquidity or an H4 FVG.
- When price reaches an H4 FVG, inspect the lower timeframe for the entry model.
- A close beyond the FVG's 50% level may invalidate the zone.

**[PROVISIONAL / PENDING]** The timeframe whose close invalidates an H4 zone and whether an H4 POI must be inside the Daily POI remain unresolved.

## 2.5 Entry model

**[CONFIRMED — EXISTING STRATEGY]**

After price reaches the selected POI, the intended sequence is:

1. Liquidity sweep in the relevant setup context.
2. Displacement in the intended trade direction.
3. FVG created by that displacement.
4. Entry when price retraces to the FVG.

The FVG edge is an acceptable entry; the 50% level is preferred.

**Important separation:** The entry model's sweep → displacement → FVG → FVG tap sequence is not the definition of MSS. An MSS event must not be made dependent on an FVG merely because the entry model uses one.

**[PROVISIONAL / PENDING]** Exact entry variant, cancellation conditions, displacement thresholds, and any additional filters remain subject to confirmation.

## 2.6 Risk, stops and targets

Existing strategy rules:

- Minimum reward-to-risk: 1:3.
- Stop placement: beyond the extreme of the move responsible for displacement.
- The existing strategy describes a usual stop distance of no more than 10 pips.
- Risk and trade limits must be configurable.

**[PROVISIONAL / PENDING]**

- Whether stops exceeding 10 pips cause a skipped trade or are capped.
- Stop buffer.
- Whether the sweep wick is always included in the displacement-origin extreme.
- Whether a target below 1:3 causes a skipped trade or a fixed 1:3 target.
- Partials, break-even, and trailing rules.
- Maximum daily loss and spread assumptions.
- Final daily trade limit and session-counter implementation.

The strategy layer owns these decisions. The structure engine must not impose trade-management rules.

---

# 3. Swing Model and External/Internal Structure

## 3.1 Causal Swing Data Model

**[KAITO ENGINEERING CONTRACT]**

Every confirmed swing must distinguish:

- `pivot_index`: candle where the swing geometrically occurred.
- `pivot_time`: timestamp of that candle.
- `confirmed_index`: candle index at which the swing became knowable.
- `confirmed_time`: timestamp at which confirmation occurred.
- `price`: structural price.
- `kind`: high or low.

The pivot timestamp describes where the swing happened. The confirmation timestamp describes when the system was allowed to know it existed.

These timestamps must never be conflated.

A downstream consumer must not use a swing before its `confirmed_index`.

## 3.2 Swing confirmation

**[CANONICAL ICT]** Swing geometry is determined from price action and the relevant neighbouring candles.

**[KAITO ENGINEERING CONTRACT]**

- A swing may only enter confirmed structural state after its confirming candle closes.
- All state promotions and boundary updates must be confirmation-gated.
- Historical processing must not make a swing available earlier than its actual confirmation time.

## 3.3 Equal-high/equal-low plateaus

**[KAITO ENGINEERING CONTRACT]**

- Contiguous equal-price highs or lows represent one structural pivot.
- The first-touch candle remains the canonical swing anchor.
- BOS, MSS, and liquidity-sweep comparisons use `swing.price`.
- A consumer requiring the final departure timestamp must independently scan forward from the first anchor to the last equal-price candle.
- The canonical swing anchor must not be mutated for that purpose.
- Non-contiguous equal-level clustering is a separate operation and requires valid intervening retracement.

## 3.4 Structural hierarchy

**[CANONICAL ICT]**

- STH/STL: short-term highs/lows formed by three-candle pivots; wicks count.
- ITH/ITL: intermediate highs/lows qualifying through the relevant nesting or imbalance-rebalance rules.
- LTH/LTL: long-term highs/lows qualified by the appropriate intermediate structures flanking them.

**[KAITO ENGINEERING CONTRACT]**

- `ext_high` and `ext_low` may only reference qualified LTH/LTL structures.
- Ordinary STH/STL or unqualified internal swings must never be used as fallback external boundaries.
- If qualified LTH/LTL boundaries do not yet exist, external boundaries remain `None`.
- Cold-start state must not be fabricated from ordinary internal swings.

## 3.5 Internal structure

Internal structure is tracked independently from external structure.

An internal countertrend break that does not break an external boundary remains an internal structural event.

Internal swings must not automatically become external boundaries merely because an external pointer is missing.

## 3.6 Structural event semantics

**[CANONICAL ICT]** BOS, MSS, and liquidity sweeps represent distinct market-structure concepts and must not be treated as interchangeable labels.

**[KAITO ENGINEERING CONTRACT]**

- A body close beyond a structural boundary is a structural break.
- A wick through a level without the required close is a liquidity event, not a BOS.
- A same-direction impulse breaking both external and internal structure emits one external event; external subsumes internal.
- An internal break followed by a later external break produces two distinct events.

---

# 4. Structure State Transitions and MSS

## 4.1 External break state transitions

**[KAITO ENGINEERING CONTRACT]**

On every external break:

1. Clear both internal pointers.
2. Clear the broken external terminus.
3. At the break, establish/update the new opposite external boundary from the eligible, already-confirmed LTH/LTL swing within the transition range, using the confirmation-time constraint in R3 §1.2 and C1. Do not defer initial boundary establishment until a post-break swing is newly confirmed.
4. Apply the LTH/LTL-only boundary-selection and qualification rules in R3 §1.2 and C1; apply the equal-price geometric-anchor tie-break in R3 §1.11 C2. No separate or undefined “approved range-extreme rule” applies.
5. Rebuild fresh internal structure strictly inside the new dealing range.

Do not blindly promote a retained internal pointer.

**[SUPERSEDED BY R3 §1.2 & C1 — STRICT LTH/LTL EXCLUSIVITY]** The following historical wording is retained for traceability only and is not operative. The controlling rule is R3 §1.2 together with C1: external boundaries may reference only qualified, unbroken LTH/LTL swings.

For a bullish external-high break:

- The new external low is the lowest qualifying swing low formed between the previous external high and the newly broken external high.
- The new external high is established from the post-displacement structure after the move stalls and pulls back.
- An existing internal pointer may be promoted only if it is the actual qualifying extreme pullback low.

The bearish case is mirrored.

## 4.2 MSS definition

**[CANONICAL ICT]**

MSS requires a structural break supported by strong displacement/momentum in the reversal direction.

**[KAITO ENGINEERING CONTRACT — Kaito-approved operational definition]**

A qualifying reversal catalyst may be either:

1. An opposing liquidity sweep/stop run; OR
2. Interaction with a valid, unmitigated HTF PD array followed by rejection.

Either catalyst can qualify independently. Both provide stronger confluence.

An FVG is not mandatory for MSS classification.

The entry model may still require a displacement-created FVG for entry.

## 4.3 MSS precondition reference

**[KAITO ENGINEERING CONTRACT]**

The MSS precondition must receive the opposing liquidity-sweep reference, not the broken external swing.

- Bullish MSS checks the relevant swept low.
- Bearish MSS checks the relevant swept high.

The broken external swing and the opposing reversal catalyst are separate references.

## 4.4 MSS catalyst search

**[KAITO ENGINEERING CONTRACT]**

**Structural-origin rule (controlling definition: R3 §1.3 / C3):** `structural_origin` is the `pivot_index` of the opposing structural price extreme selected across the inclusive interval `[broken_swing.pivot_index, mss_break_index]`. Any confirmed tier is eligible, provided `swing.confirmed_index <= mss_break_index`. External-boundary ownership remains separately restricted to qualified, unbroken LTH/LTL under C1.

Search backwards from `mss_break_index` toward the reversal-leg extreme.

The search is bounded by:

- The opposing structural pivot that initiated the prior leg (`structural_origin`).
- `max_catalyst_lookback`.

Formula:

`search_start = max(0, mss_break_index - max_catalyst_lookback, structural_origin)`

Default:

`max_catalyst_lookback = 20`

The parameter is configurable and must be validated as an integer greater than or equal to 1.

Select the most recent qualifying catalyst within the bounded window.

A liquidity pool is eligible only when:

`pool.confirmed_index <= sweep_index`

Valid HTF PD-array catalyst categories include FVG, Order Block, Breaker Block, and Mitigation Block, subject to validity, mitigation, interaction, and rejection requirements.

## 4.5 BOS and trend-state consistency

**[RESOLVED BY R3 §1.4 — EXTERNAL TREND-STATE CLASSIFICATION TABLE]**

**[KAITO ENGINEERING CONTRACT]**

BOS classification and external trend-state transitions must follow one consistent rule.

The same BOS label must not produce contradictory trend-state effects depending on whether an FVG happens to exist.

The final transition semantics must be explicit and testable.

**[PROVISIONAL / PENDING]** Any additional strategy-level bias weighting or confirmation beyond the structure-engine event remains a Section 2 decision.

---

# 5. Displacement and Reversal Qualification

## 5.1 Displacement concept

**[CANONICAL ICT]**

Displacement is a forceful directional price move demonstrating momentum and capable of breaking relevant structure.

## 5.2 MSS displacement requirement

**[KAITO ENGINEERING CONTRACT]**

MSS requires strong displacement/momentum.

An FVG is not a mandatory classification gate for MSS.

Displacement qualification and FVG detection must therefore be separate concepts:

- Displacement quality evaluates the strength of the move.
- FVG detection identifies a particular three-candle imbalance.
- Entry strategy may require an FVG even when MSS classification does not.

## 5.3 Provisional thresholds and qualification architecture

**[KAITO ENGINEERING CONTRACT — Kaito-approved architecture; numerical criteria provisional]**

The approved architecture has two independent displacement qualification paths:

1. Single-candle displacement: evaluate one completed candle against the single-candle criteria.
2. Multi-candle displacement leg: evaluate a separately defined completed directional leg against its own aggregate criteria; no individual candle must qualify.

The two paths must be independently specified and must not bleed into one another. Either path may qualify the movement if its own criteria pass. Failure of one path does not invalidate a pass by the other. Both paths must not double-count the same movement as two displacement events.

The 70% body threshold and 1.5 × ATR(14) range threshold remain provisional, not mandatory. Multi-candle leg start, end, direction, and measurement criteria also remain provisional. FVG is not a mandatory MSS displacement-classification condition. Until the numerical and leg-measurement contracts are approved, return `DisplacementStatus.UNAVAILABLE_PENDING` and fail closed.

The complete controlling timeframe, ATR, and qualification contract is R3 §1.12.6.

## 5.4 ATR safety and causal benchmark

**[KAITO ENGINEERING CONTRACT]**

Use Wilder ATR(14) from the same timeframe as the displacement evaluation candle. For evaluation candle `i`, use the ATR value available immediately before candle `i` begins; candle `i` must not contribute to its own ATR benchmark.

Initialize Wilder ATR with the simple average of the first 14 valid true-range observations; apply Wilder smoothing thereafter. ATR is unavailable until those 14 valid observations have completed. While unavailable, invalid, zero, or non-finite, displacement classification fails closed and cannot qualify as strong displacement.

No division by zero, infinite quality ratio, or fallback benchmark is permitted. See R3 §1.12.6 for the complete controlling contract.

---

# 6. Liquidity Pools and Sweeps

## 6.1 Liquidity sources

**[CANONICAL ICT]**

Potential liquidity sources include swing highs/lows, equal highs/lows, previous-day/week levels, and relevant session highs/lows.

The strategy layer decides which categories are relevant to a particular setup.

## 6.2 Pool confirmation

**[KAITO ENGINEERING CONTRACT]**

A candidate pool may only be used after it has been confirmed.

For a sweep at `sweep_index`:

`pool.confirmed_index <= sweep_index`

A pool confirmed after the sweep cannot retrospectively qualify that sweep.

## 6.3 Sweep rejection window

**[KAITO ENGINEERING CONTRACT]**

A sweep requires a complete two-candle forward rejection window. The exact OHLC qualification is:

**Bearish sweep of buy-side liquidity:**
1. `high[sweep_index] > pool.price`.
2. `close[sweep_index] <= pool.price`.
3. `close[sweep_index + 1] <= pool.price` and `close[sweep_index + 2] <= pool.price`.
4. At least one of `close[sweep_index + 1]` or `close[sweep_index + 2]` is strictly below `pool.price`.
5. The sweep is confirmed at `confirmed_index = sweep_index + 2`, and only when `sweep_index + 2 <= decision_index`.

**Bullish sweep of sell-side liquidity:** exact mirror:
1. `low[sweep_index] < pool.price`.
2. `close[sweep_index] >= pool.price`.
3. `close[sweep_index + 1] >= pool.price` and `close[sweep_index + 2] >= pool.price`.
4. At least one of `close[sweep_index + 1]` or `close[sweep_index + 2]` is strictly above `pool.price`.
5. The sweep is confirmed at `confirmed_index = sweep_index + 2`, and only when `sweep_index + 2 <= decision_index`.

This qualifies the liquidity raid and rejection relative to `pool.price`; it is distinct from the HTF PD-array interaction/rejection formula in §7.2. A LiquiditySweep event does not by itself classify MSS.

The event is not eligible until the complete two-candle forward window has closed:

`sweep_index + 2 <= decision_index`

## 6.4 Decision-index causality

**[KAITO ENGINEERING CONTRACT]**

All sweep queries must be parameterized by `decision_index`, never implicitly by the final candle in the supplied dataset.

Default:

`max_sweep_age = 20`

Validate as an integer greater than or equal to 2.

Effective candidate window:

`[max(0, decision_index - max_sweep_age), decision_index - 2]`

Within that window, select the most recent qualifying confirmed sweep.

The core detector selects the most recent qualifying event. Confluence and strength scoring belong in a separate downstream layer.

## 6.5 Previously consumed liquidity

**[KAITO ENGINEERING CONTRACT — controlling rule in R3 §1.12.2]**

A prior wick touch consumes the original pool. For each intermediate candle `k` satisfying `pool.confirmed_index < k < sweep_index`:

- Buy-side pool is consumed when `high[k] >= pool.price`.
- Sell-side pool is consumed when `low[k] <= pool.price`.

Exact-to-the-pip equality counts as consumption. The original pool is permanently marked consumed. The intermediate candle does not automatically become a replacement pool; it must independently qualify under §3.2 and §3.3 and have its own confirmation index before it can become eligible.

---

# 7. HTF PD Arrays and Active Dealing Range

## 7.1 PD-array categories

**[CANONICAL ICT]**

Relevant PD-array categories include:

- Fair Value Gap.
- Order Block.
- Breaker Block.
- Mitigation Block.

**[KAITO ENGINEERING CONTRACT]**

The structure engine must represent the required categories distinctly and expose their validity and interaction state.

Do not treat an FVG-only matrix as complete coverage of all approved catalyst categories.

## 7.2 HTF interaction and rejection

**[KAITO ENGINEERING CONTRACT]**

Spatial overlap alone does not prove a historical tap and rejection.

HTF validation must distinguish:

- Spatial overlap/proximity.
- Actual historical interaction.
- Whether the array remains valid and unmitigated.
- Whether the interaction produced the required rejection.

A valid HTF catalyst must be causally available at the relevant decision time.

## 7.3 Active Premium/Discount dealing range

**[KAITO ENGINEERING CONTRACT — KT-014]**

The active dealing range is derived from the latest eligible energetic displacement leg.

The selected leg must be chronologically latest across bullish and bearish legs.

Do not append all bullish legs followed by all bearish legs and assume the final list element is chronologically latest.

The active dealing range supplies the high/low used for Premium/Discount measurement.

## 7.4 Separation from external structure

**[KAITO ENGINEERING CONTRACT]**

The active dealing range and external structure boundaries are separate data products.

- Dealing range: latest eligible energetic displacement leg.
- External structure: qualified LTH/LTL boundaries only.

Do not substitute `ext_high` or `ext_low` for dealing-range extremes.

Do not use raw displacement-leg extremes as external structural boundaries.

PD measurement may use appropriately qualified STH/STL or ITH/ITL endpoints without waiting for LTH/LTL qualification.

## 7.5 FVG rebalance promotion

**[CANONICAL ICT]** FVG rebalance is a valid structural concept.

**[KAITO ENGINEERING CONTRACT — approved operationalization]**

- Any valid overlap/touch/fill can qualify; CE is not required.
- Evaluate only candles where `t > fvg.end_index`.
- Overlap condition: `low[t] <= fvg.high AND high[t] >= fvg.low`.
- Every active FVG has an independent `rebalance_consumed = False` structural token.
- The first qualifying overlap consumes the token permanently. `rebalance_consumed` is write-once (`False` to `True`) and can never be reset; a consumed FVG can never trigger a later FVG_REBALANCE promotion, regardless of whether consumption resulted from a distal-edge breach or a proximal/interior overlap.

If the overlap candle closes beyond the distal edge:

- Bearish FVG: close above `fvg.high`.
- Bullish FVG: close below `fvg.low`.

Then consume the token, clear any pending catalyst, and do not promote from that interaction. A later distal breach while a catalyst is pending clears the catalyst but does not restore the permanently consumed token.

If the overlap candle closes inside the FVG or on its proximal side:

- Consume the token.
- Bind the FVG as a pending catalyst.

If a later candle breaches the distal edge before pivot confirmation, clear the pending catalyst.

Otherwise, a confirmed rejection pivot must trigger an attempt to promote to ITH/ITL, subject to the H2 tier-specific write-once guard, with:

`qualification_source = "FVG_REBALANCE"`

Geometric promotion remains independently available.

Structural rebalance consumption is separate from entry/PD-array mitigation rules such as CE or 100% fill.

## 7.6 Typed HTF PD-array provider and active-path integration

**[KAITO ENGINEERING CONTRACT — design resolved by Kaito; implementation pending]**

A unified typed `HTFPDArrayProvider` covering FVG, OrderBlock, BreakerBlock, and MitigationBlock is the sole active source of truth for:

- MSS catalyst queries (§4.4).
- Strategy POI consumption (§2.2 and §2.4).

The legacy standalone PD matrix is retired/bypassed from active execution paths, subject to controlled audit and migration. There is no silent fallback to the legacy matrix when the typed provider returns empty.

During a separately authorized implementation pass, audit every legacy consumer, salvage reusable pure-math helpers where appropriate, preserve unrelated functionality, and redirect active consumers to the typed provider. KT-004 regression tests must verify that both MSS catalyst queries and strategy POI consumers observe consistent zone bounds, timestamps, and lifecycle state.

This is a design decision only; it does not authorize implementation.

---

# 8. Causality, Lookahead and Consumer Contracts

## 8.1 Universal causal rule

**[KAITO ENGINEERING CONTRACT]**

No event, swing, pool, PD-array interaction, or state transition may be used before it is knowable.

Every query must be evaluated against an explicit decision point.

The final candle in a dataset must never implicitly determine historical availability.

## 8.2 Confirmation-time filtering

Consumers must use `confirmed_index` wherever availability matters.

Filtering only on `pivot_index` is insufficient.

This applies to:

- External and internal structure state updates.
- Displacement-leg discovery.
- Liquidity-level selection.
- Structural stop eligibility.
- Equal-level trap filtering.
- Liquidity-sweep detection.
- SMT swing selection and comparison windows.
- LTH/LTL promotion and external boundary seeding.

Each consumer must be reviewed for whether it uses pivot time for geometry or confirmation time for causal availability.

## 8.3 Structural stop eligibility

**[KAITO ENGINEERING CONTRACT]**

A swing used for structural stop eligibility must satisfy:

`swing.confirmed_index <= ob.cisd_event.index`

The existing five-bar proximity window must be preserved, with the correct swing kind.

The proximity calculation and confirmation cutoff serve different purposes; neither replaces the other.

## 8.4 Equal-level trap causality

**[KAITO ENGINEERING CONTRACT]**

An OB trap check may only use swings confirmed by the OB's confirming event.

A swing whose pivot occurred earlier but whose confirmation occurred later is not eligible.

## 8.5 SMT causality

**[KAITO ENGINEERING CONTRACT]**

SMT comparisons must not use swings before their confirmation time.

The distinction between a swing's geometric pivot and its confirmation event must be preserved in both the comparison window and the reference instrument's data.

**[PROVISIONAL / PENDING]** Exact SMT window semantics require final code/spec reconciliation.

## 8.6 Test requirement

**[KAITO ENGINEERING CONTRACT]**

Structure, MSS, state transitions, causality, and lookahead rules require direct tests.

Unrelated MT5 or Gate B tests do not establish structure-engine coverage.

---

# 9. Configuration and Validation

## 9.1 Independent configuration

**[KAITO ENGINEERING CONTRACT]**

The following parameters are independent:

- `max_catalyst_lookback`, default 20.
- `max_sweep_age`, default 20.

They must not share a setting merely because their defaults are equal.

## 9.2 Validation

- `max_catalyst_lookback`: integer >= 1.
- `max_sweep_age`: integer >= 2.

Invalid configuration must be rejected during initialization, not silently corrected during event detection.

## 9.3 Configuration ownership

Strategy parameters belong to the strategy layer.

Structural parameters belong to the structure engine.

A strategy change must not silently alter the causal contract of the structure engine.

---

# 10. Acceptance Criteria and Traceability

The following register preserves the frozen audit IDs. Classification and issue identity must not be silently changed.

| ID | Frozen classification | Acceptance requirement |
| --- | --- | --- |
| KT-001 | Confirmed defect | MSS receives the correct opposing sweep reference. |
| KT-002 | Specification resolved; implementation pending | Catalyst search follows the approved reversal-origin bounds and configurable lookback. |
| KT-003 | Confirmed limitation | HTF validation distinguishes historical interaction/rejection from spatial overlap. |
| KT-004 | Narrowed integration gap | Design resolved: the unified typed `HTFPDArrayProvider` is the sole active source for MSS catalyst queries and strategy POI consumption; legacy standalone PD matrix is retired/bypassed from active paths with no empty-provider fallback. Implementation migration and regression evidence remain pending; see R3 §1.12.5. |
| KT-005 | Narrowed integration gap | R3 §1.5 specifies `DisplacementStatus.UNAVAILABLE_PENDING` and fail-closed behavior until numeric thresholds are approved; numeric thresholds remain OPEN in §11.3. Implementation/integration evidence remains pending. |
| KT-006 | Confirmed test gap | Direct structure/MSS tests exist. |
| KT-007 | Confirmed code inconsistency | Specification semantics are resolved by R3 §1.4 (external trend-state classification table); implementation consistency and regression evidence remain pending. |
| KT-008 | Confirmed specification/implementation defect | MSS does not require an FVG; it requires structural break, strong displacement, and an approved catalyst. |
| KT-009 | Confirmed state-transition defects | External breaks reset and rebuild structure according to the approved transition contract. |
| KT-010 | Specification resolved; code compliant | First-touch plateau anchor remains canonical. |
| KT-011 | Confirmed lookahead defect | OB trap filtering uses swing confirmation time. |
| KT-012 | Confirmed standalone code defect; active integration unproven | Zero/invalid ATR cannot produce a false quality pass. |
| KT-013 | Confirmed causality/architecture defects | External hierarchy, FVG rebalance promotion, dual timestamps, and confirmation-gated consumers comply. |
| KT-014 | Confirmed defect | Active dealing range uses the chronologically latest eligible displacement leg. |
| KT-015 | Temporal defect confirmed; specification resolved | Sweep detection follows the approved decision-index, age, pool-confirmation, rejection, and prior-consumption contract. |

### Acceptance principles

1. Every confirmed defect must have a corresponding regression test.
2. Every resolved specification must be reflected in implementation.
3. No pending decision may be implemented by assumption.
4. A passing test must prove the intended invariant, not merely exercise the function.
5. Historical event availability must be reproducible without future data.
6. Strategy and structure-engine tests must remain separable.

---

# 11. Outstanding Decisions and Provisional Rules

This section is the authoritative list of unresolved strategy and implementation decisions. It must be updated rather than silently bypassed.

## 11.1 Strategy decisions inherited from v2

- Exact H4 swing definition and initial backtest bias.
- ADR period and reachability thresholds.
- Immediate opposing structure blocking rule.
- Daily/H4 POI containment requirement.
- Minimum FVG size and maximum age.
- Which timeframe close invalidates an HTF zone.
- H4 FVG 50% consequent-encroachment invalidation: whether it is mandatory and which closed timeframe controls it (Hermes L1; pending).
- POI waiting timeout.
- Exact sweep definition for the entry model.
- Final displacement thresholds.
- Entry cancellation conditions.
- Stop distance above 10 pips: skip or cap.
- Stop buffer and sweep-wick interpretation.
- Target handling when available liquidity offers less than 1:3.
- Partials, break-even, and trailing.
- Maximum daily loss and spread assumptions.
- Final trade counter and session limits.

## 11.2 Structure-engine decisions requiring final review

- Numeric displacement measurement contract under §11.3: timeframe-specific thresholds, single-candle measurement details, multi-candle leg definition/measurement, and formal ATR valid-observation/warm-up conventions.


Resolved by Kaito approval on 2026-11-24: C2 equal-price transition tie-break (R3 §1.11); Decisions 2–6 (R3 §1.12) covering prior-pool wick mitigation, SMT causality and one-to-one pairing, Breaker same-leg sweep linkage, KT-004 unified typed provider, and displacement timeframe/hybrid architecture/prior Wilder ATR.
- FVG_REBALANCE tier-promotion timestamp: RESOLVED by Kaito approval; see the controlling Hermes M1 contract in R3 §1.11 and the resolved-decision register in R3 §2.

## 11.3 Displacement measurement contract — architecture approved; numerical criteria provisional

**Approved disposition:** Option C. Numerical thresholds remain provisional and displacement qualification fails closed until a complete numeric measurement contract is approved. The 70% body threshold and 1.5 × ATR(14) threshold are proposals, not mandatory criteria. FVG is not an MSS displacement-classification requirement. An unavailable displacement result (`DisplacementStatus.UNAVAILABLE_PENDING`) cannot qualify as strong displacement; MSS must fail closed when strong displacement cannot be established.

**Timeframe dependency (6A — approved):** evaluate displacement and ATR on the same evaluation timeframe. Keep the structural-break timeframe separate. A lower-timeframe displacement does not automatically qualify a higher-timeframe structural break.

**Measurement unit (6B — approved hybrid architecture):** retain independent single-candle and multi-candle-leg qualification paths. A completed candle may qualify independently; a separately defined completed directional leg may qualify on aggregate even when no individual candle qualifies. One path failing does not invalidate the other. The paths must not double-count one movement or produce two displacement events for it. Leg start/end/direction/aggregate measurement criteria remain provisional and must be separately specified.

**ATR method (6C — approved prior Wilder ATR):** use Wilder ATR(14) from the evaluation timeframe, available immediately before evaluation candle `i` begins. Exclude candle `i` from its own benchmark. Initialize with the simple average of the first 14 valid true-range observations, then apply Wilder smoothing. ATR is unavailable until 14 valid true-range observations have completed. Unavailable, zero, non-finite, or otherwise invalid ATR fails closed.

**Still OPEN before numerical approval:** (1) exact timeframe-specific thresholds; (2) precise single-candle body/range measurements; (3) multi-candle leg start, end, direction, and aggregate measurement; (4) formal valid-true-range and ATR warm-up/availability conventions for finite data histories. Until these are resolved and Kaito approves the complete numerical contract, return `DisplacementStatus.UNAVAILABLE_PENDING` and do not pass MSS strong-displacement qualification.

The complete approved architecture is recorded in R3 §1.12.6.

---

# 12. Implementation and Repair Dependency Order

Implementation must follow dependency order. This sequence describes the proposed repair plan, not authorization to execute it.

## Step 1 — Causal Swing Data Model

Implement the approved dual-timestamp contract:

- `pivot_index`
- `pivot_time`
- `confirmed_index`
- `confirmed_time`

Establish confirmation-gated access and compatibility requirements for existing consumers.

**Dependencies:** Foundation for KT-002, KT-009, KT-011, KT-013, and KT-015.

## Step 2 — External/Internal Structure Hierarchy

Implement qualified STH/STL, ITH/ITL, LTH/LTL relationships and strict external-boundary ownership.

Preserve first-touch plateau anchors.

## Step 3 — External State Transitions

Implement external break resets, range-extreme boundary selection, and fresh internal-structure rebuilding.

## Step 4 — MSS Preconditions and Catalyst Search

Correct opposing sweep references, reversal-origin search bounds, catalyst selection, and HTF catalyst taxonomy.

## Step 5 — Displacement Qualification

Separate displacement quality from FVG detection. Resolve provisional thresholds and ATR safety.

## Step 6 — Liquidity Causality

Implement explicit decision-index queries, confirmed pool eligibility, rejection-window completion, age limits, and prior-consumption rules.

## Step 7 — HTF PD-Array Interaction

Implement historical interaction, validity, mitigation, rejection, and the approved FVG rebalance promotion contract.

## Step 8 — Downstream Consumer Corrections

Apply confirmation-time filtering to OB trap checks, structural stops, displacement legs, liquidity lookup, and SMT consumers.

## Step 9 — Dealing Range and Integration

Correct chronological displacement-leg selection and verify the active dealing range remains independent from LTH/LTL external boundaries.

## Step 10 — Tests and Acceptance Verification

Create direct structure-engine regression tests, causal edge-case tests, and integrated pipeline tests.

Verify all KT-001–KT-015 acceptance requirements.

No test execution is implied by this specification.

---

# Change Control and Approval

This document is a proposed v3 draft.

- MODEL_SPEC v2 remains preserved.
- The frozen KT-001–KT-015 audit register remains the official repair baseline.
- This draft does not authorize source edits, test edits, test execution, Git mutations, MT5 access, Gate B execution, or Stage 2.
- Outstanding decisions must be resolved before the implementation plan is finalized.
- Hermes must independently review this document for consistency, causality, omissions, and implementation ambiguity.
- Kaito retains final approval authority.

**Approval status: AWAITING KAITO REVIEW.**

---

# REVISION 3 - CONSOLIDATED NORMATIVE AMENDMENT LAYER

> **Revision 3 precedence and completeness:** This file is self-contained. It preserves the complete supplied Revision 2 body as the historical base, with the explicitly approved M1 and L1 updates reflected in their relevant clauses, then embeds the full consolidated amendment layer and the additional Kaito-approved Hermes review contracts below. The embedded normative amendments control wherever they replace or supplement the preserved base text. No external amendment file is required to interpret this specification. The historical base text is retained for traceability, not as authority where a later normative amendment conflicts.
# MODEL SPECIFICATION v3 — REVISION 3
## Consolidated approved amendments to Revision 2

**Status:** PROPOSED — REVIEW DRAFT  
**Revision:** 3  
**Base document:** MODEL_SPEC v3 — Revision 2 supplied by Kaito on 2026-11-23  
**Purpose:** Consolidate all subsequently approved structure-engine decisions.  
**Implementation status:** Not authorized.

> **Document handling:** This amendment layer is embedded in this complete standalone Revision 3. The preserved Revision 2 body remains for historical traceability; the normative amendments below control wherever they replace or supplement it. No separate amendment document is required. MODEL_SPEC v2 remains preserved and unchanged.

---

# R3 §1 — Approved decisions incorporated

## R3 §1.1 — §3.4 Geometric ITH/ITL and LTH/LTL qualification

### Geometric ITH (ITL mirrored)

Let S be the chronologically ordered list of confirmed STH pivots, sorted by pivot_index. A candidate C = S[k] may be promoted only when all conditions hold:

1. The immediately adjacent pivots exist: L = S[k-1] and R = S[k+1].
2. R.confirmed_index <= eval_index.
3. Strict inequality: L.price < C.price and R.price < C.price.
4. For every closed candle t in (C.pivot_index, R.confirmed_index], close[t] <= C.price.
5. The ITH write-once guard passes: C.confirmed_ith_index is None. An existing ITH qualification does not block a later independent LTH qualification.

On qualification:

- C.qualification_source = "geometric"
- C.confirmed_ith_index = R.confirmed_index

ITL is the exact mirror using confirmed STL pivots, with both neighbours strictly higher than C and close[t] >= C.price. The ITL write-once guard must also pass: C.confirmed_itl_index is None.

### Geometric LTH (LTL mirrored)

Apply the same immediately-adjacent rule to the chronologically ordered list I of confirmed ITH pivots, including geometric and fvg_rebalance qualifications.

For candidate C = I[k]:
- L = I[k-1], R = I[k+1].
- R.confirmed_ith_index <= eval_index.
- C.confirmed_lth_index is None.
- L.price < C.price and R.price < C.price.
- For every closed candle t in (C.pivot_index, R.confirmed_ith_index], close[t] <= C.price.

On qualification:

- C.confirmed_lth_index = R.confirmed_ith_index

LTL mirrors the inequalities and uses ITL pivots and confirmed_itl_index. The LTL write-once guard must pass: C.confirmed_ltl_index is None.

### Historical immutability and active eligibility

A completed tier promotion is permanent historical metadata. A later structural break does not erase the historical ITH/ITL/LTH/LTL classification. A later break does, however, make that swing ineligible as an unbroken active external boundary.

For geometric qualification, adjacent-pivot selection is O(1); the unbroken-center candle check is a bounded interval scan and must inspect only closed candles through the right-flank confirmation index. No candle after that confirmation index may affect the historical promotion decision.

## R3 §1.2 — §4.1 External transition identity and consecutive breaks

**Cold-start qualification:** Tier qualification is bottom-up and does not depend on pre-existing external boundaries: confirmed STH/STL pivots can qualify ITH/ITL, which can in turn qualify LTH/LTL. External boundaries consume qualified LTH/LTL results; they are not prerequisites for creating the tier hierarchy.

### Bullish transition

When price breaks ext_high:
- Capture the broken swing as transition_origin_high.
- Clear ext_high and both internal pointers.
- Establish/update ext_low as the lowest eligible confirmed, unbroken LTL only, qualified through confirmed_ltl_index whose pivot lies in [transition_origin_high.pivot_index, current_break_index] and whose confirmed_ltl_index <= current_break_index.
- Keep transition_origin_high fixed throughout the pending bullish transition.
- If another higher continuation break occurs while ext_high is None, expand the search endpoint to that break and recalculate ext_low over the full range from the fixed origin. Suppress duplicate external break events for the same pending transition.
- End the pending transition when a newly confirmed LTH with pivot_index > transition_origin_high.pivot_index becomes available at confirmed_lth_index <= eval_index and populates ext_high; clear transition_origin_high.
- Alternatively, if price closes below the candidate ext_low, process a bearish external reversal.

### Bearish transition (exact mirror)

When price breaks ext_low:
- Capture the broken swing as transition_origin_low.
- Clear ext_low and both internal pointers.
- Establish/update ext_high as the highest eligible confirmed, unbroken LTH only, qualified through confirmed_lth_index whose pivot lies in [transition_origin_low.pivot_index, current_break_index] and whose confirmed_lth_index <= current_break_index.
- Keep transition_origin_low fixed throughout the pending bearish transition.
- Consecutive lower continuation breaks expand the search endpoint while retaining the fixed origin; suppress duplicate events for the same pending transition.
- End the pending transition when a newly confirmed LTL with pivot_index > transition_origin_low.pivot_index becomes available at confirmed_ltl_index <= eval_index and populates ext_low; clear transition_origin_low.
- Alternatively, a close above candidate ext_high triggers bullish external reversal.

### Reference names

Use transition_origin_high and transition_origin_low. Do not use the overloaded previous_ext_low name.

For a bearish reversal during a pending bullish transition, retain the candidate/broken ext_low as broken_ext_low, use it to bound the new ext_high search, then assign it to transition_origin_low. The bullish mirror uses broken_ext_high and transition_origin_high.

The transition origin is the original broken external terminus and remains fixed across continuation breaks. Equal-price candidates are resolved by the C2 rule in R3 §1.11: after selecting the required price extreme, choose the most recent geometric anchor (`pivot_index`). This is a deterministic anchor-selection rule, not a claim of causal authorship.

## R3 §1.3 — §4.4 MSS structural origin

structural_origin is the pivot_index of the opposing structural extreme initiating the reversal leg leading to mss_break_index. Any confirmed tier (STH/STL, ITH/ITL, or LTH/LTL) may qualify for structural_origin, provided its confirmation cutoff is satisfied. This is independent of external-boundary ownership: only qualified, unbroken LTH/LTL may populate ext_high/ext_low under C1.

For bullish MSS, select the lowest eligible confirmed swing low between the broken high's pivot_index and mss_break_index. For bearish MSS, select the highest eligible confirmed swing high in the mirrored range.

Eligibility:
- swing.confirmed_index <= mss_break_index
- Any confirmed tier is eligible: STH/STL, ITH/ITL, or LTH/LTL.
- Search range is inclusive: [broken_swing.pivot_index, mss_break_index].

The selected swing's pivot_index is structural_origin. The swing must already be confirmed at the MSS decision point.

## R3 §1.4 — §4.5 External trend initialization and event classification

External trend starts as None.

| Condition | Event | Resulting external trend |
|---|---|---|
| Break in established trend direction | EXTERNAL_BOS | Unchanged |
| Break against established trend with strong displacement and qualifying catalyst | EXTERNAL_MSS | Set to break direction |
| Break against established trend missing either requirement | EXTERNAL_CHOCH | Retain prior trend |
| First external break from None with strong displacement and qualifying catalyst | EXTERNAL_MSS | Set to break direction |
| First external break from None missing either requirement | EXTERNAL_CHOCH | Remain None |

Boundary reset/rebuild rules in §4.1 apply on every external break, including CHoCH. An informational CHoCH does not establish institutional external direction.

## R3 §1.5 — §5.3–§5.4 Displacement status and ATR safety

Until Kaito approves definitive numerical thresholds, displacement qualification must return an explicit pending/unavailable status and fail closed. Pending/unavailable is not a strong-displacement pass.

The existing 70% body and 1.5 × ATR(14) thresholds remain provisional. FVG is not a mandatory MSS qualification condition. The displacement result is explicitly `DisplacementStatus.UNAVAILABLE_PENDING` until Kaito approves the numeric thresholds; this status fails closed and cannot qualify as strong displacement.

Zero, unavailable, non-finite, or otherwise invalid ATR/input values must not bypass the range requirement or produce a false pass. No division by zero or infinite quality ratio is permitted. The exact approved numeric rule remains pending in §11.3.

## R3 §1.6 — §7.3 Deterministic active dealing-range leg selection (KT-014)

The displacement-leg schema must expose:
- confirmed_index
- start_pivot_index
- end_pivot_index
- start_price
- end_price
- direction

Magnitude is abs(end_price - start_price).

Select the maximum leg by this total deterministic key:

(leg.confirmed_index, leg.end_pivot_index, leg.magnitude, leg.start_pivot_index, direction_rank)

direction_rank:
- If external_trend is established: matching direction = 1; opposite direction = 0.
- If external_trend is None: bullish = 1; bearish = 0.

This removes insertion-order dependence. All eligible legs must be considered only when confirmed by the decision point.

## R3 §1.7 — §6.3–§6.5 Sweep query and causal rules

Retain the two-forward-candle rejection contract and confirmed_index = sweep_index + 2. The exact bearish buy-side and bullish sell-side `pool.price` OHLC conditions are defined in base §6.3 and are controlling here. This is a liquidity-sweep event qualification, not an MSS classification rule.

Every sweep query uses an explicit decision_index. Eligible sweeps satisfy sweep_index + 2 <= decision_index and fall within:
[max(0, decision_index - max_sweep_age), decision_index - 2].

Select the most recent qualifying sweep. The pool must be confirmed by sweep_index and must not have been consumed between pool confirmation and sweep_index, excluding the pool-confirmation candle and sweep candle. Prior pool consumption uses wick-crossing semantics.

## R3 §1.8 — §7.2 and §7.6 Typed HTF PD-array state and rejection

The common typed HTF PD-array provider must cover FVG, Order Block, Breaker Block, and Mitigation Block.

For OB/BB/MB, use the full candle wick-to-wick interval [candle.low, candle.high]. No body-only zone toggle is part of this baseline.

Maintain separate facts:
- has_interacted: price overlaps the zone without distal-close invalidation.
- has_rejected: the specified rejection condition is confirmed.
- is_mitigated: the single-use catalyst token has been consumed by confirmed rejection.
- is_valid: the array remains active rather than invalidated.

A tap alone does not consume the catalyst token and does not qualify MSS.

### Two-candle rejection formula

Let t be the first closed HTF candle overlapping the array without distal invalidation. Invalidation is evaluated before rejection on every candle.

Bearish array:
- Non-invalidation at t: close[t] <= array.high. If close[t] > array.high, invalidate immediately.
- Path 1, immediate at t: either close[t] < array.low, OR (close[t] < open[t] AND close[t] <= midpoint).
- If Path 1 fails, Path 2 may confirm at t+1: close[t+1] <= array.high AND (close[t+1] < array.low OR (close[t+1] < open[t+1] AND close[t+1] < close[t])).
- If neither path confirms by close t+1, the interaction expires and cannot qualify retroactively.

Bullish array (mirror):
- Non-invalidation at t: close[t] >= array.low. If close[t] < array.low, invalidate immediately.
- Path 1 at t: either close[t] > array.high, OR (close[t] > open[t] AND close[t] >= midpoint).
- If Path 1 fails, Path 2 at t+1: close[t+1] >= array.low AND (close[t+1] > array.high OR (close[t+1] > open[t+1] AND close[t+1] > close[t])).
- If neither path confirms by close t+1, expire.

Record rejection_confirmed_index as t or t+1. The catalyst becomes available only after the rejection-confirmation candle closes. Confirmed rejection consumes the single-use token.

### OB inversion and Breaker/Mitigation classification

When an OB is invalidated by a distal close, its original lifecycle terminates (is_valid=False). If the failed-swing precondition holds, create a new opposite-direction typed entity inheriting [ob.low, ob.high], with confirmed_index = inversion_index. Never mutate the original OB's direction.

Origin swing:
- Failed bearish OB: most recent eligible confirmed swing high belonging to the displacement leg that created the OB.
- Failed bullish OB: most recent eligible confirmed swing low belonging to the displacement leg that created the OB.
- Require origin_swing.confirmed_index <= ob.confirmed_index.

Breaker classification requires all of:
1. A confirmed LiquiditySweep matching the OB's initial impulse direction: bearish sweep for bearish OB; bullish sweep for bullish OB.
2. **SUPERSEDED BY R3 §1.12.4:** use the approved same-leg structural interval linkage; the temporary two-bar proximity rule is not operative.
3. sweep.sweep_index <= ob.confirmed_index.
4. sweep.confirmed_index <= inversion_index (with sweep.confirmed_index = sweep.sweep_index + 2).
5. Pool confirmation and prior-consumption eligibility satisfy §6.2 and §6.5.

If every condition is satisfied by inversion_index, classify as BreakerBlock. Otherwise classify as MitigationBlock. Both inherit the original bounds and invert the original OB direction. The original OB remains invalid and is not retyped.

## R3 §1.9 — §8.5 SMT causality

decision_time is the closed timestamp of the primary instrument evaluation candle.

Both primary and reference swings require confirmed_time <= decision_time.

Candidate pivot_time on both instruments must lie in:
[decision_time - smt_lookback_duration, decision_time],
subject to the confirmation-time gate.

Align instruments by UTC timestamps, not raw array indices. Pair corresponding swings only when their pivot timestamps fall within smt_pivot_tolerance of the primary pivot_time. Do not fall back to an unrelated stale swing when no twin exists within tolerance.

Defaults:
- smt_lookback_duration = 300 minutes (5 elapsed UTC hours), strictly > 0.
- smt_pivot_tolerance = 30 minutes, >= 0.
- Both are elapsed UTC timedeltas and must reject booleans/non-duration values.

## R3 §1.10 — §3.1–§3.4 Causal tier metadata

Preserve distinct pivot and confirmation timestamps. The Swing schema must expose all four tier-confirmation fields: confirmed_ith_index, confirmed_itl_index, confirmed_lth_index, and confirmed_ltl_index (each nullable until that tier is achieved). These supplement, and do not replace, confirmed_index/confirmed_time. Promotion timestamps are tier-specific:
- Geometric nesting: `qualification_source = "geometric"`.
- FVG rebalance route: `qualification_source = "FVG_REBALANCE"`.
- Initial three-bar pivot detection: `qualification_source = "three_bar"`.

- Geometric ITH: confirmed_ith_index = right adjacent STH.confirmed_index.
- Geometric ITL: confirmed_itl_index = right adjacent STL.confirmed_index.
- Geometric LTH: confirmed_lth_index = right adjacent ITH.confirmed_ith_index.
- Geometric LTL: confirmed_ltl_index = right adjacent ITL.confirmed_itl_index.

A downstream consumer must respect the applicable tier-confirmation timestamp, not merely the original pivot confirmation. An LTH may populate ext_high only at confirmed_lth_index when ext_high is None (including cold start) and the LTH has not been broken by that evaluation index. LTL mirrors this rule for ext_low at confirmed_ltl_index. No ordinary STH/STL or unqualified swing may seed an external boundary.

---


## R3 §1.11 — Hermes review findings C1-C3, H1-H2, M1-M2 and L1-L2 (Kaito-approved)

The identifiers in this subsection refer to the current Hermes review findings; they are distinct from similarly numbered legacy clarification labels elsewhere in the amendment history. These contracts are normative and supersede inconsistent wording in the preserved Revision 2 base text or earlier amendment wording.

### C1 - External boundary eligibility (sections 3.4 and 4.1)
External boundaries are exclusively owned by qualified, unbroken higher-tier swings:
- ext_high may reference only a qualified, unbroken LTH, using confirmed_lth_index.
- ext_low may reference only a qualified, unbroken LTL, using confirmed_ltl_index.
- STH/STL, ITH/ITL, ordinary swings, and fallback candidates are never eligible to seed or rebuild external boundaries, including cold start, transitions, continuation breaks, or reversals.
- If no eligible LTH/LTL exists, the corresponding external boundary remains None.
Transition candidate searches must therefore use LTL only for ext_low and LTH only for ext_high.

### C2 - Equal-price transition tie-break (section 4.1) — RESOLVED BY KAITO
When multiple eligible unbroken candidates share the same extreme price, select the most recent geometric anchor (`pivot_index`), not the most recently confirmed candidate. This is a deterministic geometric-anchor rule; it does not claim that the selected anchor causally authored the breakout.

Bullish external-high transition, selecting `ext_low` from eligible unbroken LTL candidates with `confirmed_ltl_index <= break_index`:

```python
ext_low = min(candidates, key=lambda s: (s.price, -s.pivot_index))
```

Bearish external-low transition, selecting `ext_high` from eligible unbroken LTH candidates with `confirmed_lth_index <= break_index`:

```python
ext_high = max(candidates, key=lambda s: (s.price, -s.pivot_index))
```

Price extreme remains the primary key; for equal prices, the later `pivot_index` wins. The chosen anchor is not proof of causal participation in displacement.

### C3 - MSS structural origin (section 4.4)
structural_origin is the pivot_index of the opposing structural price extreme initiating the reversal leg leading to mss_break_index:
- Bullish MSS: select the lowest eligible confirmed swing low across the inclusive interval [broken_swing.pivot_index, mss_break_index].
- Bearish MSS: select the highest eligible confirmed swing high across the mirrored inclusive interval.
- Eligibility requires swing.confirmed_index <= mss_break_index. Any confirmed swing tier may qualify.
- Set structural_origin to the selected swing's pivot_index.
- Catalyst selection remains a separate backward search. Use search_start = max(0, mss_break_index - max_catalyst_lookback, structural_origin), retain default max_catalyst_lookback=20, validate as integer >=1, and select the most recent qualifying catalyst within that bounded interval.

## R3 §1.12 — Kaito-approved supplemental decisions (2026-11-24)

### Decision 2 - Prior liquidity-pool mitigation (section 6.5) — RESOLVED BY KAITO
A wick touch consumes the original liquidity pool. For every intermediate candle `k` satisfying `pool.confirmed_index < k < sweep_index`:
- Buy-side pool is consumed when `high[k] >= pool.price`.
- Sell-side pool is consumed when `low[k] <= pool.price`.

Exact-price equality counts as consumption. The original pool is permanently marked `is_consumed = True`. Candle `k` does not automatically become a replacement pool. It must independently satisfy §3.2 three-bar swing confirmation, §3.3 contiguous equal-price plateau rules, and have its own `confirmed_index` before it can qualify as a new pool.

### Decision 3 - SMT causality and one-to-one pairing (section 8.5) — RESOLVED BY KAITO
All four swings (`S1_primary`, `S2_primary`, `S1_ref`, `S2_ref`) must satisfy `swing.confirmed_time <= decision_time` and have `pivot_time` within the inclusive elapsed-UTC window `[decision_time - 300 minutes, decision_time]`. An unconfirmed live wick raid cannot substitute for S2.

For each primary swing, candidates must be eligible swings of the corresponding required kind (high-to-high or low-to-low). Select an unused reference swing within an absolute pivot-time tolerance of 30 minutes using this deterministic key:

```python
min(
    candidates,
    key=lambda s: (
        abs(primary.pivot_time - s.pivot_time),
        -s.price if s.kind == "high" else s.price,
        -s.pivot_time.timestamp(),
    ),
)
```

Tie-break order: smallest absolute UTC pivot-time delta; then most extreme price for the required swing kind; then latest `pivot_time`. Reference pairing is one-to-one: `S1_ref` and `S2_ref` must be distinct swing instances, with no reuse within the comparison.

Chronological order is required on both instruments:
- `S1_primary.pivot_time < S2_primary.pivot_time`.
- `S1_ref.pivot_time < S2_ref.pivot_time`.

If nearest-time independent matching violates uniqueness or chronology, no valid SMT pair exists. Do not substitute an unrelated stale swing.

### Decision 4 - Breaker Block same-leg sweep linkage (section 7.6) — RESOLVED BY KAITO
Replace the temporary `abs(sweep.sweep_index - origin_swing.pivot_index) <= 2` proximity rule with structural leg-interval linkage.

`prior_opposing_swing` is the most recent opposite-side swing (`kind != origin_swing.kind`) satisfying:
- `pivot_index < origin_swing.pivot_index`.
- `confirmed_index <= origin_swing.confirmed_index`.
- If a tie-break is needed, choose the largest `pivot_index`.

The same-leg sweep interval is:
`prior_opposing_swing.pivot_index <= sweep.sweep_index <= ob.candle_index`.

There must be no intervening same-side swing `s` of `origin_swing.kind` with `s.confirmed_index <= inversion_index` and:
`sweep.sweep_index < s.pivot_index < origin_swing.pivot_index`.

Causal and pool-validity requirements:
- `sweep.confirmed_index <= inversion_index` (with `sweep.confirmed_index = sweep.sweep_index + 2`).
- The swept pool satisfies §6.2 (`pool.confirmed_index <= sweep.sweep_index`) and §6.5 (not consumed before `sweep_index`).

All conditions must hold by inversion; otherwise the inverted OB is classified as a MitigationBlock, not a BreakerBlock.

### Decision 5 - KT-004 unified typed HTF PD-array provider (sections 4.4, 2.2, 2.4 and 7.6) — RESOLVED BY KAITO
A unified typed `HTFPDArrayProvider` covering FVG, OrderBlock, BreakerBlock, and MitigationBlock is the sole active source of truth for MSS catalyst queries (§4.4) and strategy POI consumption (§2.2 and §2.4).

The legacy standalone PD matrix is retired/bypassed from active execution paths, subject to controlled audit/migration. There is no silent fallback to the legacy matrix when the typed provider returns empty. During future separately authorized implementation: audit every legacy consumer; salvage reusable pure-math helpers where useful; preserve unrelated functionality; redirect active consumers to the typed provider. KT-004 regression tests must verify that both consumers observe consistent zone bounds, timestamps, and lifecycle state. This is a design decision only, not implementation authorization.

### Decision 6 - Displacement thresholds and measurement architecture (sections 5.3–5.4 and 11.3) — RESOLVED DISPOSITION; NUMERICAL CONTRACT OPEN
**Approved Option C:** retain numerical thresholds as provisional and fail closed. The 70% body threshold and 1.5 × ATR(14) threshold are provisional, not mandatory. FVG is excluded as an MSS displacement-classification requirement. `DisplacementStatus.UNAVAILABLE_PENDING` cannot qualify as strong displacement; MSS must fail closed when its strong-displacement requirement cannot be established. Invalid or unavailable ATR also fails closed.

**6A — Evaluation timeframe:** displacement and ATR use the timeframe of the candle/event being evaluated. Structural-break timeframe remains separately identified. A lower-timeframe displacement does not automatically satisfy a higher-timeframe displacement requirement.

**6B — Hybrid qualification architecture:** maintain independent single-candle and multi-candle-leg qualification paths, both evaluated on the same evaluation timeframe. A completed single candle may qualify under its own criteria. A separately defined completed directional leg may qualify under its own aggregate criteria even when no individual candle qualifies. Failure of one path does not invalidate a pass by the other. The paths must not bleed into each other or double-count one movement as two displacement events. Multi-candle leg start, end, direction, and measurement criteria remain provisional.

**6C — Prior Wilder ATR benchmark:** for evaluation candle `i`, use Wilder ATR(14) available immediately before candle `i` begins; candle `i` does not contribute to its own benchmark. Initialize with the simple average of the first 14 valid true-range observations, then apply Wilder smoothing. ATR remains unavailable until 14 valid true-range observations have completed. Unavailable/invalid ATR is fail-closed.

**Remaining numerical/design questions:** exact timeframe-specific numerical thresholds; the single-candle body/range measurement contract; multi-candle leg boundaries and aggregate measurement; exact ATR warm-up/availability convention where the data series begins mid-history; and the formal definition of a valid true-range observation. No implementation may infer these details. The architecture and fail-closed disposition are locked; the numeric measurement contract remains OPEN.

### H1 - CISD event confirmation index (sections 8.3 and 8.4)
ob.cisd_event.index is explicitly the closed confirmation candle index at which the CISD (Change in State of Delivery) event becomes knowable to the system. It never refers to an unconfirmed intermediate candle.
Both downstream consumers must evaluate against this exact index:
- Structural stop eligibility (section 8.3): swing.confirmed_index <= ob.cisd_event.index.
- OB equal-level trap filtering (section 8.4): only swings with swing.confirmed_index <= ob.cisd_event.index are eligible.
This is a downstream causality contract only. It does not alter the underlying CISD detection rules.

### H2 - No-double-promotion state invariant (sections 3.1 and 3.4)
The four nullable tier-confirmation fields are authoritative per-tier write-once guards:
- confirmed_ith_index
- confirmed_itl_index
- confirmed_lth_index
- confirmed_ltl_index

The following invariants apply:
1. One qualification per canonical swing per applicable tier. A swing can achieve ITH, ITL, LTH, or LTL qualification at most once for that tier.
2. Each applicable confirmed_*_index field transitions from None to an integer index at most once and is strictly immutable thereafter. It is never overwritten, reset, cleared, or reassigned.
3. Geometric nesting and FVG_REBALANCE promotion use the same exact tier-specific guard. If the corresponding field is already set, another route attempting that same tier qualification is a no-op.
4. Upward progression remains permitted. An existing confirmed_ith_index does not block a later confirmed_lth_index; an existing confirmed_itl_index does not block a later confirmed_ltl_index, provided the applicable higher-tier flanking and unbroken-centre requirements are independently satisfied.

Do not use one mutually exclusive tier string as the authoritative guard. The same canonical Swing object may preserve the full historical progression, such as STH -> ITH -> LTH. The historical confirmation fields are authoritative; active-boundary eligibility remains a separate state.

### Hermes M1 - Mandatory FVG rebalance promotion (section 7.5)
When the approved FVG_REBALANCE conditions bind a pending catalyst and a rejection pivot becomes confirmed, the engine must attempt the applicable ITH/ITL promotion. This is mandatory, not discretionary, and uses the exact same H2 write-once guard as geometric qualification. If the corresponding confirmed_ith_index or confirmed_itl_index is already set, the attempt is a no-op. Existing FVG token consumption, first-overlap behavior, distal-edge invalidation, pending-catalyst cancellation, and pivot confirmation timing remain unchanged, subject to the permanent single-use lifecycle specified in §7.5. CE is not required. For a successful FVG_REBALANCE ITH/ITL promotion, assign confirmed_ith_index or confirmed_itl_index from the qualifying rejection pivot's confirmed_index. Promotion becomes effective only when that pivot is confirmed. The pivot's pivot_index remains its structural anchor; the FVG overlap/touch candle and rejection candle indices must not be substituted. The H2 write-once guard applies unchanged.

### Hermes M2 - Empty active dealing range (section 7.3)
At an explicit decision_index, if no eligible displacement leg has been confirmed by that decision point, return dealing_range = None. Do not fall back to ext_high/ext_low, raw swing points, an unconfirmed displacement leg, or a leg confirmed after decision_index. Re-evaluate only as new eligible confirmed legs become available.

### Hermes L1 - H4 FVG 50% invalidation remains pending (sections 2.4 and 11.1)
The H4 POI rule concerning a close beyond the FVG 50% consequent-encroachment level remains unresolved. Both whether this invalidation rule is mandatory and which timeframe's closed candle controls it remain pending strategy decisions. Keep these items explicitly listed in section 11.1. Do not infer or implement a timeframe or invalidation rule. This strategy decision does not alter the structure-engine PD-array rejection contract.

### Hermes L2 - Pending external-transition lifetime (section 4.1)
A pending external transition has no time-based or candle-count timeout. It remains active until one of its approved structural resolution conditions occurs:
- Structural completion: a newly confirmed eligible LTH populates ext_high after a bullish transition, or a newly confirmed eligible LTL populates ext_low after a bearish transition, satisfying the existing pivot-after-origin condition.
- Structural reversal: a close through the candidate opposite external boundary triggers the mirrored external reversal and establishes the new transition origin under section 4.1.
Continuation breaks extend the search endpoint while retaining the original transition origin. No arbitrary expiry or timeout may clear the pending transition.


# R3 §2 — §11.2 Structure-engine open items

### Resolved by Kaito approval
- Geometric hierarchy: immediately adjacent confirmed pivots, strict inequality, and body-close unbroken check through right-flank confirmation.
- External transition identity and mirrored continuation/reversal behavior, with strict LTH/LTL-only boundary eligibility.
- Displacement threshold pending state: `DisplacementStatus.UNAVAILABLE_PENDING` is explicit and fails closed until numeric thresholds are approved; numeric thresholds remain open.
- MSS structural-origin price-extreme selection, tier eligibility, confirmation cutoff, and bounded catalyst-search formula.
- Initial external CHoCH leaves external_trend as None.
- Deterministic dealing-range leg sort tuple and direction_rank tie-break; empty eligible-leg result is None.
- SMT UTC duration window, confirmation-time gates, and pivot-pairing tolerance.
- Typed HTF PD-array categories, wick-to-wick OB/BB/MB zone bounds, and interaction/rejection/mitigation/validity separation.
- Two-candle HTF rejection formula and confirmation timing.
- Breaker vs Mitigation classification, including explicit sweep.confirmed_index <= inversion_index gate.
- H1 CISD confirmation-index causality and H2 per-tier write-once promotion invariants.
- Mandatory FVG_REBALANCE promotion attempt, subject to the H2 guard.
- FVG_REBALANCE tier-promotion timestamp: confirmed_ith_index/confirmed_itl_index records the qualifying rejection pivot's confirmed_index; pivot_index remains the structural anchor.
- FVG rebalance token lifecycle: `rebalance_consumed` is permanent and write-once; distal-edge breach or valid first overlap permanently prevents later FVG_REBALANCE use of that FVG.
- Liquidity-sweep rejection: the exact two-forward-candle `pool.price` OHLC formula and `confirmed_index = sweep_index + 2` are specified in §6.3 and R3 §1.7; this event does not itself classify MSS.
- C2 equal-price external-transition tie-break: most recent geometric `pivot_index` among equal-price qualified unbroken LTH/LTL candidates; not a claim of causal authorship.
- Prior liquidity-pool mitigation: intermediate wick touch, including exact equality, permanently consumes the original pool; replacement pools require independent swing confirmation.
- SMT: all four swings confirmation-gated and within the five-hour decision window; distinct one-to-one reference pairing within 30 minutes with deterministic time/price/recency tie-break and chronology.
- Breaker Block: same-leg structural interval linkage replaces the temporary two-bar sweep-proximity rule, with intervening-swing and causal/pool-validity gates.
- KT-004: unified typed HTF PD-array provider is the sole active source for MSS catalysts and strategy POI consumers; no legacy fallback.
- Displacement architecture: evaluation-timeframe ATR, separate structural-break timeframe, hybrid independent qualification paths, prior Wilder ATR(14), and fail-closed provisional numeric contract.

### Explicitly OPEN
- Displacement numeric measurement contract under §11.3: exact timeframe-specific thresholds, single-candle body/range measurement details, multi-candle leg boundaries and aggregate measurement, and formal valid-true-range / ATR warm-up conventions.
- Any additional edge cases identified by Hermes; these must be raised as review findings rather than silently resolved.

The following previously open items are resolved by Kaito approval on 2026-11-24: C2 equal-price transition tie-break (R3 §1.11); Decisions 2–6 (R3 §1.12) covering prior-pool wick mitigation, SMT causality and one-to-one pairing, Breaker same-leg sweep linkage, KT-004 typed-provider active-path integration, and displacement timeframe, hybrid qualification architecture, and prior Wilder ATR benchmark.
# R3 §3 — Outstanding items retained from Revision 2

## R3 §3.1 — §11.1 Strategy decisions (still pending)

No new strategy rule is inferred by Revision 3. The following remain pending Kaito confirmation:
- Exact H4 swing definition and initial backtest bias.
- ADR period and reachability thresholds.
- Immediate opposing structure blocking rule.
- Daily/H4 POI containment requirement.
- Minimum FVG size and maximum age.
- Which timeframe close invalidates an HTF zone.
- H4 FVG 50% consequent-encroachment invalidation: whether it is mandatory and which closed timeframe controls it (Hermes L1; pending).
- POI waiting timeout.
- Exact entry-model cancellation conditions.
- Final displacement thresholds.
- Stop distance above 10 pips: skip or cap.
- Stop buffer and sweep-wick interpretation.
- Target handling when available liquidity offers less than 1:3.
- Partials, break-even, and trailing.
- Maximum daily loss and spread assumptions.
- Final trade counter and session limits.

## R3 §3.2 — §11.3 Displacement measurement contract (numeric criteria still pending)

The 70% body and 1.5 × ATR(14) values remain provisional, not approved mandatory criteria. The approved evaluation-timeframe, hybrid single-candle/multi-candle architecture, prior Wilder ATR(14) benchmark, and fail-closed disposition are specified in R3 §1.12.6. The engine must return `DisplacementStatus.UNAVAILABLE_PENDING` until the complete numeric and leg-measurement contract is approved. FVG remains separate from MSS displacement qualification.

---

# R3 §4 — Change control and authorization

- MODEL_SPEC v2 remains preserved and unchanged.
- The frozen KT-001–KT-015 audit register remains the official repair baseline.
- Kaito approved this specification baseline on 2026-11-24. The approved seven-batch Stage 1.1 structure-engine implementation was subsequently authorized in controlled batches and formally accepted by Kaito on 2026-11-25; see the Stage 1.1 acceptance record below and `KT_IMPLEMENTATION_TEST_MAP.md` §9.
- The seven-batch acceptance records completed implementation and verification only within the approved scope. It does not authorize further source/test edits, test execution, Git mutations, MT5 access, Gate B execution, or Stage 2.
- The §11.3 numerical displacement measurement contract remains open. `DisplacementStatus.UNAVAILABLE_PENDING` remains fail-closed; the provisional 70% body and 1.5 × ATR(14) values are not approved mandatory thresholds.
- The §11.1 strategy-layer decisions remain open, including Hermes finding L1 concerning whether H4 FVG 50% consequent-encroachment invalidation is mandatory and which closed timeframe controls it.
- Hermes completed an independent second review of the complete standalone Revision 3 and returned APPROVE WITH CONDITIONS. The sole condition, NF1 (base §4.1 stale boundary-selection wording), was corrected in this approved version. Do not claim Hermes independently reviewed the later supplemental amendments or this Stage 1.1 acceptance record.
- Hermes verified that the rejection pivot's confirmed_index is used for tier-promotion metadata, pivot_index remains the structural anchor, and H2 write-once guards remain authoritative.
- Kaito retains final authority over any future specification changes.

**Approval and implementation status:** Original standalone Revision 3 baseline approved by Kaito on 2026-11-24. Supplemental decisions C2 and Decisions 2–6 were separately approved by Kaito and incorporated under explicit document-only authorization on 2026-11-24. Stage 1.1 Batches 1–7 were formally accepted by Kaito on 2026-11-25 with 111/111 designated regression tests passing. This does not close §11.1 or §11.3 and does not authorize subsequent execution phases.


# R3 §5 — Stage 1.1 structure-engine implementation acceptance record

**Formal status: ACCEPTED & CLOSED by Kaito — 2026-11-25**

Kaito formally accepted the seven implementation batches against the approved Revision 3 structure-engine contracts. The designated Batches 1–7 regression suites passed **111/111** tests: Batch 1, 19; Batch 2, 17; Batch 3, 22; Batch 4, 20; Batch 5, 11; Batch 6, 12; Batch 7, 10. Batch 7's dedicated end-to-end/prefix-invariance suite passed 10/10. The combined seven-suite run completed with 111 passed in 2.03s (exit code 0). This is the designated seven-suite regression result, not a claim that the entire repository test suite was run.

The acceptance evidence covers the frozen KT-001–KT-015 register. KT-010 remains a compliant first-touch plateau-anchor invariant, preserved and tested rather than treated as a defect. The Batch 7 causal replay identified and closed a future-candle influence in `identify_order_blocks_from_cisd()` by adding an evaluation `decision_index` cutoff to CISD eligibility and Order Block mitigation/invalidation scans.

**Open items are expressly excluded from this acceptance:**
- **KT-005 / §11.3:** Numerical displacement thresholds and the remaining measurement contract are still OPEN. The 70% body and 1.5 × ATR(14) values remain provisional, not mandatory. `DisplacementStatus.UNAVAILABLE_PENDING` remains fail-closed; unavailable displacement cannot qualify strong displacement or permit MSS promotion that requires it.
- **L1 / §11.1:** H4 FVG 50% consequent-encroachment invalidation (whether mandatory and which closed timeframe controls it) remains OPEN. Other outstanding strategy-layer parameters in §11.1 also remain unresolved.

For the accepted phase, no Git mutations, live MT5 calls, Gate B execution, or Stage 2 activity occurred. Existing dirty and untracked repository work was preserved. The designated seven-suite run excluded live-data and Gate B test execution.

This record documents acceptance of the approved Stage 1.1 implementation scope only. It does not authorize further source/test changes or execution, Git staging/commits, MT5 access, Gate B, Stage 2, or implementation of the open §11.1/§11.3 contracts. Kaito retains final approval authority for those next steps.

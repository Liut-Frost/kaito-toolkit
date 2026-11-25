# Kaito Toolkit — KT-001–KT-015 Implementation & Test Map

**Status:** Seven-batch implementation — ACCEPTED & CLOSED by Kaito (2026-11-25); KT-005 numerical displacement contract and L1 strategy rule remain OPEN  
**Prepared:** 2026-11-24; acceptance record added 2026-11-25  
**Authority:** Kaito-approved KT-001–KT-015 audit register, approved MODEL_SPEC v3 Revision 3 decisions, and formal Stage 1.1 acceptance  
**Scope:** Frozen implementation/test blueprint and recorded execution evidence; no new implementation authorization.

## 1. Governance and change boundary

This document originated as a planning artifact. The seven approved batches have since been separately authorized, implemented, verified, and formally accepted by Kaito on 2026-11-25. Section 9 records that completed work and its evidence. This acceptance record does not authorize further source-code edits, test edits, test execution, Git mutations, MT5 initialization/connection/data retrieval, Gate B execution, or Stage 2. Those actions require separate explicit authorization.

Preserve the frozen KT-001–KT-015 issue IDs, classifications, evidence, and dependencies. Do not silently reclassify issues or resolve open design decisions. Distinguish confirmed defects, confirmed test gaps, compliant invariants, unresolved numerical contracts, and unverified suspicions.

The approved standalone specification is:
- `docs/MODEL_SPEC_v3_REVISION_3_STANDALONE_REVIEW_DRAFT.md`

The supplemental amendment history is:
- `docs/MODEL_SPEC_v3_REVISION_3_AMENDMENTS.md`

Hermes' latest actual verdict on the standalone Revision 3 was **APPROVE WITH CONDITIONS**. Nova corrected Hermes' NF1 condition under Kaito's document-only authorization, but Hermes has not independently reviewed that correction or the 2026-11-24 supplemental amendments. Do not describe the latest amendment set as Hermes-approved.

## 2. Issue-by-issue implementation and test map

### KT-001 — MSS opposing sweep reference
**Classification:** Confirmed defect.  
**Known evidence:** Earlier audit identified `ict_engine.py:713-759, 822, 861`.  
**Required repair:** Keep `broken_swing`, `structural_origin`, and the opposing liquidity-sweep reference distinct. MSS precondition must receive the correct opposing sweep reference, not the broken swing.  
**Tests:** Bullish and bearish MSS cases proving the three references remain distinct and the correct sweep is passed to the precondition.

### KT-002 — MSS catalyst origin and bounded lookback
**Classification:** Confirmed defect / contract mismatch.  
**Known evidence:** Earlier audit identified `ict_engine.py:726-744`.  
**Approved contract:** `max_catalyst_lookback=20`, integer >= 1. Search backward from `mss_break_index` toward the reversal origin, bounded by the origin and configured lookback. Select the latest qualifying sweep or HTF FVG/OB/Breaker/Mitigation interaction. Enforce causal pool confirmation: `pool.confirmed_index <= sweep_index`.  
**Tests:** Boundary cases at origin and lookback limit; latest-candidate selection; invalid/future pool confirmation rejection; each supported catalyst type.

### KT-003 — HTF spatial overlap versus historical interaction
**Classification:** Confirmed limitation/defect.  
**Known evidence:** Earlier audit identified `ict_engine.py:1170-1212`.  
**Required repair:** A current spatial overlap alone is insufficient. Use valid historical interaction/rejection evidence and the PD-array lifecycle state.  
**Tests:** Historical tap/rejection accepted where valid; mere present-time overlap rejected; invalidated/mitigated lifecycle states handled correctly.

### KT-004 — Typed HTF PD-array provider integration
**Classification:** Confirmed integration gap; design resolved.  
**Approved contract:** A unified typed `HTFPDArrayProvider` for FVG, OrderBlock, BreakerBlock, and MitigationBlock is the sole active source for both MSS catalyst queries and strategy POI consumption. Retire/bypass the legacy standalone PD matrix from active execution paths. No silent fallback when the typed provider returns empty.  
**Implementation obligations:** Audit every legacy consumer; salvage reusable pure-math helpers where appropriate; preserve unrelated functionality; redirect active consumers to the typed provider.  
**Tests:** MSS catalyst and strategy POI consumers receive consistent zone bounds, timestamps, and lifecycle state; empty-provider result does not invoke legacy fallback.

### KT-005 — Displacement checker integration and fail-closed behavior
**Classification:** Confirmed integration gap.  
**Known evidence:** Earlier audit identified `ict_engine.py:388-428` (`check_run_displacement_quality`) and `fractal_engine.py:159` (`detect_liquidity_sweep`).  
**Approved architecture:** Integrate displacement assessment with MSS classification, but retain `DisplacementStatus.UNAVAILABLE_PENDING` until the numerical measurement contract is approved. Unavailable displacement cannot qualify as strong displacement; MSS must fail closed where strong displacement is required.  
**Tests:** Pending the open numerical contract; meanwhile test unavailable/invalid results fail closed and cannot be promoted to strong displacement.

### KT-006 — Direct structure/MSS test coverage
**Classification:** Confirmed test gap.  
**Required work:** Add direct unit/regression coverage for structure and MSS semantics, plus integration tests across the repaired modules.  
**Tests:** The seven batch test groups in §4, with explicit bullish/bearish coverage, temporal-causality assertions, and cross-module integration.

### KT-007 — BOS/trend-state inconsistency
**Classification:** Confirmed inconsistency; specification semantics resolved, implementation evidence pending.  
**Known evidence:** Earlier audit identified `ict_engine.py:812-887`.  
**Required repair:** Unify bullish/bearish BOS and external trend-state classification in accordance with Revision 3 §1.4.  
**Tests:** Mirrored bullish/bearish transition cases; verify trend-state classification is consistent with the external structure state.

### KT-008 — MSS hard-gated by FVG
**Classification:** Confirmed defect.  
**Required repair:** Remove FVG as a mandatory MSS catalyst. A qualifying liquidity sweep or valid unmitigated HTF PD-array interaction can satisfy the catalyst requirement under the approved specification. Keep entry-model FVG requirements separate from MSS classification.  
**Tests:** MSS succeeds with a valid sweep and no FVG; succeeds with a valid qualifying HTF PD interaction and no FVG; entry-model FVG logic remains independently enforced where applicable.

### KT-009 — External reset and internal rebuild
**Classification:** Confirmed defect.  
**Required repair:** On the approved external transition/reset, clear both internal pointers; do not blindly promote an old internal pointer. Establish external boundaries only from eligible qualified LTH/LTL range extremes under Revision 3 §1.2/C1, then rebuild fresh internal structure.  
**Tests:** Both pointers cleared; no stale pointer promotion; eligible LTH/LTL boundaries selected; fresh internal structure rebuilt; bullish/bearish symmetry.

### KT-010 — Contiguous equal-price plateau anchor
**Classification:** Compliant invariant — NOT A DEFECT.  
**Approved behavior:** Preserve the first-touch candle as the canonical swing anchor for a contiguous equal-high/equal-low plateau. Treat the plateau as one structural pivot. BOS/MSS and liquidity-sweep checks use `swing.price`. Any downstream consumer needing the departure timestamp independently scans from the first anchor to the last equal-price bar; it must not mutate the canonical anchor. Plateau skipping and equal-level clustering remain separate concerns.  
**Tests:** Regression-lock first-touch anchor, one-pivot plateau treatment, correct downstream departure scan, and no anchor mutation.

### KT-011 — Post-event equal-level lookahead
**Classification:** Confirmed temporal-causality defect.  
**Required repair:** Gate equal-level trap inputs by the event's confirmation cutoff. For an OB CISD event, a swing must satisfy `swing.confirmed_index <= ob_cisd_event_index`; future-confirmed swings must not influence the earlier event.  
**Tests:** Future-confirmed equal-level swing excluded; already-confirmed swing included; event-time cutoff applied consistently.

### KT-012 — Zero-ATR displacement acceptance
**Classification:** Confirmed defect.  
**Required repair:** Use prior Wilder ATR(14) as approved in Revision 3. Evaluation candle i uses ATR available before it begins; candle i does not influence its own benchmark. Initialize with the simple average of the first 14 valid true-range observations, then Wilder smoothing. ATR unavailable until 14 valid observations are complete. Invalid/unavailable ATR fails closed.  
**Tests:** Zero/invalid ATR rejection; warm-up behavior; prior-only ATR benchmark; first valid ATR and subsequent Wilder smoothing.

### KT-013 — Swing hierarchy, FVG_REBALANCE promotion, and dual timestamps
**Classification:** Confirmed architecture/causality defect.  
**Required repair:** Enforce geometric nesting bottom-up: STH/STL → ITH/ITL → LTH/LTL. Preserve separate structural `pivot_index` and tier-promotion confirmation timestamps. Promotion is effective only at the relevant confirmation time; metadata is write-once under H2/M1. Preserve the approved adjacent-pivot strict-inequality rules for ITH/ITL and LTH/LTL.  
**Tests:** Geometric nesting and strict comparisons; confirmation-time gating; pivot anchor unchanged after promotion; write-once metadata; FVG_REBALANCE promotion and dual timestamp behavior.

### KT-014 — Displacement leg chronology
**Classification:** Confirmed defect.  
**Required repair:** Select/group displacement legs deterministically by chronology rather than direction alone, following Revision 3 §1.6/M2.  
**Tests:** Interleaved bullish/bearish legs; chronological ordering; deterministic tie-breaks; no direction-only grouping or future-leg leakage.

### KT-015 — Dataset-wide sweep lookup and lookahead
**Classification:** Confirmed defect.  
**Approved contract:** Independent `max_sweep_age=20`, integer >= 2. Query by `decision_index`; consider only confirmed pools; require the complete two-candle rejection formula; select the most recent qualifying sweep; exclude pools previously mitigated under the approved wick-touch consumption rule. Do not use future information.  
**Tests:** Decision-index cutoff; max-age boundary; confirmed-pool requirement; exact two-candle rejection; most-recent qualifying sweep; prior mitigation exclusion; no future sweep/pool leakage.

## 3. Seven-batch implementation sequence and decision traceability

This is the approved seven-batch sequence used for the now-completed implementation phase. Its scope and ordering remain frozen; completed execution and acceptance evidence are recorded in §9. This historical plan does not authorize additional source/test edits, test execution, Git mutations, MT5 access, Gate B, or Stage 2.

| Batch | Scope and verified KT issues | Approved decisions and exact controlling clauses | Primary target files | Proposed test deliverable |
|---|---|---|---|---|
| 1 | **Swing foundations, FVG token primitive and consumer compatibility** — KT-013, KT-010, KT-009; Batch 1 unit/compatibility coverage for KT-006 | C1: R3 §1.11; operative rules: R3 §1.2 and base §§3.4/4.1. C2: R3 §1.11; operative tie-break: R3 §1.2 / base §4.1. H2: R3 §1.11; base §§3.1/3.4. M1: R3 §1.11; base §7.5. L2: R3 §1.11; base §4.1. A3 cold-start hierarchy: R3 §1.2. N2 qualification-source mapping: R3 §1.10. A1 state primitive (`FVG.rebalance_consumed`, False → True, write-once): base §7.5; full lifecycle/inversion integration remains Batch 4. | ict_engine.py Swing schema, tier qualification, analyze_market_structure and FVG token state primitive; migrate all consumers or provide read-only `.index` → `.pivot_index` and `.time` → `.pivot_time` compatibility aliases; check fractal_engine.py, smt.py, trade_math.py and diagnostic scripts | test_swing_hierarchy_and_transitions.py plus explicit consumer-compatibility and token-write-once tests |
| 2 | **Displacement chronology, leg schema and cold-start orchestration** — KT-014; Batch 2 tests for KT-006 | M2: R3 §1.11 / base §7.3 requires `dealing_range = None` when no eligible confirmed leg exists. Deterministic five-field leg selection: R3 §1.6 / base §7.3. Cold-start external trend: R3 §1.4 / base §4.5; no displacement-leg substitute for an unestablished external trend. | ict_engine.py `DisplacementLeg` schema (`confirmed_index`, `start_pivot_index`, `end_pivot_index`, `magnitude`), `detect_displacement_legs` and `build_dealing_range`; fractal_engine.py run `analyze_market_structure()` first, pass `structure_state.external_trend` and causal `decision_index` into dealing-range selection, apply the same contract to H4 selection, and remove the `legs[-1]` external-bias fallback | test_dealing_range_chronology.py plus orchestration/H4 dealing-range tests |
| 3 | **Typed liquidity pools, traps and UTC SMT causality** — KT-015, KT-011; Batch 3 tests for KT-006 | A2 sweep rejection: base §6.3 / R3 §1.7. Decision 2 prior-pool consumption: base §6.5 / R3 §1.12. Decision 3 SMT pairing: base §8.5 / R3 §1.9 and §1.12. H1 event cutoff: R3 §1.11; base §§8.3/8.4. | ict_engine.py `find_nearest_liquidity_level()` returns typed `LiquidityPool` (`id`, `price`, `kind`, `confirmed_index`); `detect_liquidity_sweep()` accepts the pool plus `decision_index`, not a bare float plus `start_index=0`; `LiquiditySweep` records `sweep_index` and `confirmed_index = sweep_index + 2`; apply the H1 event cutoff in `compute_structural_sl()` and OB equal-level trap filtering; update fractal_engine.py callers; update SMT caller to pass UTC `decision_time`, not `sweep.index`; update smt.py pairing | test_liquidity_sweeps_and_smt_causality.py plus typed-pool/caller integration tests |
| 4 | **Typed HTF PD-array architecture, live replacement and inversion** — KT-004, KT-003; Batch 4 tests for KT-006 | A1 permanent FVG rebalance token lifecycle: base §7.5 (state primitive is introduced in Batch 1; Batch 4 verifies permanent single-use behavior and no reset after distal breach). Decision 4 Breaker/Mitigation linkage: base §7.6 / R3 §1.12. Decision 5 typed provider: base §§2.2/2.4/4.4/7.6 / R3 §1.12. Two-path rejection and lifecycle state: base §7.2 / R3 §1.8. | ict_engine.py typed HTFPDArrayProvider for FVG/OB/BB/MB; fractal_engine.py replace the live `validate_ob_htf_context()` call path with the provider; verify both active consumers and no legacy PD-matrix fallback | test_htf_pd_arrays_and_inversion.py |
| 5 | **ATR and active fail-closed displacement integration** — KT-012, KT-005; Batch 5 tests for KT-006 | A4 and Decision 6: base §§5.3/5.4 and §11.3; R3 §1.5 and §1.12, including Decision 6A–6C. Prior Wilder ATR(14), evaluation-candle exclusion, warm-up, invalid/zero fail-closed behavior, and `DisplacementStatus.UNAVAILABLE_PENDING` are retained; numerical thresholds and leg measurement remain open. | ict_engine.py wire `check_run_displacement_quality()` into the active displacement evaluation path using prior Wilder ATR; unavailable/invalid assessment must fail closed and cannot qualify as strong displacement | test_displacement_and_atr_safety.py plus active-path integration tests |
| 6 | **MSS and trend classification** — KT-001, KT-002, KT-007, KT-008; Batch 6 tests for KT-006 | C3: R3 §1.11; operative structural-origin definition: R3 §1.3 / base §4.4. N1 structural-origin versus external-boundary ownership: R3 §1.3 with C1 in R3 §1.11. MSS opposing-sweep reference: base §4.3. Catalyst search: base §4.4. Trend table: R3 §1.4 / base §4.5. FVG-free MSS catalyst rule: base §§4.2/4.4. | ict_engine.py MSS precondition, bounded catalyst search, structural-origin selection and external trend classification | test_mss_and_trend_transitions.py |
| 7 | **End-to-end integration and final regression** — KT-006 | Full KT-001–KT-015 acceptance coverage; causal replay/prefix-invariance checks across repaired modules. Use mocked MT5 and Telegram boundaries when exercising the main.py orchestration interface; do not initialize/connect to MT5 or send Telegram messages. KT-010 remains a compliant invariant to preserve, not a defect to repair. | ict_engine.py, fractal_engine.py, smt.py, trade_math.py; main.py orchestration boundary with mocked external integrations | test_structure_engine_e2e_causality.py |

### 3.1 Traceability interpretation and corrections

- C1, C2, C3, H1, H2, M1, M2, L1 and L2 are review-finding identifiers defined together in R3 §1.11. Their operative rules also appear in the base clauses and R3 subsections listed above. Do not confuse the finding identifier's home (§1.11) with the clause it governs.
- H2 and M1 are both recorded in R3 §1.11, not R3 §1.10. H2 governs write-once tier metadata in base §§3.1/3.4; M1 governs mandatory FVG_REBALANCE promotion in base §7.5. R3 §1.10 contains the causal tier metadata schema and qualification-source mapping (including N2).
- Decision 6's fail-closed status is in R3 §1.5, while its approved measurement architecture and 6A–6C details are in R3 §1.12. The numeric contract remains open.
- A1–A4 and N1–N2 are retained here as decision-crosswalk labels from the prior decision history; the current canonical standalone specification does not use those strings as section headings. Their operative clauses are explicitly identified in the table.
- L1 is quarantined from Batches 1–7. It remains an unresolved strategy-level H4 FVG 50% invalidation rule under base §2.4 and §11.1; it must not be silently converted into a structure-engine requirement.
- The test filenames are proposed deliverables, not claims that those test files already exist.

### 3.2 Cross-batch data-contract prerequisites (approved planning corrections)

The following dependencies are explicit prerequisites, not optional implementation conveniences. They are planning requirements derived from the approved specification and the read-only module-boundary review. Validate exact current signatures and call graphs when the relevant batch is separately authorized; do not assume these planning notes prove that implementation has already changed.

1. **Batch 1 — Swing schema and A1 token primitive:** Establish the complete Swing identity/timing schema before migrating consumers. Either migrate every consumer in ict_engine.py, fractal_engine.py, smt.py, trade_math.py and diagnostic scripts in the same batch, or retain read-only compatibility aliases `.index` → `.pivot_index` and `.time` → `.pivot_time`. Add the `FVG.rebalance_consumed` False → True write-once state primitive in Batch 1 so M1 mandatory promotion has its required state available. Batch 4 remains responsible for verifying the full permanent single-use lifecycle, including no reset after distal breach, through the typed provider/inversion path.
2. **Batch 2 — Displacement-leg schema and orchestration order:** Add `confirmed_index`, `start_pivot_index`, `end_pivot_index` and `magnitude` to the planned DisplacementLeg contract. In fractal_engine.py, establish `structure_state` via `analyze_market_structure()` before calling `build_dealing_range()`, and pass `structure_state.external_trend` plus the causal `decision_index` into range selection. During the read-only preflight, explicitly check for a circular dependency (for example, structure analysis itself requiring the dealing range); if one exists, stop and return the ordering question for design review rather than forcing this call order. For H4, fractal_descend() must independently run analyze_market_structure() on h4_df, then pass that H4 StructureState.external_trend into H4 build_dealing_range(); H4 must not use Daily strategy bias as the structure-engine tie-break input. This preserves the structure-first, range-second pipeline on Daily, H4 and M15 with no strategy-layer coupling. Remove the legacy `external_trend is None` → `legs[-1]` bias fallback; a displacement leg must not manufacture an external trend.
3. **Batch 3 — Typed liquidity-pool contract:** Change `find_nearest_liquidity_level()` to return a typed `LiquidityPool` carrying `id`, `price`, `kind` and `confirmed_index`. `detect_liquidity_sweep()` and its callers must pass the pool and `decision_index`, not a raw float and dataset-start index. `LiquiditySweep` must retain `sweep_index` and the confirmation index `sweep_index + 2`. Migrate the fractal_engine.py call path and pass UTC `decision_time` into the SMT caller; do not substitute an index such as `sweep.index` for the approved UTC decision-time contract.
4. **Batch 4 — Replace the actual live HTF consumer:** Replace fractal_engine.py active `validate_ob_htf_context()` call path with the unified typed `HTFPDArrayProvider` for FVG, OB, BB and MB. Verify both active consumers use the same provider state and that an empty typed-provider result never falls back to the legacy PD matrix.
5. **Batches 5–7 — Active qualification and isolated end-to-end boundaries:** Batch 5 must wire `check_run_displacement_quality()` into the active displacement evaluation path using prior Wilder ATR(14), retaining `DisplacementStatus.UNAVAILABLE_PENDING` and fail-closed behavior while numerical thresholds remain provisional. Batch 6 then connects MSS to the established structure, liquidity and displacement contracts. Batch 7 performs full prefix-invariance replay across ict_engine.py, fractal_engine.py, smt.py and trade_math.py, with MT5 and Telegram boundaries mocked in main.py tests; no live MT5 initialization/connection/data retrieval or Telegram sending is part of this plan.

These prerequisites prevent a later batch from silently changing an earlier batch data model. If read-only verification during an authorized batch shows a dependency differs from this plan, stop and record the discrepancy for review rather than making an unapproved cross-batch redesign.

## 4. Continuous test strategy

KT-006 is not deferred until Batch 7. Each batch must add or update its focused unit/regression tests and relevant cross-module checks as part of that batch. Batch 7 is the final end-to-end integration and acceptance stage.

1. **Batch 1 — Swing hierarchy and transitions:** strict geometric nesting, tier-specific confirmation timestamps, H2 write-once guards, A1 `rebalance_consumed` write-once primitive, mandatory M1 promotion, first-touch plateau anchor, external reset/rebuild, and compatibility/migration coverage for all Swing consumers and diagnostic scripts.
2. **Batch 2 — Dealing-range chronology:** interleaved bullish/bearish legs, complete DisplacementLeg schema, deterministic five-field ordering, decision-index eligibility, empty dealing range, structure-before-range orchestration, H4 parity, and no `legs[-1]` external-bias fallback.
3. **Batch 3 — Liquidity and SMT causality:** typed LiquidityPool identity/confirmation, decision-index sweep cutoff, LiquiditySweep dual indices, complete two-forward-candle rejection, prior-pool wick consumption, event-time trap/stop cutoffs, UTC decision-time handoff, UTC lookback/pairing, one-to-one reference pairing, and chronology.
4. **Batch 4 — HTF PD-array lifecycle:** live fractal_engine.py consumer replacement, typed provider coverage, shared consumer state, no legacy fallback, permanent single-use A1 FVG token (including no reset after distal breach), two-path rejection, distal invalidation, and Breaker/Mitigation classification.
5. **Batch 5 — Displacement and volatility:** active-path check_run_displacement_quality integration, prior-only Wilder ATR, warm-up/invalid-input failure, unavailable status fail-closed, and no provisional threshold treated as approved.
6. **Batch 6 — MSS and trend:** correct opposing sweep reference, inclusive structural origin, bounded latest-catalyst selection, FVG-independent MSS catalyst, and mirrored external trend transitions.
7. **Batch 7 — End-to-end causality:** full-pipeline replay and prefix-invariance checks, ensuring later data cannot alter earlier outputs across repaired modules; mock MT5/Telegram boundaries in main.py tests.

Each batch's tests must include focused unit cases, regression cases for known failure modes, relevant integration coverage, and explicit confirmation-time/causality assertions.

## 5. Completion and evidence criteria

A repair is not complete merely because code has changed. For each KT item, record:
- Approved specification clause(s) implemented.
- Exact source modules/functions changed.
- Direct regression tests added or updated.
- Relevant integration tests.
- Temporal-causality and confirmation-time checks, where applicable.
- Test execution result and evidence.
- Whether compliant behavior (especially KT-010) remains preserved.
- Final disposition: resolved, deferred, or blocked, with rationale.

Keep the audit register as the authoritative issue tracker; this map is the coordination and test-planning companion.

## 6. Open decisions and blockers

The displacement architecture and fail-closed disposition are approved, but the numerical measurement contract remains open. Outstanding details include:
- Exact numerical thresholds and timeframe-specific values.
- Precise single-candle body/range measurement.
- Multi-candle leg boundaries, direction, and aggregate measurement.
- Formal valid-true-range and ATR warm-up conventions beyond the approved prior-Wilder-ATR initialization rules, where implementation details still need specification.

Other known open item:
- L1 H4 FVG 50% invalidation rule remains open.

Do not invent defaults or silently close these decisions during implementation. Resolve them through an explicit design decision and specification amendment before any dependent behavior is treated as fully specified.

## 7. Next planning checkpoint

Before any code authorization, perform a read-only dependency review against the actual module boundaries and current implementation. Confirm:
- Which modules own each contract and which consumers depend on them.
- Whether the proposed order has hidden import, data-model, or lifecycle dependencies.
- Whether any repair must be split into smaller safe increments.
- Which test fixtures/helpers can be shared without coupling unrelated tests.
- Which open decisions block implementation versus only block final qualification.

This review is planning/read-only. It does not authorize source or test changes, test execution, Git operations, MT5 access, Gate B, or Stage 2.


## 8. Freeze and execution authorization record

**Status: FROZEN - OFFICIAL EXECUTION BLUEPRINT**  
**Approved by Kaito:** 2026-11-25

### 8.1 H4 orchestration contract - APPROVED AND LOCKED

In fractal_descend(), H4 must run analyze_market_structure(h4_df, h4_swings, h4_fvgs) to establish its own H4 StructureState before H4 dealing-range construction. Pass that H4 state's external_trend to build_dealing_range(). Do not pass Daily strategy bias as the structure-engine trend tie-break input. Daily, H4 and M15 follow the same structure-first, range-second pipeline. This is a timeframe-local structural contract and introduces no strategy-layer dependency.

### 8.2 Seven-batch sequence - FROZEN

The seven batches and their scope, sequencing, prerequisites, traceability and continuous test obligations in Sections 2-5 are the official implementation baseline. Preserve the KT issue IDs and approved design contracts. A discrepancy requiring work outside the active batch must stop for review; do not silently expand scope.

### 8.3 Batch 1 authorization and completion — ACCEPTED

Kaito authorized Batch 1 on 2026-11-25 and subsequently accepted it after its dedicated and cumulative verification. Its approved scope was KT-013, KT-010, KT-009; C1, C2, H2, M1, L2, A3, N2; the A1 `FVG.rebalance_consumed` write-once state primitive; Swing consumer compatibility/migration and verification; and dedicated Batch 1 unit/regression tests for KT-006.

Batch 1 is complete and accepted. The subsequent Batches 2–7 were separately authorized and accepted; see §9. The seven-batch blueprint remains frozen. No further implementation, Git mutations, live MT5 execution/data retrieval, Gate B or Stage 2 is authorized by this acceptance record. Preserve all pre-existing user changes and unrelated untracked files.

**Freeze note:** Any later change to the blueprint's scope or sequencing requires explicit Kaito approval and a recorded amendment.


## 9. Stage 1.1 implementation and formal acceptance record

**Status: ACCEPTED & CLOSED by Kaito — 2026-11-25**

Kaito formally accepted all seven implementation batches on 2026-11-25. The accepted scope is the frozen seven-batch blueprint in §§2–5, including the approved cross-batch dependencies and the H4 structure-first/range-second orchestration contract.

### 9.1 Final designated regression evidence

The seven designated batch suites were run together and passed:

| Batch | Test suite | Passed |
|---|---|---:|
| 1 | `forex-ict/tests/test_batch1_structure.py` | 19 |
| 2 | `forex-ict/tests/test_batch2_dealing_range.py` | 17 |
| 3 | `forex-ict/tests/test_batch3_liquidity_smt.py` | 22 |
| 4 | `forex-ict/tests/test_batch4_htf_provider.py` | 20 |
| 5 | `forex-ict/tests/test_displacement_and_atr_safety.py` | 11 |
| 6 | `forex-ict/tests/test_batch6_mss.py` | 12 |
| 7 | `forex-ict/tests/test_batch7_e2e_causality.py` | 10 |
| **Total** | **Seven designated suites** | **111 / 111** |

Batch 7's dedicated result was **10/10 passed**. The combined Batches 1–7 regression result was **111 passed in 2.03s** (exit code 0). This is the designated seven-suite regression, not a claim that the entire repository test suite was run.

Additional recorded checks: `py_compile` for the Batch 7-touched Python modules/tests passed; core imports passed; `git diff --check -- ict_engine.py fractal_engine.py` passed. No source or test edits occurred after the final regression run; this acceptance record is the subsequent documentation-only update.

### 9.2 KT-001–KT-015 acceptance disposition

Kaito accepted the frozen audit register with direct passing test evidence recorded for all 15 IDs:

- **KT-001:** Batch 6 sweep-only MSS and Batch 7 bearish distinct broken-swing, structural-origin, and opposing-sweep references.
- **KT-002:** Batch 6 bounded catalyst lookback/window tests; Batch 7 latest eligible sweep and inclusive origin-boundary tests.
- **KT-003:** Batch 4 historical HTF interaction/rejection and lifecycle validity tests.
- **KT-004:** Batch 4 typed-provider/consumer tests and Batch 7 legacy-fallback retirement guard.
- **KT-005:** Batch 5 prior-Wilder-ATR, invalid/unavailable input and fail-closed active-path tests. Numerical thresholds and remaining leg measurement are deliberately OPEN; the fail-closed architecture is accepted, not numeric qualification.
- **KT-006:** Seven designated batch suites and end-to-end integration coverage; 111/111 passed.
- **KT-007:** Batch 6 external MSS/CHOCH classification and Batch 7 same-direction external BOS continuation.
- **KT-008:** Batch 6 MSS catalyst qualification without mandatory FVG.
- **KT-009:** Batch 1 external reset, pointer clearing and fresh structure rebuild tests.
- **KT-010:** Batch 1 first-touch plateau anchor and single-pivot invariant preserved and tested; compliant invariant, not a defect.
- **KT-011:** Batch 3 event-confirmation cutoffs for equal-level trap/stop inputs.
- **KT-012:** Batch 5 prior-only Wilder ATR, warm-up and invalid/zero-input fail-closed tests.
- **KT-013:** Batch 1 geometric hierarchy, FVG_REBALANCE promotion and write-once tier-confirmation metadata.
- **KT-014:** Batch 2 chronological displacement-leg selection and deterministic tie-break tests.
- **KT-015:** Batch 3 typed-pool confirmation, decision-index cutoff, two-candle sweep confirmation and prior-mitigation exclusion.

### 9.3 Batch 7 causal-replay acceptance detail

Batch 7 included truncated-versus-extended prefix-invariance checks across confirmed swings/tier state, FVGs, structure events, dealing range, typed liquidity lookup/sweeps, SMT, HTF PD-array lifecycle, CISD events and Order Block lifecycle. The replay exposed a future-candle leak in `identify_order_blocks_from_cisd()`; its `decision_index` cutoff now bounds CISD eligibility and OB mitigation/invalidation scans to the evaluation point. This prevents later candles from changing the historical OB lifecycle snapshot.

The `main.run_once()` integration test used mocked data/model/chart/Telegram boundaries. The H4 orchestration test exercised the timeframe-local structure-first/range-second contract. No live MT5, Telegram network action, Gate B or Stage 2 execution occurred.

### 9.4 Explicitly open and quarantined items

Acceptance does not close, infer, or authorize implementation of these items:

1. **KT-005 / §11.3 — Numerical displacement contract:** `DisplacementStatus.UNAVAILABLE_PENDING` remains fail-closed. The 70% body and 1.5 × ATR(14) values remain provisional, not approved thresholds. Exact timeframe-specific thresholds, single-candle measurement, multi-candle leg boundaries/aggregate measurement, and remaining valid-TR/ATR conventions require explicit Kaito approval.
2. **L1 / §11.1 — Strategy layer:** H4 FVG 50% consequent-encroachment invalidation (whether mandatory and which closed timeframe controls it) remains unresolved. The other outstanding strategy parameters listed in §11.1 also remain open; no strategy defaults are inferred by this acceptance.

### 9.5 Repository and execution guardrails

For the accepted seven-batch phase: zero Git mutations, zero live MT5 calls, zero Gate B execution and zero Stage 2 activity. Pre-existing dirty and untracked repository work was preserved. The designated regression excluded the live-data test `test_mt5_data.py` and Gate B test `test_stage_1_1d_gate_b.py`; neither was executed.

This acceptance record is documentation of completed, Kaito-authorized work. It does not authorize Git staging/commits, further source/test edits or execution, MT5 access, Gate B, Stage 2, or work on the open §11.1/§11.3 contracts. Any next phase requires separate explicit Kaito authorization.

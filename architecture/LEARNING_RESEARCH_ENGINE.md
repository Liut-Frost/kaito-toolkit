# Kaito Learning & Research Engine

| Field | Value |
|---|---|
| Document ID | `kaito-learning-research-engine` |
| Version | `0.2.0` |
| Status | **PROPOSED ARCHITECTURE — NOT STRATEGY AUTHORITY — NOT EXECUTION AUTHORIZATION** |
| Date | 2026-12-27 |
| Review | Independent read-only Grok review completed 2026-12-27; approved corrections incorporated |
| Authority | Subordinate to `strategy/KAITO_BASELINE_SPEC.md` v1.1.7 |
| Scope | Architecture, data contracts, governance, validation and staged implementation plan |

> This document describes a proposed research system. It does not amend the approved trading strategy, establish new entry rules or numeric thresholds, authorize a market-data connection, or grant order permissions. Only separately approved decisions can change those boundaries.

## 1. Purpose

Kaito must become more than a deterministic implementation of today's approved rules. It should learn from actual trading evidence, discover where performance changes across market conditions, challenge assumptions, and propose improvements supported by reproducible experiments.

That learning capability must not weaken the deterministic baseline. The system therefore separates:

- **Baseline decisioning:** applies approved rules to closed, causally available evidence. Its output must be reproducible and auditable.
- **Research:** studies historical and incoming evidence, estimates patterns and generates hypotheses. Its output is advisory until it passes validation and governance.
- **Policy and authorization:** controls whether a research finding can become a candidate strategy version, an approved baseline change, or a separately authorized execution capability.

Research must never silently rewrite the baseline, promote its own model, or grant itself execution permissions.

## 2. Architecture at a glance

```mermaid
flowchart TD
  A["Intended approved source direction<br/>MT5 MCP + accepted journal evidence"] --> B["Evidence vault<br/>raw, immutable, provenance"]
  B --> C["Normalization & quality"]
  C --> D["Event and setup reconstruction"]
  D --> E["Features, labels & datasets"]
  E --> F["Research & model laboratory"]
  F --> G["Experiment registry"]
  G --> H["Chronological validation"]
  H --> I["Shadow evaluation"]
  I --> J["Policy governor"]
  J -->|owner-approved version| K["Versioned strategy candidates"]
  K --> L["Deterministic Tier 0 baseline"]
  L --> M["Separate authorization boundary"]
  J -->|reject / revise| F
  H -->|fail| F
  M -. "separately authorized demo only" .-> N["Demo evaluation"]
  N --> J
```

The diagram shows logical boundaries, not implemented integrations. In particular, the repository does not yet contain a verified MT5 MCP ingestion pipeline or a complete historical trade evidence dataset.

## 3. Architectural layers

| Layer | Responsibility | Required output |
|---|---|---|
| 1. Evidence ingestion | Acquire approved closed market data and actual trade/journal records. Preserve source identity and retrieval metadata. | Immutable raw evidence batches |
| 2. Normalization and quality | Normalize symbols, timeframes, UTC timestamps, prices, quote sides and record identities. Detect gaps, duplicates, conflicts and incomplete intervals. | Validated canonical records plus explicit quality findings |
| 3. Event reconstruction | Reconstruct what was knowable at each historical time: pools, liquidity events, displacement observations, FVGs, setup states, entry opportunities and invalidations. | Time-indexed event ledger |
| 4. Feature and label generation | Derive features only from information available at the prediction timestamp. Label setup quality, trade outcome and execution outcome separately. | Versioned feature and label datasets |
| 5. Research laboratory | Train interpretable models, discover clusters/regimes, test hypotheses and compare against simple baselines. | Reproducible experiment candidates |
| 6. Experiment registry | Record data versions, code/model versions, parameters, hypotheses, metrics, splits and results. | Auditable experiment record |
| 7. Validation | Test chronological generalization, leakage resistance, cost realism, robustness, uncertainty and risk. | Validation report and explicit pass/fail/insufficient-evidence status |
| 8. Shadow evaluation | Run a frozen candidate alongside the approved baseline without controlling orders or changing baseline outputs. | Prospective, timestamped shadow evidence |
| 9. Policy governor | Compare candidate evidence with the current baseline and enforce promotion, rejection, rollback and approval rules. | Recommendation and versioned decision record |
| 10. Authorization boundary | Keep research, signal generation, demo execution and live execution as distinct permissions. | Explicitly scoped capability decision |

## 4. Evidence model

### 4.1 Preserve all relevant observations

The evidence set must not be composed only of executed or winning trades. It must retain:

- Winners and losers.
- Valid setups that were missed or not executed.
- Invalidated or failed setups.
- No-trade observations where conditions were evaluated but no eligible setup existed.
- Partial, ambiguous or incomplete records, marked as such rather than silently discarded.

This prevents survivorship bias and helps Kaito learn both when a setup works and when it should be avoided.

### 4.2 Keep three outcomes separate

| Dimension | Question | Examples of evidence |
|---|---|---|
| Setup quality | Was the market setup structurally valid and what was its quality at the decision time? | Context, liquidity event, delivery, structure, FVG, session eligibility, invalidation |
| Trade outcome | What happened after a valid opportunity, independent of execution quality? | Favorable/adverse excursion and time to outcome, using only the approved stop anchor (`K-ANCHOR-01`) and a 1:3 target derived from a valid quote. Enforce the structural 10-pip, buffer 5-pip and total 15-pip maxima; reject a 25-pip total and the unapproved `0.0004` shortcut. Missing canonical pip-size metadata fails closed (`pip_metadata_unavailable`); never infer pip size. |
| Execution quality | How well did the actual order process capture the opportunity? | Fill, spread, slippage, delay, rejection, partial fill, missed fill |

A losing trade is not automatically a poor setup. A profitable trade is not proof that the setup was valid. A good setup can have poor execution, and good execution can still produce a losing outcome.

### 4.3 Immutable provenance

Each raw record and derived dataset must carry enough metadata to reproduce its origin:

- Stable record ID and source system.
- Symbol, timeframe, price-side convention and timestamp convention.
- Event time and availability time as separate fields where relevant.
- Retrieval or ingestion time.
- Original source reference and content checksum.
- Normalization, reconstruction, feature and label schema versions.
- Quality status and known omissions.

Never overwrite original evidence with corrected or normalized values. Corrections create a new version linked to the original. Conflicting records remain visible and are quarantined until reconciled.

### 4.4 Missing evidence is not a negative label

Unknown, unavailable, ambiguous and not-applicable are distinct states. Do not infer a losing trade from a missing result, a missed setup from missing screenshots, or a valid FVG from incomplete candles. Dataset builders must exclude or separately model unresolved labels, with exclusion counts reported.

## 5. Phase 1: mastery within approved ICT/SMC

The first proving ground is the current approved baseline, not an unrestricted strategy search.

The canonical sequence remains:

**Liquidity sweep → displacement → fair value gap → entry at the exact 50% FVG midpoint.**

The research system should learn to reconstruct and evaluate this sequence using the approved rule IDs in `strategy/KAITO_BASELINE_SPEC.md` v1.1.7. It should identify which contextual and delivery conditions are associated with stronger or weaker outcomes, where setups fail, and which opportunities were missed.

Current scope constraints:

- EURUSD and GBPUSD are the traded instruments.
- DXY is context only; its approved source and calculation remain unresolved.
- JPY basket, gold and NAS100 remain excluded.
- FVG remains the entry mechanism. An order block does not replace it.
- Displacement confirms the move. The 70% body and 1.5× prior Wilder ATR(14) figures are provisional calibration screens, not production qualification thresholds or a new owner decision. Calibration timeframes are H4, M15, M5 and M3; Daily cannot borrow those thresholds. Production qualification remains a calibration dependency and Tier 0 must fail closed while it is pending.
- CISD is not a Tier 0 entry gate. The M5 CISD linker and M3 refinement are subordinate, owner-approved historical scope under section 3.8 of the canonical specification; `X-CISD` remains non-baseline. Research must not promote them into the entry sequence or treat them as new hypotheses.
- Session and rollover constraints remain blocked where their exact clocks are unresolved.

The research engine may measure, compare and challenge assumptions. It may not invent missing session clocks, displacement thresholds, FVG age limits or other strategy rules.

Historical reconstruction must bind to the resolved v1.1.7 contracts: `U-TF-SEQ`, `K-POOL-01`, `K-RAID-01`, `K-CAUSAL-01` and the approved FVG/quote rules. This includes exact M1 continuity, fail-closed known gaps, atomic same-close batches, prefix replay, wick-to-wick FVG bounds and Bid/Ask-aware entry eligibility. An OHLC wick through the FVG midpoint is not proof of a fill. These resolved liquidity-tier rules do not resolve `U-TIER-ENUM`.

## 6. Learning methods

Use the simplest method that can answer the research question reliably.

### 6.1 Supervised learning

Train on reconstructed, time-indexed examples to estimate clearly defined targets, such as setup-quality classes or conditional outcome distributions. The target must be defined before training. Features must be available at the prediction time.

### 6.2 Unsupervised discovery

Use clustering and dimensionality reduction to explore recurring setup shapes, volatility conditions and market regimes. A discovered cluster is a research observation, not automatically a tradable strategy or a new rule.

### 6.3 Interpretable starting models

Proposed initial comparisons:

1. A transparent statistical baseline such as logistic regression for a clearly defined classification target.
2. A tree-based model such as gradient-boosted trees for nonlinear interactions, compared against the simple baseline.
3. Clustering for exploratory regime and setup-family discovery.

These are non-binding research options, not an approved technology commitment or implementation target. Defer model-family and library selection until representative, causally reconstructed datasets and trustworthy labels exist. Model complexity must earn its place through out-of-sample improvement, calibration, stability and explainability. Do not begin by training a large neural network on raw candles before trustworthy labels and simple baselines.

### 6.4 Reinforcement learning

Reinforcement learning is a non-binding, later research possibility only after a trusted simulator exists and a separate owner decision approves exploring it. It must account for market costs, order constraints and realistic execution. It is not an initial training method and must never learn by experimenting on a live account.

## 7. Validation and experiment discipline

A model that performs well on randomly shuffled historical data may simply have learned information from the future. Kaito must evaluate in chronological order.

Required controls:

- Chronological train, validation and untouched test periods.
- Walk-forward evaluation across multiple time windows.
- Feature and label timestamps that prevent future information leaking into past predictions.
- Purging or embargo where overlapping outcomes or label horizons can leak across splits.
- Baseline comparisons, including a simple non-ML benchmark and the approved deterministic baseline where applicable.
- Realistic spread, commission, slippage, latency and fill assumptions, with assumptions stated and sensitivity-tested.
- Performance by instrument, timeframe, session, volatility/regime and setup family where sample size permits.
- Drawdown, tail loss, exposure and risk measures alongside return or classification metrics.
- Calibration, uncertainty intervals and sample counts; do not present a point estimate without its evidence volume.
- Multiple-testing controls and a record of all attempted hypotheses, including failed experiments.
- A clear distinction between insufficient evidence and a negative result.

No universal minimum sample size, win rate, profit factor, Sharpe ratio, drawdown cap or promotion threshold is established here. Those gates require explicit owner decisions after the data and evaluation design are understood.

## 8. Research-to-policy lifecycle

1. **Hypothesis:** state the question, rationale, target, expected mechanism and potential failure modes.
2. **Registration:** freeze the dataset version, split plan, features, target definition, model family and evaluation metrics before viewing final test results.
3. **Training:** produce a versioned model and reproducible training record.
4. **Independent validation:** evaluate on untouched chronological data and realistic cost assumptions.
5. **Shadow mode:** run a frozen candidate prospectively beside the baseline. It may observe and recommend, but cannot alter baseline outputs or submit orders.
6. **Controlled demo evaluation:** this is a future, separate evaluation stage and is not included in the current development/verification/backtesting authorization. The current local gateway can verify and backtest within its approved scope, but its `order` and `modify` operations fail closed and do not call the transport. Any future demo-evaluation run requires a separate owner approval, verified demo identity, bounded scope and audit logs. Research/model services receive no gateway or execution credentials. Demo results do not imply live permission.
7. **Owner review:** present evidence, limitations, trade-offs, uncertainty and rollback plan. The owner decides whether a candidate is promoted.
8. **Versioned promotion:** approved changes become a new strategy/model version with traceability to the previous version and the supporting experiment.
9. **Monitoring and rollback:** monitor drift, data quality and performance decay. A candidate can be suspended or rolled back without rewriting historical records.

No model may promote itself. Model releases and strategy releases are separate version streams: approving a model for advisory or shadow use does not change the strategy baseline. Any change to baseline rules or deterministic gate behavior requires a separate owner-approved amendment to the canonical strategy specification, with rule-ID traceability and regression evidence. No research result may directly mutate that specification.

## 9. Two-stage strategic scope

### Phase 1 — prove competence in ICT/SMC

Kaito must demonstrate reliable historical reconstruction, correct causal timing, meaningful setup-quality evaluation, robustness across varied market conditions, and sustained prospective shadow evidence. Progression to controlled demo evaluation requires a separate gate. A short profitable period is not sufficient evidence.

### Phase 2 — earn independent strategy research

After Phase 1 gates are met and the owner separately approves expansion, Kaito may investigate approaches beyond ICT/SMC. This is a future option, not a current build target or standing authorization. Any such hypotheses must use the same evidence discipline, chronological validation, cost realism, risk controls and governance. ICT/SMC is the proving ground, not a permanent boundary.

The exact duration, sample requirements and quantitative promotion thresholds are open owner decisions; none are invented here.

## 10. Permissions and safety boundaries

| Capability | Proposed default |
|---|---|
| Read approved historical evidence | Allowed within granted data scope |
| Reconstruct events and train research models | Allowed offline on versioned datasets |
| Recommend a strategy change | Allowed, with evidence and uncertainty |
| Change canonical baseline rules | Not allowed without owner approval |
| Promote a model or strategy version | Not allowed without owner approval |
| Demo execution | Owner authorization covers controlled demo use for development, verification and backtesting only, subject to verified demo identity, bounded scope and audit logs. The current gateway blocks `order` and `modify` before transport; this document does not change that implementation. Research services remain read-only. A separate future demo-evaluation stage requires separate owner approval. |
| Live execution | Not authorized by this document; requires a separate future decision |

Research components must not hold `MT5_MCP_TOKEN`, broker credentials or order-submission tools. The local gateway has three distinct authority scopes in the canonical specification; research identity (`K-AUTH-01`), verification/backtest authority (`K-AUTH-02`) and separately issued demo execution authority (`K-AUTH-03`) must not be conflated. The currently configured demo identity is Exness (KE) Limited / `ExnessKE-MT5Trial10`; JustMarkets demo is not a configured gateway identity. The current gateway blocks `order` and `modify` before transport. A demo permission is not a live permission. The existing gateway remains a separate boundary and is not expanded by this architecture proposal.

## 11. Proposed module boundaries

The following is a conceptual target layout, not a statement that these modules exist. Research and reconstruction must not treat legacy `fractal_descend` logic, `session_filter.py` clocks, TwelveData, `data_fetch.compute_synthetic_dxy`, or direct `MetaTrader5` imports under `forex-ict/scripts` as approved evidence or baseline teachers. `K-DATA-01` makes MT5 MCP the sole approved market-data direction; `K-FAIL-04` prohibits synthetic DXY from baseline calculation. Legacy implementations may be inspected for migration context only, never silently used to generate training labels or production signals.

| Proposed area | Responsibility |
|---|---|
| `kaito_evidence/` | Source adapters, immutable raw records, provenance, quality checks |
| `kaito_reconstruction/` | Historical event replay, setup reconstruction and causal availability |
| `kaito_datasets/` | Feature definitions, labels, dataset snapshots and split generation |
| `kaito_research/` | Baselines, supervised models, clustering, regime analysis and hypotheses |
| `kaito_experiments/` | Experiment registration, artifact references, metrics and reproducibility |
| `kaito_validation/` | Walk-forward evaluation, cost models, robustness and leakage checks |
| `kaito_governance/` | Candidate review, approvals, version promotion, drift and rollback records |

Keep the current `kaito_baseline/` package deterministic and strategy-authoritative only through the canonical specification. Research modules may consume its outputs and source rule IDs; they must not import research predictions as hidden baseline gates. Keep `kaito_execution/` isolated from evidence ingestion and model training.

## 12. Current repository evidence and gaps

The following distinction is important: an implemented primitive is not the same as an end-to-end research capability.

| Capability | Repository evidence | Current status |
|---|---|---|
| Canonical strategy authority | `strategy/KAITO_BASELINE_SPEC.md` v1.1.7 | Exists; remains authoritative |
| Rule-to-code traceability | `strategy/TRACEABILITY.md` | Exists but is stale relative to the new causal baseline implementation: its Stage 2A / `K-CAUSAL-01` status does not yet reflect `kaito_baseline` modules and focused tests. Update it as a separate traceability task; do not mistake documentation lag for missing code. |
| Causal bars, clocks, coverage and symbols | `kaito_baseline/bars.py`, `clock.py`, `coverage.py`, `symbols.py` | Foundation modules exist |
| Pool, delivery, gap and Tier 0 primitives | `kaito_baseline/pools.py`, `delivery.py`, `gaps.py`, `tier0.py` | Modules exist; they evaluate caller-supplied facts and do not independently detect pools/zones from market history. Production displacement qualification remains pending and Tier 0 fails closed while it is pending. |
| Causal Tier 0 coordinator | `kaito_baseline/pipeline.py` | Pipeline implementation and focused tests exist; not an MT5 ingestion or full historical reconstruction system |
| Market-data direction | Baseline spec section 3.7 / K-DATA-01 | MT5 MCP is the sole approved direction; TwelveData is legacy and not approved |
| Verified MT5 MCP history ingestion | No MCP client or verified history reader/sample was found in this repository's Python code; `live_history` remains `not_measured` | Missing; approved source direction is not an implemented ingestion pipeline |
| Actual trade and context evidence | Stage A inventory: 137 Notion MT5 journal position records accepted as real journal evidence regardless of `TEST` wording; account split is Exness demo 3, FundedNext funded 17, JustMarkets demo 109 and The5ers evaluation 8. All 137 lack recorded R-multiples. Grimoire has 32 dated entries; Discord archive has 1,733 messages and 1,365 chart attachments. The scrubbed provider fixture contains 26 mapped positions / 52 deal rows and is a derived subset, not the original exports. | Partial evidence exists. Journal acceptance does not prove broker origin or completeness. Original provider workbooks/statements, account identity source references, cross-source linkage and normalized archive remain gaps. Missed/no-trade observations must be reconstructed from journal/Discord context, not inferred from absent MT5 positions. |
| Historical event and setup reconstruction dataset | No completed dataset is established | Missing |
| Feature and label registry | Not present as a research subsystem | Missing |
| Experiment registry and model artifacts | Not present as a research subsystem | Missing |
| Chronological ML validation and shadow runner | Not present as a research subsystem | Missing |

Stage A's initial read-only inventory is documented in `architecture/HISTORICAL_EVIDENCE_INVENTORY.md`. Ignore `TEST` wording as a classification rule: all 137 Notion MT5 journal records are accepted as real journal evidence per the user's instruction, with original titles retained only as source metadata. Keep the separate `Backtest Trade Journal — 100 Trades` dataset and `synthetic_journal.db` excluded from actual-trade evidence. The scrubbed 26-position/52-deal fixture is parser/reconciliation evidence, not original broker history. Before admission to a versioned training dataset, preserve raw records and reconcile provider/account identity, completeness, timezones, symbol mappings and execution lineage where source artifacts permit. These verification gaps do not invalidate the journal classification. A journal or execution gateway does not mean the research data pipeline is ready.

## 13. Staged implementation roadmap

| Stage | Deliverable | Exit evidence |
|---|---|---|
| A. Evidence inventory | Initial read-only source catalogue and data-quality report | **Initial pass completed 2026-12-27** in `architecture/HISTORICAL_EVIDENCE_INVENTORY.md`; source families/counts and major gaps recorded. Remaining work: locate/obtain original provider workbooks, reconcile statements/account identity, build cross-source linkage and confirm source-level completeness. No evidence admitted to training. |
| B. Canonical evidence contracts | Versioned schemas for bars, quotes, trades, screenshots/setup references and execution events | Schema tests, round-trip tests, duplicate/conflict handling and immutable source linkage |
| C. Historical reconstruction | Causal replay and setup/event ledger for the approved ICT/SMC baseline | Prefix-replay invariance, availability-time tests, manual spot-checks against source evidence |
| D. Dataset and label factory | Versioned feature/label definitions and chronological dataset snapshots | Leakage tests, label audit, class balance and exclusion report |
| E. Research baseline | Simple supervised and unsupervised experiments | Reproducible training, baseline comparison and documented limitations |
| F. Validation harness | Walk-forward evaluation, realistic cost assumptions and robustness reports | Independent test evidence, leakage checks, uncertainty and risk reporting |
| G. Shadow engine | Frozen prospective candidate beside deterministic baseline | Timestamped predictions, no baseline mutation, drift and data-quality monitoring |
| H. Controlled demo gate | Future demo evaluation, only after a separate owner approval; not covered by the current development/verification/backtesting authorization | Verified demo identity, bounded permissions, audit logs and an owner-approved test plan. Current gateway `order`/`modify` remain fail-closed. |
| I. Promotion governance | Versioned strategy/model review and rollback process | Explicit owner decision, traceability, reproducible artifact and rollback evidence |

Stages are gated. Do not start model training before evidence contracts, historical reconstruction and label integrity are credible. Do not begin shadow evaluation before chronological validation. Do not begin demo evaluation without separate authorization.

## 14. Open decisions register

These items remain unresolved and must not be filled by implementation guesses:

- Exact approved London and rollover clock bounds (`U-LONDON`, `U-ROLLOVER`).
- DXY source, symbol and calculation (`U-DXY`).
- Swing-tier enumeration (`U-TIER-ENUM`), SMT divergence price-comparison rule (`U-SMT-TEST`), and the separately unresolved KT-009 and KT-011 rule text.
- FVG maximum age, canonical pip-size source, and a default buffer value within the approved 5-pip maximum.
- The unresolved transitions and definitions retained by the canonical specification: `U-M1-TRANSITION`, `U-COLDSTART`, and `U-KT014`.
- Any minimum sample size or quantitative promotion threshold, and required duration/breadth of shadow evidence.
- Storage format, experiment-artifact retention policy, simulator fidelity and future demo-evaluation criteria.
- Whether and when Phase 2 independent strategy research is approved.

Production displacement qualification is a calibration dependency, not an additional owner-decision item. The 70% body and 1.5× ATR(14) figures remain provisional calibration screens only. `U-TF-SEQ` is resolved and must not be re-opened; it does not resolve `U-TIER-ENUM`.

## 15. Risk register

| Risk | Failure mode | Required mitigation |
|---|---|---|
| Look-ahead leakage | Future bars or outcomes enter past features | Availability-time contracts, chronological splits and automated leakage tests |
| Survivorship / selection bias | Only executed or winning trades are retained | Include losers, missed setups, invalidations and no-trade observations |
| Label leakage | Outcome information contaminates setup-quality labels | Separate targets and freeze labels at defined horizons |
| Overfitting / multiple testing | Repeated experiments exploit historical noise | Register hypotheses, preserve failed trials, untouched tests and independent review |
| Regime shift | A once-useful model degrades as conditions change | Regime reporting, drift monitoring, shadow evaluation and rollback |
| Unrealistic execution | Backtest assumes fills or costs that cannot occur | Bid/Ask-aware fills, costs, slippage and sensitivity analysis |
| Data integrity | Duplicates, timezone errors or source revisions distort results | Immutable source records, checksums, quality gates and explicit conflict handling |
| Feedback loop | Model recommendations alter the data used to validate them | Freeze candidate versions, maintain baseline comparison and separate research from execution |
| Authority drift | A model or code path silently changes approved strategy | Canonical spec, rule-ID traceability, owner approval and versioned promotion |
| Permission escalation | Research obtains order authority | Separate credentials, services and permissions; explicit demo/live gates |

## 16. Design principles

1. Evidence before models.
2. Causality before predictive performance.
3. Preserve raw records; version every transformation.
4. Measure setup quality, trade outcome and execution quality separately.
5. Prefer interpretable models until complexity proves necessary.
6. Treat unknown as unknown; never manufacture certainty.
7. A research finding is a proposal, not a rule.
8. The approved baseline remains deterministic and reproducible.
9. Demo and live execution are separate from learning and require separate authorization.


## 17. Source references

- `strategy/KAITO_BASELINE_SPEC.md` v1.1.7 — canonical strategy authority, especially sections 3.7, 3.8, 4, 5 and 5.1–6.
- `strategy/TRACEABILITY.md` — rule-to-code evidence and implementation boundaries; amendment 1.1.7 is recorded here, not as a numbered section of the canonical specification.
- `kaito_baseline/coverage.py` — current coverage representation and unmeasured live-history status.
- `kaito_baseline/pipeline.py` — deterministic Tier 0 orchestration and causal stage outcomes.
- `kaito_baseline/causal.py`, `bars.py`, `clock.py`, `pools.py`, `delivery.py`, `gaps.py`, `tier0.py` — current baseline primitives and unresolved qualifications.
- `kaito_execution/` — separate execution boundary; not a research interface.

**End of proposed architecture.**
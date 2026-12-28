# Kaito Toolkit

Kaito Toolkit is the research and engineering workspace for an evidence-driven trading system. The approved methodology is documented separately from implementation. Code is not strategy authority.

## Current project status

- **Canonical strategy authority:** [Kaito Baseline Specification](strategy/KAITO_BASELINE_SPEC.md) and its [traceability register](strategy/TRACEABILITY.md).
- **Learning direction:** [Kaito Learning & Research Engine](architecture/LEARNING_RESEARCH_ENGINE.md). Phase 1 is reproducible competence within the approved ICT/SMC methodology. Broader strategy discovery is a later gate, not current scope.
- **Historical evidence:** [Historical Evidence Inventory](architecture/HISTORICAL_EVIDENCE_INVENTORY.md).
- **January 3 EURUSD/DXY case:** [SMT case addendum](architecture/SMT_CASE_JAN03_EURUSD_DXY_ADDENDUM_2026-12-27.md).

## Important implementation boundaries

- The legacy scanner in `fractal_engine.py` is not the canonical Tier 0 detector. Its order-block/CISD observations are not an approved FVG 50% entry.
- The legacy order-block stop and 4H swing-target route is quarantined. `trade_math.build_trade_plan` returns a non-executable result; `ict_engine.compute_structural_sl` raises `LegacyStopQuarantined`.
- `kaito_baseline/` contains the causal, time-aware baseline research components. It does not imply that the complete production strategy is qualified or that performance has been demonstrated.
- `kaito_execution/` contains a fail-closed demo gateway boundary. It is not a broker transport, does not calculate position size, and does not authorize live execution.
- The MT5-native MCP route is the only approved Kaito project market-data direction. A complete in-repository MT5 reader or verified live history warehouse is not claimed here.
- TwelveData and synthetic DXY references in legacy modules are historical implementation only, not approved project data sources. Do not use them as the Kaito market-data pipeline.
- No live trading is authorized. A demo gateway boundary is not an order authorization.

## Repository layout

| Path | Purpose |
|---|---|
| `kaito_baseline/` | Causal bars, clocks, coverage, pool and baseline pipeline components |
| `kaito_execution/` | Fail-closed demo execution boundary |
| `strategy/` | Canonical strategy specification and traceability |
| `architecture/` | Research architecture, evidence inventory and case records |
| `tests/` | Baseline, causal, execution and legacy-quarantine tests |
| `*.pine` | Historical TradingView Pine Script modules |
| Legacy root modules | Existing ICT/SMC scanner and alerting code; not Tier 0 authority |

## Development

Use an isolated Python environment and install the project dependencies from `requirements.txt`. The test suite uses `unittest`-compatible test cases and can be run from the repository root:

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

The repository boundary test expects a clean tracked Git working tree. Run the suite after committing or in a clean checkout to exercise that assertion.

## Research evidence location

Large source exports, original Discord chart attachments, OCR outputs and immutable pipeline runs are maintained separately in the local Kaito Research Workspace. They are intentionally not duplicated into this source repository. The tracked architecture inventory records their scope, provenance and current conclusions without importing raw private source archives.

## Safety principle

Fail closed when an approved rule, source, clock, identity or required evidence is unresolved. Do not infer a strategy rule from existing code, convert missing evidence into a negative label, or promote a research observation into an execution decision.

## Research feature engine

The conditionally accepted research-only causal OHLC / ICT-SMC / SMT feature engine is maintained in the kaito_research/features package. It is not a trading model, entry engine, or order engine. See the research integration note and independent acceptance audit under architecture/.

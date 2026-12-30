# Kaito Multi-Broker Analysis Checkpoint — 2026-12-30

## Completed
- Exness and JustMarkets use a shared profile-driven MT5 FVG-analysis entry point.
- Broker identity, raw symbol, normalized symbol, server-time offset evidence, and bar IDs remain feed-specific.
- Both feeds use continuous-run segmentation; market gaps are not bridged or interpolated.
- Terminal identity checks fail closed when the selected MT5 terminal does not match the requested broker profile.
- FVG lineage batch processing uses a range-indexed active-midpoint structure while preserving the established single-FVG lineage API and touch semantics.
- A JustMarkets-Demo read-only live smoke check retrieved 24 EURUSD H1 candles and detected 5 FVGs. A deliberate Exness-profile/JustMarkets-terminal mismatch was rejected.
- Full repository unittest suite: 206 tests passed.

## Evidence and data handling
- Raw broker payloads, derived investigation datasets, and detailed investigation artifacts remain local under `kaito_research/investigations/`; they are intentionally excluded from GitHub.
- Exness and JustMarkets data must never be averaged or merged. Keep broker provenance attached to every bar, FVG, and touch observation.
- JustMarkets historical server-time mapping remains limited to the independently validated date windows. Do not extrapolate the offset schedule to unvalidated dates.
- The live smoke check was read-only. No orders or positions were placed, modified, or closed.

## Remaining work
1. Implement controlled routing to independently connected Exness and JustMarkets MT5 terminals.
2. Persist broker-separated analysis records in the shared data store.
3. Integrate the persisted results into the Quant Room dashboard.
4. Build the verified training-data pipeline before introducing Karpathy Autoresearch experiments.

## Safety boundary
Demo-only execution remains the maximum permitted execution scope during development. No live routing is authorized by this checkpoint.

# Research feature-engine integration — 2026-12-28

## What is included

The conditionally accepted causal OHLC / ICT-SMC / SMT feature package is integrated under kaito_research/features/. Its six feature-focused unittest modules and synthetic-only fixtures are under tests/. The independent acceptance audit is preserved at architecture/audits/FEATURE_ENGINE_ACCEPTANCE_AUDIT_2026-12-28.md.

The package computes research observations from caller-supplied, closed, contiguous bars. It preserves raw and normalized symbols separately, requires established timezone offsets, enforces causality/cutoffs, and keeps the ordered Tier 0 validator separate from primitive facts.

## What is deliberately excluded

The integration does not include Discord archives, screenshots, OCR, MT5 exports, raw research datasets, labels, eligibility records, training gates, model code, checkpoints, broker credentials, or pipeline run folders. Those remain in the separate local research workspace.

## Status and limits

The engine is conditionally accepted for research-feature extraction only, subject to the input contract in the audit. It has not been validated on real historical MT5 bars. It is not a trading model, entry engine, order engine, or labeler. A completed Tier 0 research sequence does not authorize an entry or order. No backpropagation or real-data model training is represented by this integration.

## Provenance

Source: run_20261228_mt5_validation/training/kaito_training/features/ and its feature-specific tests, host DESKTOP-0CV9UJB, 2026-12-28. The original research workspace remains the full source of record. This repository contains a software copy for versioned development; the audit report records the independent review and 77-test full training-workspace run.

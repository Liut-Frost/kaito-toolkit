# Kaito Toolkit - Validation Evidence Integrity

## Purpose

Validation evidence is stored as JSON under validation/evidence/.
Each finalized JSON evidence file must have a corresponding SHA-256 checksum sidecar.

Utility: scripts/verify_evidence_hashes.ps1
Compatible with Windows PowerShell 5.1. Does not connect to MT5.

## Evidence handling

1. Finalize and validate the evidence JSON.
2. Create its SHA-256 checksum sidecar.
3. Do not modify the JSON after checksum creation.
4. Verify evidence before relying on it.
5. Investigate failures. Never regenerate checksums merely to silence a mismatch.

## Create checksums

From the forex-ict project directory, run:

    .\scripts\verify_evidence_hashes.ps1 -Mode Create

Create mode validates every JSON evidence file before creating any checksums. If any file is invalid or empty, the entire batch is refused without creating sidecars.

## Verify checksums

Run:

    .\scripts\verify_evidence_hashes.ps1 -Mode Verify

Verify mode checks JSON validity, file hashes, missing sidecars, orphaned sidecars, and checksum formatting. Invalid JSON is reported as an integrity failure.

Exit code 0 means verification passed. Exit code 1 means integrity issues were detected.

## Security limitations

SHA-256 detects changes when compared with trusted checksum records. It does not independently prove authorship or prevent someone with write access from replacing both a file and its checksum.

Evidence folder access controls and independently preserved manifest fingerprints provide additional protection.

## Authorization boundary

This utility performs local file integrity operations only. It does not connect to MT5, retrieve market data, inspect accounts, select symbols, or execute trades.

Its existence does not authorize any validation gate.

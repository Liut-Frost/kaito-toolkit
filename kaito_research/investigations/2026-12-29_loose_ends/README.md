# 29 December 2026 loose-ends investigation

This is the archived investigation and reproducibility package for the Kaito research loose-ends review.

## Contents
- `GROK_LOOSE_ENDS_INVESTIGATION_2026-12-29.md` — original investigation report, preserved unchanged.
- `FXCM_WEEK_MAPPING_REPRODUCIBILITY_ADDENDUM_2026-12-29.md` — independent mapping correction and reproduced FXCM findings.
- `scripts/verify_fxcm_week_mapping.py` — repeatable verifier; resolves inputs relative to this folder.
- `raw/fxcm/` — six preserved FXCM M1 archive files used by the verifier.
- `notes/fxcm_week_mapping_verification.json` — machine-readable verification output.
- `SHA256SUMS.txt` — integrity hashes for the package files.

## Re-run
From the repository root:

```powershell
.\.venv\Scripts\python.exe .\kaito_research\investigations\2026-12-29_loose_ends\scripts\verify_fxcm_week_mapping.py
```

The verifier reads only the bundled `raw/fxcm` files and writes its JSON result under `notes/`. It does not modify the original report, the original Grok analyzer, trading labels, strategy rules, or execution settings.

## Evidence boundary
The report's verdicts remain as stated: CTX-003 unresolved, CTX-038 provisional, CTX-040 unresolved, and the two May claims unscorable. The package does not promote any claim to a training label or authorize execution changes. Other raw Discord extracts, third-party datasets, access-test response bodies, and screenshot crops are intentionally not included.

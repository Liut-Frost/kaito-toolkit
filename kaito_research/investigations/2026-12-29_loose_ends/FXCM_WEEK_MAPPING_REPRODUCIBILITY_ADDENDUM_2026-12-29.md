# FXCM week-file mapping — reproducibility addendum

Scope: verify FXCM archive-week selections for CTX-038 and CTX-040, recompute reported FXCM figures from preserved gzip files, and record hashes. This does not alter the original Grok report, source exports, labels, or Kaito code.

## Correct file mapping

| Case | Required event dates | Correct FXCM archive path | Incorrect analyzer selection |
|---|---|---|---|
| CTX-038 | 9–13 February 2026 | path 6 (EURUSD_2026_w6.csv.gz, GBPUSD_2026_w6.csv.gz) | path 7 |
| CTX-040 | 18–20 February 2026 | path 7 (EURUSD_2026_w7.csv.gz) | path 8 |

The FXCM URL path index is an archive/trading-week index, not the ISO calendar week number. File contents establish the mapping: week 6 begins 8 February and contains 9–13 February; week 7 begins 15 February and contains the 19 February CTX-040 event; week 8 begins 22 February at 22:09 UTC, after the 22 February Discord post.

## Hashes and file coverage

| File | Rows | First UTC | Last UTC | Bytes | SHA-256 |
|---|---:|---|---|---:|---|
| EURUSD_2026_w6.csv.gz | 7176 | 2026-02-08T22:01:00+00:00 | 2026-02-13T21:58:00+00:00 | 101231 | 645b05bce84652a390cccf5008ecbfeb27609964a2c356a0033a3e9f0c3ce865 |
| GBPUSD_2026_w6.csv.gz | 7150 | 2026-02-08T22:04:00+00:00 | 2026-02-13T21:58:00+00:00 | 106563 | b9f48a3a89e2ddf2ec871af1777cfb1052397a92c68ca86cef42bb6025a923ef |
| EURUSD_2026_w7.csv.gz | 7120 | 2026-02-15T22:00:00+00:00 | 2026-02-20T21:59:00+00:00 | 95673 | 193d256c760eccf352659bdd1aeed29583266c2baf6fa83797e04a71d9666bd4 |
| GBPUSD_2026_w7.csv.gz | 7161 | 2026-02-15T22:11:00+00:00 | 2026-02-20T21:58:00+00:00 | 103269 | 445757dd4fdbd8856541440d47d17fddeef95b195054f0b0c831bf72f3dd3163 |
| EURUSD_2026_w8.csv.gz | 7163 | 2026-02-22T22:09:00+00:00 | 2026-02-27T21:58:00+00:00 | 99024 | 064274f7ffafc5fee668d987a188888b724770934e2e803047a69b73be01b133 |
| GBPUSD_2026_w8.csv.gz | 7179 | 2026-02-22T22:04:00+00:00 | 2026-02-27T21:58:00+00:00 | 106150 | d85140fbb76aff43b0cc85fb74516d1c9ac7eea905ce12e377f0bbf362175c59 |

Week-6 hashes are computed directly from the preserved files in this verification pass. Their retrieval timestamps were not recorded, and week 6 is absent from the original SHA256_MANIFEST.txt; this addendum records hashes without inventing retrieval times. The JSON companion contains complete machine-readable results.

## Recomputed CTX-038 FXCM daily highs

All daily windows are New York calendar days, midnight inclusive to next midnight exclusive. Values and timestamps are read directly from the week-6 bid/ask columns.

| Symbol | NY date | Bid high (UTC) | Ask high (UTC) |
|---|---|---|---|
| EURUSD | 2026-02-09 | 1.19266 (2026-02-09T15:01:00+00:00) | 1.19269 (2026-02-09T15:01:00+00:00) |
| EURUSD | 2026-02-10 | 1.19286 (2026-02-10T14:34:00+00:00) | 1.19288 (2026-02-10T14:34:00+00:00) |
| EURUSD | 2026-02-11 | 1.19272 (2026-02-11T10:55:00+00:00) | 1.19275 (2026-02-11T10:55:00+00:00) |
| EURUSD | 2026-02-12 | 1.18898 (2026-02-12T16:05:00+00:00) | 1.18901 (2026-02-12T16:04:00+00:00) |
| EURUSD | 2026-02-13 | 1.18844 (2026-02-13T13:30:00+00:00) | 1.18852 (2026-02-13T13:30:00+00:00) |
| GBPUSD | 2026-02-09 | 1.37003 (2026-02-09T19:42:00+00:00) | 1.37092 (2026-02-09T22:58:00+00:00) |
| GBPUSD | 2026-02-10 | 1.36964 (2026-02-10T14:34:00+00:00) | 1.36970 (2026-02-10T14:34:00+00:00) |
| GBPUSD | 2026-02-11 | 1.37121 (2026-02-11T10:56:00+00:00) | 1.37126 (2026-02-11T10:56:00+00:00) |
| GBPUSD | 2026-02-12 | 1.36714 (2026-02-12T15:17:00+00:00) | 1.36717 (2026-02-12T15:17:00+00:00) |
| GBPUSD | 2026-02-13 | 1.36595 (2026-02-13T17:52:00+00:00) | 1.36673 (2026-02-13T21:58:00+00:00) |

These recomputations reproduce the FXCM daily highs used in the CTX-038 report. They preserve the weekday ordering: GBPUSD Tuesday is below Monday and Wednesday is above Tuesday; EURUSD Tuesday is above Wednesday and remains the high through Friday's available FX session. The original report's caveats about chart-source identity, unprinted levels, lower-side behaviour, and provisional verdict remain unchanged.

## Recomputed CTX-040 event

- At 2026-02-19T14:25:00+00:00, FXCM bid low is **1.17418** and ask low is **1.17422**.
- The 18–20 February UTC inspection window contains 4194 FXCM rows.
- Minimum bid low: 1.17418 at 2026-02-19T14:25:00+00:00.
- Minimum ask low: 1.17422 at 2026-02-19T14:25:00+00:00.
- The printed 1.17418 line is touched by FXCM bid at the event minute, not strictly breached; FXCM ask remains above it. This reproduces the report's key FXCM conclusion.

## Reproducibility conclusion

- The original analyzer selects path 7 instead of path 6 for CTX-038, and path 8 instead of path 7 for CTX-040.
- Correct selections reproduce the FXCM figures stated in the original report from preserved raw files.
- The original report and original analyzer script were not modified. This addendum and fxcm_week_mapping_verification.json are supplemental artifacts.
- Case verdicts do not change: CTX-038 remains provisional; CTX-040 remains unresolved as a strict SMT. No training labels or execution decisions are authorized by this verification.

Verification script: scripts/verify_fxcm_week_mapping.py.

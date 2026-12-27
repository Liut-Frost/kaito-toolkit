# January 3, 2026 EURUSD/DXY — case addendum

**Recorded:** 2026-12-27
**Scope:** Exact source-image inspection, human clarification and case-definition reconciliation. No market-data validation.

## Source identity

- EURUSD seed message: `1456966462370611312`, channel `1246753250649182281`, timestamp `2026-01-03T11:04:33.757Z`.
- Seed text: “<#1330784862830858341> is yet to sweep that high formed on 29th september while we have already taken it on EU. SMT/statistical arbitrage!?”
- EURUSD attachment: `1456966461569372305`, archive file `EURUSD_1456966462370611312_1456966461569372305.png`; weekly FXCM chart, publication metadata Jan 03, 2026 06:03 UTC-5. The date axis marks Mon 29 Sep '25 and a downward arrow identifies the reference candle/area. The exact reference high is not numerically printed.
- Designated DXY context message: `1456919872477855788`, channel `1330784862830858341`, timestamp `2026-01-03T07:59:25.861Z`. It is chart-only, not a reply to the EURUSD seed.
- DXY attachment: `1456919872129990726`, archive file `DXY_1456919872477855788_1456919872129990726.png`; weekly TVC chart, publication metadata Jan 03, 2026 02:59 UTC-5. It marks a September trough region with a red curved annotation and horizontal level, but does not uniquely label the exact corresponding weekly candle.
- Additional DXY context attachments `1456917077343342593` (1W), `1456918133662027840` (1M), and `1456918967556898999` (1W) independently reinforce the same September low region. A visual axis estimate around 96.2–96.3 is approximate only and is not a verified price.

## Human clarification and intended hypothesis

The user clarified that “taken” means a wick traded through the reference level, not a candle close. The intended inverse-correlation comparison is:

- EURUSD: Sep 29, 2025 weekly swing high; EURUSD wicked above it.
- DXY: corresponding September 2025 weekly swing low; DXY had not wicked below it.

This is a potential bullish EURUSD SMT divergence. The relevant comparison is the same shared weekly context, not necessarily an identical timestamp. The paired swing points must be logically corresponding; shared month/week alone is insufficient.

## Reconciled status

**SOURCE-LINKED AUTHORIAL HYPOTHESIS; VISUAL REFERENCE ZONES IDENTIFIED; EXACT PAIRED SWING MAPPING / WEEK CLOCK / FEED ALIGNMENT OPEN; NOT MARKET-VALIDATED; NOT VALIDATED SMT.**

The visual work substantially narrows the intended reference zones but does not prove exact paired candle timestamps or prices. The current OHLC in either chart header is the latest displayed bar, not the September reference level.

## Requirements before data validation

1. Identify the exact EURUSD weekly candle and high, and the corresponding DXY weekly candle and low, from approved raw data.
2. Define the weekly boundary clock/timezone.
3. Define feed alignment for FXCM EURUSD versus TVC DXY.
4. Preserve the point-in-time cutoff at the seed timestamp: `2026-01-03T11:04:33.757Z UTC`.
5. Test the wick-through condition on both instruments against those frozen reference levels.

The designated DXY chart is companion context, not a conversational reply. The Feb 1, 2026 follow-up is EURUSD-only and cannot establish the DXY outcome.

## Research pipeline context

- v1.0: 1,733 Discord messages; 91 candidates.
- v1.1: thread/reply context.
- v1.2: exact attachment linking by message ID and attachment ID.
- v1.3.1: full image decode and SHA-256 integrity hardening; corrected authoritative run has 1,365 verified images and 384 exact candidate-context links.
- v1.4: OCR completed for 314 unique candidate-linked images, with 11,025 raw text regions and zero OCR failures. OCR remains transcription only; all regions are PENDING_HUMAN_REVIEW.
- Four isolated Grok specialists completed the January 3 pilot. Their adversarial review corrected the earlier “ready for point-in-time check” status: exact paired swing mapping and feed/week-clock alignment remain unresolved.
- Full artifacts and immutable source evidence remain in the separate workspace: `C:\Users\Kelvin Kuria\Documents\Kaito Research Workspace\research_pipeline_runs\run_20261227_v14_candidate_linked_corpus`.

## Boundaries and next action

No approved MT5-native retrieval was available for this case because the Main Nairobi PC was offline. No Goldwick or external quote substitution was made. No market outcomes, claim adjudication, Grimoire linkage, training labels, trades, strategy changes, workbook mutation or source-evidence modification occurred.

Next: continue the ranked source-linked evidence queue. Keep this case parked for paired-data validation when the approved MT5-native route is available. No further user clarification is needed on the conceptual pair or wick rule.

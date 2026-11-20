# Gate B Enumeration Reference Register

Status: PACKAGE SOURCE INSPECTED — DOCUMENTATION RECONCILIATION RECORDED
Scope: DESIGN ONLY. No MT5 connection or metadata inspection authorized.

## Verification method

1. Inspect the installed MetaTrader5 package source as text.
2. Do not import MetaTrader5 to discover constants.
3. Record the installed package version and source location.
4. Use official MQL5 documentation to verify enum identifiers and their meanings.
5. Distinguish numeric values published by official documentation from values exposed only by the installed package.
6. If a required identifier is absent, unknown, or conflicts with the expected documented meaning, stop and mark it UNRESOLVED.
7. Do not infer the actual trading properties of any configured symbol from these enum definitions.

## Inspection record

- Installed package: MetaTrader5
- Installed version: 5.0.6231
- Inspected source: `.venv\Lib\site-packages\MetaTrader5\__init__.py`
- Inspection method: Read as text using PowerShell `Get-Content` and `Select-String`
- Package import performed: NO
- MT5 initialization performed: NO
- Terminal connection performed: NO
- Account or symbol metadata inspected: NO

## Account trade mode

Official reference:
https://www.mql5.com/en/docs/constants/environment_state/accountinformation

| Identifier | Package numeric value | Official identifier/meaning confirmed | Numeric value published by official reference |
|---|---:|---|---|
| ACCOUNT_TRADE_MODE_DEMO | 0 | YES | NOT LISTED |
| ACCOUNT_TRADE_MODE_CONTEST | 1 | YES | NOT LISTED |
| ACCOUNT_TRADE_MODE_REAL | 2 | YES | NOT LISTED |

Package numeric mapping: VERIFIED FROM INSTALLED SOURCE.
Identifier and meaning: CONFIRMED AGAINST OFFICIAL REFERENCE.

## Account margin mode

Official reference:
https://www.mql5.com/en/docs/constants/environment_state/accountinformation

| Identifier | Package numeric value | Official identifier/meaning confirmed | Numeric value published by official reference |
|---|---:|---|---|
| ACCOUNT_MARGIN_MODE_RETAIL_NETTING | 0 | YES | NOT LISTED |
| ACCOUNT_MARGIN_MODE_EXCHANGE | 1 | YES | NOT LISTED |
| ACCOUNT_MARGIN_MODE_RETAIL_HEDGING | 2 | YES | NOT LISTED |

Package numeric mapping: VERIFIED FROM INSTALLED SOURCE.
Identifier and meaning: CONFIRMED AGAINST OFFICIAL REFERENCE.

## Symbol trade mode

Official references:
https://www.mql5.com/en/docs/constants/environment_state/marketinfoconstants
https://www.mql5.com/en/book/automation/symbols/symbols_trade_mode

| Identifier | Package numeric value | Official identifier/meaning confirmed | Numeric value published by official reference |
|---|---:|---|---|
| SYMBOL_TRADE_MODE_DISABLED | 0 | YES | YES |
| SYMBOL_TRADE_MODE_LONGONLY | 1 | YES | YES |
| SYMBOL_TRADE_MODE_SHORTONLY | 2 | YES | YES |
| SYMBOL_TRADE_MODE_CLOSEONLY | 3 | YES | YES |
| SYMBOL_TRADE_MODE_FULL | 4 | YES | YES |

Package numeric mapping: VERIFIED FROM INSTALLED SOURCE.
Identifier, meaning and numeric mapping: CONFIRMED AGAINST OFFICIAL REFERENCES.

## Symbol execution mode

Official reference:
https://www.mql5.com/en/docs/constants/environment_state/marketinfoconstants

| Identifier | Package numeric value | Official identifier/meaning confirmed | Numeric value published by official reference |
|---|---:|---|---|
| SYMBOL_TRADE_EXECUTION_REQUEST | 0 | YES | NOT LISTED |
| SYMBOL_TRADE_EXECUTION_INSTANT | 1 | YES | NOT LISTED |
| SYMBOL_TRADE_EXECUTION_MARKET | 2 | YES | NOT LISTED |
| SYMBOL_TRADE_EXECUTION_EXCHANGE | 3 | YES | NOT LISTED |

Package numeric mapping: VERIFIED FROM INSTALLED SOURCE.
Identifier and meaning: CONFIRMED AGAINST OFFICIAL REFERENCE.

## Symbol calculation mode

Official reference:
https://www.mql5.com/en/docs/constants/environment_state/marketinfoconstants

The official reference identifies `SYMBOL_TRADE_CALC_MODE` as an `ENUM_SYMBOL_CALC_MODE` property and documents the calculation categories.

| Identifier | Package numeric value |
|---|---:|
| SYMBOL_CALC_MODE_FOREX | 0 |
| SYMBOL_CALC_MODE_FUTURES | 1 |
| SYMBOL_CALC_MODE_CFD | 2 |
| SYMBOL_CALC_MODE_CFDINDEX | 3 |
| SYMBOL_CALC_MODE_CFDLEVERAGE | 4 |
| SYMBOL_CALC_MODE_FOREX_NO_LEVERAGE | 5 |
| SYMBOL_CALC_MODE_EXCH_STOCKS | 32 |
| SYMBOL_CALC_MODE_EXCH_FUTURES | 33 |
| SYMBOL_CALC_MODE_EXCH_OPTIONS | 34 |
| SYMBOL_CALC_MODE_EXCH_OPTIONS_MARGIN | 36 |
| SYMBOL_CALC_MODE_EXCH_BONDS | 37 |
| SYMBOL_CALC_MODE_EXCH_STOCKS_MOEX | 38 |
| SYMBOL_CALC_MODE_EXCH_BONDS_MOEX | 39 |
| SYMBOL_CALC_MODE_SERV_COLLATERAL | 64 |

Package numeric mapping: VERIFIED FROM INSTALLED SOURCE.
Calculation property and enum category: CONFIRMED AGAINST OFFICIAL REFERENCE.
Numeric values independently published in the official reference: NOT ESTABLISHED.

## Interpretation and implementation restrictions

- Numeric values above are verified against the installed MetaTrader5 5.0.6231 Python package source.
- Official MQL5 references confirm the relevant identifiers, meanings and documented properties.
- Where the official reference does not publish numeric values, this register does not claim independent numeric cross-verification.
- The account DEMO check must resolve the raw value using the verified `ACCOUNT_TRADE_MODE_DEMO` package constant. Do not substitute a guessed integer.
- Preserve both the raw integer and its resolved identifier in sanitized evidence.
- Unknown values, missing constants, or unexpected enum results must be flagged and must not be silently mapped to a default.
- Calculation mode definitions do not establish the actual calculation mode of EURUSDm, GBPUSDm or DXYm.
- DXYm identity and contract classification remain unverified until a separately authorized metadata/specification review.
- No enum result authorizes Gate B execution, Gate C calibration or Gate D validation.

## Authorization boundary

This register is a design reference only.

It does not authorize:
- Importing MetaTrader5 for runtime inspection
- Calling `mt5.initialize()`
- Connecting to a terminal or account
- Calling account or symbol metadata APIs
- Retrieving historical rates or ticks
- Changing Market Watch or terminal configuration
- Placing, modifying or closing orders

Gate A remains FROZEN.
Gate B remains NOT_AUTHORIZED.
Gate C remains NOT_AUTHORIZED.
Gate D remains NOT_AUTHORIZED.

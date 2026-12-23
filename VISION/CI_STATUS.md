# CI status

## Latest verified run
- GitHub Actions run 97.
- Python 3.10: PASS — 61 tests passed.
- Python 3.12: PASS — 61 tests passed.
- Validated commit: d5cf938dfde2af8b38df92860d4f2225b9862dcf.
- This run includes the adverse-side conversion correction for stop-loss liabilities.

## Regressions found and corrected
- Generic Forex policy fails closed without contract/account metadata.
- Forex policy integration and its tests were corrected.
- CI caught malformed escaped newlines in the market-data protocol; the syntax was fixed.
- CI caught incorrect conversion-side assumptions; the risk calculation now uses ask for direct quote/account conversion and reciprocal bid for inverse account/quote conversion.
- Ledger tests cover migration, immutable triggers, tamper detection and append lockout.

## Scope of verification
The 61 tests cover deterministic calculations, policy boundaries, provider parsing, stale/future/closed data rejection, conversion direction, simulated HTTP responses, ledger integrity and read-only CLI output. They do not prove live provider availability, data quality, network reachability from Iran, or paper-broker execution quality.

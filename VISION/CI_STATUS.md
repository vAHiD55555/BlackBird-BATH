# CI status

## Latest verified run
- GitHub Actions run 156.
- Python 3.10: PASS — 73 tests passed.
- Python 3.12: PASS — 73 tests passed.
- Validated commit: 1e26ca3bc138513f3748b77ba51ff3ebd2619dab.
- Includes the independent Twelve Data mid-price adapter, .env loading, dual-source policy requirement and adverse-side Forex conversion.

## Safety regressions found and corrected
- Generic Forex policy fails closed without contract/account metadata.
- Forex policy now requires a fresh, distinct secondary market-data source.
- CI caught malformed escaped newlines in the market-data protocol and policy tests; corrected before the green run.
- CI caught incorrect conversion-side assumptions; stop-loss liabilities now use ask for direct quote/account conversion and reciprocal bid for inverse account/quote conversion.
- Ledger tests cover migration, immutable triggers, tamper detection and append lockout.

## Scope of verification
The 73 tests cover deterministic calculations, policy boundaries, provider parsing, stale/future/closed data rejection, independent-source divergence, simulated HTTP responses, .env loading, ledger integrity and read-only CLI output. They do not prove live provider availability, data quality, network reachability from Iran, or paper-broker execution quality.

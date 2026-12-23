# CI status

## Latest verified run
- GitHub Actions run 175.
- Python 3.10: PASS — 84 tests passed.
- Python 3.12: PASS — 84 tests passed.
- Validated commit: b501d9b65b01c29ece026fb8980772268331e885.
- Includes dual-source Forex policy checks, hash-chained ledger and deterministic paper fill model.

## Regressions found and corrected
- Generic Forex policy fails closed without contract/account metadata.
- Forex policy requires a fresh, distinct secondary market-data source.
- CI caught malformed escaped newlines in provider protocol, policy tests and related files; corrected before the green run.
- Stop-loss liability conversion uses adverse pricing: direct quote/account uses ask; inverse account/quote uses reciprocal bid.
- Ledger tests cover migration, immutable triggers, tamper detection and append lockout.
- Paper fill tests cover bid/ask execution, slippage, gap-through stops and signed PnL conversion.

## Scope of verification
The 84 tests cover deterministic calculations, policy boundaries, provider parsing, stale/future/closed data rejection, independent-source divergence, simulated HTTP responses, .env loading, ledger integrity, read-only CLI output and paper fill calculations. They do not prove live provider availability, data quality, network reachability from Iran, or stateful paper-broker execution quality.

# CI status

## Latest verified run
- GitHub Actions run 78 on the validation branch created from gpt-6.
- Python 3.10: PASS — 61 tests passed.
- Python 3.12: PASS — 61 tests passed.
- Validated commit: f9f23b538a542ad3c425eaed079a69a5b647a6a1.
- The validation branch was created directly from gpt-6 at that commit; source and tests are identical.

## Regressions found and corrected
- Generic Forex policy now fails closed without contract/account metadata.
- Forex policy integration and its tests were corrected.
- CI caught malformed escaped newlines in the market-data protocol and the adapter was corrected.
- CI and tests cover the hash-chained ledger, SQLite immutability, tamper detection and append lockout.

## Scope of verification
The 61 tests cover deterministic calculations, policy boundaries, provider parsing, stale/future/closed data rejection, conversion direction, simulated HTTP responses, ledger integrity and read-only CLI output. They do not prove live provider availability, data quality, network reachability from Iran, or paper-broker execution quality.

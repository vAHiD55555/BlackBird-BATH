# CI status

## Latest verified run
- GitHub Actions run 52 and duplicate run 53 checked the same branch snapshot.
- Python 3.10: PASS — 52 tests passed.
- Python 3.12: PASS — 52 tests passed.
- Validated commit: f9cb8c39952bb83e752087399a8fb3ebaae2eab4.
- The validation branch was created directly from gpt-6 at that commit; source and tests are identical.

## Earlier regressions found and corrected
- Generic Forex policy had to fail closed without contract/account metadata.
- Forex policy integration was restored and tests corrected.
- Market-data provider protocol initially contained escaped newline characters; CI caught the syntax error and it was corrected before the successful run.

## Scope of verification
The 52 tests cover deterministic calculations, policy boundaries, provider parsing, stale/future/closed data rejection, conversion direction, and simulated HTTP responses. They do not prove live provider availability, provider data quality, network reachability from Iran, or paper-broker execution quality.

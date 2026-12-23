# CI status

## Latest verified run
- GitHub Actions run 332.
- Python 3.10: PASS — 126 tests passed.
- Python 3.12: PASS — 126 tests passed.
- Validated commit: b78f2a19993cd8e91ee247fe66b489b1b6daeec4.
- Includes isolated supervisor signer/verifier, authenticated per-agent approval requests, deterministic review policy, remote broker verification, loopback-only service and HTTPS requirement for remote URLs.

## Regressions found and corrected
- Broker default verifier was still loading the signing key; corrected to use the remote verifier client.
- Supervisor tests now require the configured review policy and valid-length agent credentials.
- CLI now generates supervisor signing keys and per-agent bearer tokens separately.
- Supervisor signing key is loaded only from the supervisor-specific `.env.supervisor` file; it is absent from the broker environment template.

## Scope of verification
The 126 tests cover configuration, Forex risk, policy, market-data parsing/divergence, ledger integrity, paper fills, broker persistence/replay, circuit-breaker latching, signed approvals, remote supervisor authentication, freshness/symbol policy, replay protection, loopback/TLS constraints and CLI commands. They do not prove live provider availability, network reachability from the intended deployment environment, long-duration paper performance, or profitability.

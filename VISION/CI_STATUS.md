# CI status

## Latest verified run
- GitHub Actions run 386.
- Python 3.10: PASS — 139 tests passed.
- Python 3.12: PASS — 139 tests passed.
- Validated commit: 90ed366ef19c59000022b1fee99852b53aca1385.
- Includes isolated supervisor signer/verifier, authenticated agent approvals, persistent governance, broker outcome reporting, replay protection, loopback/TLS constraints and paper-broker integration.

## Regressions found and corrected
- Broker default verifier was loading the signing key; corrected to use the remote verifier client.
- Supervisor tests require configured review policy and valid-length agent credentials.
- Probation success counts reset on failure; reviewed recovery resets history and requires evidence.
- Broker positions persist agent identity and report completed execution/policy outcomes to the supervisor.
- CLI generates supervisor signing keys, agent tokens and broker-report tokens separately.
- Supervisor signing key is loaded only from `.env.supervisor`; it is absent from the broker environment template.

## Scope of verification
The 139 tests cover configuration, Forex risk, policy, market-data parsing/divergence, ledger integrity, paper fills, broker persistence/replay, circuit-breaker latching, signed approvals, remote supervisor authentication, agent probation/quarantine/recovery, outcome reporting, freshness/symbol policy, replay protection, loopback/TLS constraints and CLI commands. They do not prove live provider availability, network reachability from the intended deployment environment, long-duration paper performance, or profitability.

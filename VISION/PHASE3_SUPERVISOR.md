# Phase 3 — Independent supervisor boundary

## Implemented
- The paper broker no longer loads the HMAC signing key.
- The broker uses a standard-library HTTP client to request approval and verify signed approvals.
- The supervisor service binds to loopback only; non-loopback client URLs require HTTPS.
- The supervisor service loads its signing key from `.env.supervisor`, separate from the broker's `.env`.
- Each trader agent has a distinct bearer token. The supervisor checks the token against the proposal's agent ID using constant-time comparison.
- Broker-observed policy rejections and completed executions are reported through a separate broker credential; completed execution is not interpreted as profitable performance.
- Stable report IDs make supervisor outcome ingestion idempotent; `sync_pending_supervisor_outcomes()` retries pending reports without duplicate governance events.
- Authenticated supervisor review rejections update the agent reliability state.
- The persistent governance ledger reconstructs agent state and outcome history after restart.
- First qualifying failure moves ACTIVE to PROBATION; two consecutive failures or three failures in ten decisions quarantine; critical violations quarantine immediately.
- Probation requires ten consecutive successful outcomes to return to ACTIVE; a failure resets the probation success counter.
- Quarantined agents require reviewer identity and evidence to enter PROBATION again.
- PROBATION and LIMITED agents receive smaller approval risk scales; QUARANTINED and DISABLED agents are blocked.
- The first deterministic review policy checks:
  - authenticated agent identity;
  - explicit symbol allowlist;
  - proposal age and future timestamps;
  - a configured risk scale no greater than 1.
- The supervisor signs a short-lived approval with a proposal fingerprint.
- The broker verifies the signature through the isolated service, enforces one-time nonce use in its event ledger, and applies the approved quantity scale.
- Before signing, the supervisor independently reads the broker's hash-chained paper ledger and checks integrity, account currency, open positions, fresh mark coverage, per-trade risk, aggregate open risk, daily loss, drawdown and the latched circuit breaker.
- The account guard currently supports USD-denominated EURUSD/GBPUSD only; cross-currency conversion and margin are not assumed.
- Missing service, invalid credentials, stale proposal, rejected signature or replay all fail closed.

## Security boundary
- The HMAC key is not included in `.env.example` and is ignored in the local `.env.supervisor` file.
- The supervisor API is intentionally loopback-only in this phase.
- A remote supervisor deployment requires HTTPS and an explicit authenticated network boundary; plain HTTP to a non-loopback address is rejected.
- Per-agent bearer tokens must be unique, random and kept out of source control.
- The current service is a deterministic approval gate, not a fully independent AI supervisor.

## Not implemented yet
- Automatic scheduled retry/reconciliation when the supervisor is unavailable.
- Full reconciliation for multi-currency accounts, margin/leverage, financing and pending report recovery.
- A formal LIMITED-state transition and policy based on independently evaluated strategy evidence.
- Model-assisted review with bounded, auditable outputs.
- External multi-host supervisor deployment and TLS termination.

## Verification
The latest CI run is recorded in [CI_STATUS.md](CI_STATUS.md). Tests cover signed approvals, proposal fingerprinting, expiry, replay prevention, agent authentication, symbol allowlist, stale proposals, loopback/TLS constraints and broker-to-supervisor integration.

## Next steps
1. Add a scheduled caller for the existing idempotent pending-outcome sync method.
2. Extend account-level review to cross-currency conversion, margin/leverage, financing and multi-account exposure.
3. Add a formal LIMITED-state transition and policy based on independently evaluated strategy evidence.
4. Add model-assisted review only after deterministic governance is complete; model output must never sign or bypass policy.

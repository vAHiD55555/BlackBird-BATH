# BATH Agent Runtime — implementation plan

## Target and hard boundary

Build a provider-neutral, restart-safe Forex research and paper-trading agent. It learns from recorded outcomes without gaining authority to change policy, deploy code, or execute real-money orders.

**BATH v1 is paper-only.** No live broker, live order route, or live-mode switch may be introduced.

## Runtime roles

1. **Market Observer** — obtains timestamped bid/ask quotes, closed candles, spread, session and data-quality metadata. It cannot place or approve trades.
2. **Researcher** — tests hypotheses and produces structured evidence from historical and current market context.
3. **Strategist** — proposes a directional thesis and invalidation level. It cannot choose quantity or leverage.
4. **Critic** — challenges the thesis, checks missing evidence, regime mismatch and contradictory signals.
5. **Deterministic Planner** — derives entry assumptions, stop distance and paper quantity from verified data, account state and fixed risk policy. It is not an LLM.
6. **Independent Supervisor** — validates account/portfolio risk, governance state, data freshness and signed approval. It remains the only approval authority.
7. **Paper Broker** — records simulated fills and accounting only.
8. **Evaluator / Learning Worker** — scores forecasts and strategies after outcomes become observable; it may create research hypotheses, never change executable policy.

## Permission matrix

| Capability | Observer | Research / Strategy / Critic | Planner | Supervisor | Learning |
|---|---:|---:|---:|---:|---:|
| Read market data | yes | yes | yes | yes | yes |
| Read historical datasets | yes | yes | yes | yes | yes |
| Run backtest / walk-forward | no | yes | no | no | yes |
| Read paper account | no | limited | yes | yes | read-only |
| Create research signal | no | yes | no | no | no |
| Create paper proposal | no | no | yes | no | no |
| Sign approval | no | no | no | yes | no |
| Submit paper order | no | no | no | supervisor-authorized broker only | no |
| Change risk policy / permissions | no | no | no | no model authority | no |
| Write executable code / deploy | no | no | no | no | no |

Every tool call must have a typed schema, timeout, bounded output, risk class, audit record and explicit authorization. External side effects remain human-confirmed.

## Durable memory

- **Episode:** immutable context hash, forecast, signal, proposal, decision, simulated fill, costs and eventual outcome.
- **Strategy:** versioned hypothesis, parameters, market regimes, evidence window and evaluation state.
- **Error:** categorized operational/policy failures with deduplication and recovery state. A losing trade alone is not misconduct.
- **Knowledge:** source/provider, observed time, retrieval time, confidence, expiry and content hash.
- **Experiment:** hypothesis, training window, purged validation folds, untouched holdout identifier, cost model and reproducible result.

SQLite event ledger remains the canonical trading audit. PostgreSQL may store shared agent sessions, memory indexes and experiment metadata only after the previously exposed database credential is rotated and a least-privilege role is provisioned. The model never receives database credentials.

## Learning cycle

1. Record each forecast and context hash before its outcome is known.
2. Make the forecast immutable; attach later market outcomes without rewriting it.
3. Score calibration, direction, timing, invalidation and net results after costs.
4. Cluster errors and propose one explicit hypothesis at a time.
5. Evaluate with purged walk-forward windows and realistic spread, slippage, commission and financing.
6. Preserve an untouched final holdout; count every experiment to control selection bias.
7. Promote a candidate only to shadow observation, then paper testing after independent review.
8. Quarantine bad data, broken tools and policy violations; do not punish an agent merely for a losing trade.

Memory is evidence, not authority. It cannot edit risk limits, signer keys, permissions, source code or deployment settings.

## Proposed runtime sequence

`Market data -> quality/freshness gate -> parallel research roles -> critic -> deterministic planner -> independent supervisor -> paper broker -> immutable ledger -> evaluator`

Any missing/stale/contradictory input, provider timeout, schema error, supervisor outage or ledger-integrity failure produces **NO TRADE**. The system must be restart-safe and idempotent at every state transition.

## Delivery phases

### A. Gateway hardening (merged PR #5)

Implemented and CI-verified on Python 3.10/3.12: provider-neutral adapter, strict schema/transport bounds and stale-snapshot rejection. The gateway remains isolated from the planner, supervisor and broker.
- Provider-neutral OpenAI-compatible adapter.
- Strict structured output, HTTPS remote transport, response bounds and timeouts.
- Freshness validation both before and after the provider request.
- Fake-provider tests; no provider credential required in CI.
- Remains isolated until its output is consumed by a typed proposal pipeline.

### B. Durable episode memory (current PR #6)
- Append-only forecast records are stored before outcomes become known.
- Outcomes are separate immutable events linked to the forecast event ID.
- Stable idempotency keys prevent duplicate records across retries/processes; key reuse with changed content fails closed.
- Context hash, bounded JSON payloads, timestamps and net PnL after costs are validated.
- Memory reads verify the ledger chain and reject orphan/duplicate episode records.

### C. Research pipeline
- Typed research context with closed-bar-only features and provenance.
- Role prompts and independent critic outputs.
- Persist forecast before outcome; no access to future bars.
- Model failure and abstention must never block deterministic safety controls.

### D. Proposal-to-supervisor integration
- Deterministic planner computes quantity from policy; model cannot supply it.
- Reuse existing supervisor signer/verifier and proposal fingerprint/nonce flow.
- Supervisor alone approves; broker accepts only a valid, unexpired paper approval.
- End-to-end replay, duplicate, stale-data, concurrent-request and crash-recovery tests.

### E. Durable agent memory and scheduler
- SQLite event ledger remains canonical.
- Optional PostgreSQL for non-canonical shared memory after credential rotation, TLS and restricted database role.
- Scheduled jobs use leases, idempotency keys, bounded retries and heartbeat.
- No hidden always-on loop until restart, outage and recovery behavior are tested.

### F. Mobile control and deployment
- Mobile bridge initially read-only: status, reports, pause and safe restart.
- Any external side effect requires explicit user confirmation.
- Container images support AMD64 and ARM64; deployment bundle includes health checks, backup/restore and secret-free examples.
- Target host testing precedes use of any time-limited hosting credit.

## Release gates

Do not call a phase complete because code exists. Require green CI on supported Python versions, independent failure-path tests, data provenance, operational verification in the target runtime, and an updated evidence-based status report.

Never merge or deploy unattended merely to make a demo work. No live trading in v1.

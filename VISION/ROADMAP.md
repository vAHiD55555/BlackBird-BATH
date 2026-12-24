# BATH — Continuation roadmap

## Mission and hard boundary
BlackBird Autonomous Trading Harness (BATH) is a provider-agnostic Forex research and paper-trading system with independent governance, persistent audit history and fail-closed controls.

Version 1 remains **paper-only**. Do not add a live broker, live order route, or a switch that can activate real-money execution. Model output is untrusted input and cannot override deterministic policy or the independent supervisor.

## Current verified baseline
- Branch: `gpt-6`.
- Pull request: [#1 — Phase 0 + Phase 1A](https://github.com/vAHiD55555/BlackBird-BATH/pull/1), intentionally not merged into `master`.
- Latest code test baseline: 222 tests passed on Python 3.10 and 3.12 at commit `df947e7b3bd94ae114e22cf30d90eeef2544badb`; the subsequent test-only commit `cb4b59e315abb97a988c29a6e37efd20623e5438` also passed the same 222-test suite.
- Subsequent commits extend the history-store compatibility migration; verify CI again before treating that newer head as tested.
- Detailed evidence: [CI_STATUS.md](CI_STATUS.md).
- Economic constraints, capital arithmetic, risk doctrine and model-governance rules: [ECONOMIC_REALITY.md](ECONOMIC_REALITY.md).

## Next work, in priority order

### P0 — Preserve trustworthy data and recoverability
0. Keep trading classified as research until a positive, robust net edge is demonstrated; do not treat it as near-term household income. Follow [ECONOMIC_REALITY.md](ECONOMIC_REALITY.md).
1. Verify the newest CI run after the legacy history-store migration.
2. Add a regression test for source-event outbox recovery under an interrupted broker process and verify supervisor idempotency end-to-end.
3. Validate schema migration against a real pre-upgrade SQLite file and verify that old datasets remain readable without weakening hash checks.
4. Add historical source-file SHA-256, download metadata and provider identity to dataset provenance.
5. Add incremental import/reconciliation without overwriting existing immutable dataset versions.

### P1 — Complete realistic Forex accounting and execution
1. Add account-currency conversion to the independent supervisor preflight; until then keep its USD-only restriction.
2. Model margin, leverage, financing/swap, rollover and market-session calendars.
3. Add exact bid/ask tick replay and stop triggering; current aggregated OHLC backtests are approximate.
4. Verify quote freshness and provider independence from the actual Termux/host runtime, not only mocked tests.
5. Add per-symbol error and stale-data tests for stop monitoring and mark-to-market.

### P2 — Prove or reject strategy edge
0. Apply the economic feasibility and evidence hierarchy in [ECONOMIC_REALITY.md](ECONOMIC_REALITY.md); never set a monthly profit quota.
1. Keep the SMA crossover as a baseline only.
2. Implement nested walk-forward parameter selection using training-only data and non-overlapping purged test windows.
3. Reserve an untouched final out-of-sample segment; do not use it for tuning.
4. Compare every candidate against a no-trade baseline after spread, slippage, commission and financing.
5. Report trade count, exposure, drawdown, tail loss, cost sensitivity and per-regime performance. Reject insufficient evidence; do not optimize for a single headline return.
6. No profitability claim without a sufficiently large, independently reproducible out-of-sample sample.

### P3 — Autonomous paper operations
1. Build a model gateway with strict timeouts, schema validation and provider-independent adapters.
2. Add Trader, Quant Researcher, Supervisor and Recovery roles with least privilege.
3. Keep the independent supervisor as the sole authority that signs paper approvals; models cannot self-approve.
4. Schedule health checks, mark-to-market, stop monitoring and supervisor-sync with restart-safe idempotency.
5. Add an audit-first dashboard and human pause/disable controls.
6. Run a long-duration paper soak before considering any unattended paper mode.

## Release gates
A phase is not complete because code exists. It is complete only when:
- CI is green on supported Python versions.
- Independent tests cover failure paths and concurrency.
- Data provenance and cost assumptions are explicit.
- Operational behavior is verified in the target runtime.
- The VISION status document is updated with evidence and residual risks.

Never merge to `master`, deploy unattended, or relax a fail-closed rule solely to make a demo work. No live trading in v1.

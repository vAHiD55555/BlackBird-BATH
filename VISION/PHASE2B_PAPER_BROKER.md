# Phase 2B — Stateful paper broker

## Implemented
- Paper-only account initialization pinned to account currency and initial equity.
- Stateful open-position book with proposal-id deduplication.
- Broker fetches primary/secondary data itself; callers cannot inject arbitrary quote snapshots into entry, close, stop or mark methods.
- Policy-gated position entry; missing supervisor, missing independent source, stale/divergent data or risk-limit breach blocks entry.
- Bid/ask entry and exit fills, configurable slippage and half round-turn commission at each side. Default assumptions: 0.5 pip slippage per side and $7 per lot round-turn commission.
- Gap-aware stop monitoring and stop fills.
- Mark-to-market equity, unrealized PnL, open risk, daily loss and high-watermark drawdown.
- Daily-loss/drawdown circuit breaker latches persistently and blocks new entries; existing positions remain under stop monitoring.
- Position/account event replay after restart.
- Startup fails closed if the event ledger integrity check fails or account parameters mismatch.
- Public account/position views are read-only copies.
- Accepted, rejected, opened, marked and closed events are recorded in the tamper-evident ledger.
- Broker-side approval verification uses a separate loopback supervisor process; the signing key is not loaded by the broker.
- Per-agent bearer tokens authenticate requests to the supervisor; the supervisor applies an agent/symbol/freshness gate and issues short-lived, risk-scaled signatures.
- Without a configured Twelve Data key/provider or reachable supervisor, new entries fail closed.
- Paper broker has no live broker or network order interface.

## Current limitations
- No margin, leverage, margin-call or stop-out model.
- No financing/swap, rollover, weekend gaps beyond the stop-fill model, partial fills, liquidity impact or market-session rules.
- No multi-account support.
- No autonomous scheduler or strategy loop.
- The broker is a library component; it is not deployed as an unattended service.
- Supervisor preflight adds a configurable 2-pip spread buffer and uses the same commission/slippage values as the broker; the broker remains the final executable-quote risk gate.
- The current supervisor gate is deterministic and deliberately narrow; it is not yet a strategy evaluator or full account-risk supervisor.
- Before every additional entry, the broker automatically obtains fresh quotes and marks every open position. Missing or stale quotes block the entry.

## Verification
Dedicated tests cover account initialization, approved/rejected entries, duplicate proposals, mark-to-market, close/replay, gap stops, restart re-marking and read-only state. See [CI_STATUS.md](CI_STATUS.md).

## Next steps
1. Add margin/leverage and financing/swap models with explicit instrument/account rules.
2. Add trading-session, weekend and holiday handling.
3. Add a strategy interface and event-driven paper loop, but keep the scheduler disabled until data reachability is proven.
4. Add agent probation/quarantine, independent strategy review, full account-state reconciliation and a reviewed circuit-breaker recovery/reset workflow.
5. Run long-duration paper tests and walk-forward evaluation before any performance claim.

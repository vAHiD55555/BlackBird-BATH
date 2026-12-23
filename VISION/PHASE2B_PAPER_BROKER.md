# Phase 2B — Stateful paper broker

## Implemented
- Paper-only account initialization pinned to account currency and initial equity.
- Stateful open-position book with proposal-id deduplication.
- Broker fetches primary/secondary data itself; callers cannot inject arbitrary quote snapshots into entry, close, stop or mark methods.\n- Policy-gated position entry; missing supervisor, missing independent source, stale/divergent data or risk-limit breach blocks entry.
- Bid/ask entry and exit fills, slippage and half round-turn commission at each side.
- Gap-aware stop monitoring and stop fills.
- Mark-to-market equity, unrealized PnL, open risk, daily loss and high-watermark drawdown.
- Position/account event replay after restart.
- Startup fails closed if the event ledger integrity check fails or account parameters mismatch.
- Public account/position views are read-only copies.
- Accepted, rejected, opened, marked and closed events are recorded in the tamper-evident ledger.\n- Without a configured Twelve Data key/provider, new entries fail closed.
- Paper broker has no live broker or network order interface.

## Current limitations
- No margin, leverage, margin-call or stop-out model.
- No financing/swap, rollover, weekend gaps beyond the stop-fill model, partial fills, liquidity impact or market-session rules.
- No multi-account support.
- No autonomous scheduler or strategy loop.
- The broker is a library component; it is not deployed as an unattended service.
- Mark-to-market requires fresh quotes for every open position. After restart or any state change, a fresh mark is required before another entry.

## Verification
Dedicated tests cover account initialization, approved/rejected entries, duplicate proposals, mark-to-market, close/replay, gap stops, restart re-marking and read-only state. See [CI_STATUS.md](CI_STATUS.md).

## Next steps
1. Add margin/leverage and financing/swap models with explicit instrument/account rules.
2. Add trading-session, weekend and holiday handling.
3. Add a strategy interface and event-driven paper loop, but keep the scheduler disabled until data reachability is proven.
4. Add independent supervisor/agent permissions and recovery state machine.
5. Run long-duration paper tests and walk-forward evaluation before any performance claim.

# BlackBird Autonomous Trading Harness (BATH)

**Paper-only Forex research harness. Not a live trading system.**

BATH is a model-agnostic, deterministic-first framework. AI/model output is treated as an untrusted proposal and cannot bypass the policy gate.

## Safety boundary
- No live broker integration, API order endpoint, or live execution path exists.
- Forex policy requires explicit instrument/account metadata and independent primary/secondary data.
- Missing, stale, future-dated, closed-market, malformed or divergent data fails closed.
- The stateful broker is paper-only and records every accepted/rejected proposal and fill in the hash-chained ledger.
- BiQuote is an unapproved provider candidate; live reachability and quality have not been certified.
- Twelve Data Basic is used only as a delayed mid-price cross-check, never as an executable bid/ask quote.

## Quick start (Termux / Linux)
```bash
pkg install python git -y   # Termux; omit on ordinary Linux
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
umask 077 && cp .env.supervisor.example .env.supervisor
bath generate-supervisor-key  # store only in .env.supervisor
bath generate-agent-token     # copy into .env and BATH_SUPERVISOR_AGENT_TOKENS in .env.supervisor
bath generate-broker-token    # same value in .env and .env.supervisor
pytest -q

# Start this in a separate terminal/process (supervisor-only environment):
# In the separate supervisor terminal, cd to this repository and activate its environment first:
. .venv/bin/activate
bath supervisor-serve

# Run from the broker environment to reconcile any reports queued during an outage:
bath supervisor-sync
bath health
```

Read-only primary quote check:
```bash
bath marketdata-check EURUSD
```

Optional two-source check (requires a Twelve Data API key in local .env):
```bash
bath marketdata-verify EURUSD 0.0001
```

Validate an offline historical CSV dataset (timestamp,open,high,low,close; optional volume). Declare its price type explicitly: mid, bid or ask. Fixed-spread backtests accept mid-price data only; bid/ask candles are not silently treated as mid.
```bash
bath history-check EURUSD --csv ./EURUSD_H1.csv --timeframe H1 --price-type mid
bath backtest EURUSD --csv ./EURUSD_H1_mid.csv --timeframe H1 --price-type mid
# Or aggregate Dukascopy bid/ask ticks into mid bars with observed per-bar spread:
bath history-import EURUSD --ticks ./download/eurusd-tick.csv --timeframe H1 --store data/history.sqlite3
# The command prints a content-addressed dataset ID; reuse it exactly:
bath backtest EURUSD --dataset-id YOUR_DATASET_ID --store data/history.sqlite3 --fast 5 --slow 20
bath walk-forward EURUSD --dataset-id YOUR_DATASET_ID --store data/history.sqlite3 --train-bars 500 --test-bars 100 --purge-bars 20
```

If editable installation is inconvenient:
```bash
PYTHONPATH=src python -m bath.cli health
PYTHONPATH=src python -m bath.cli marketdata-check EURUSD
```

## Implemented
- Environment configuration and standard-library .env loading; process environment takes precedence.
- Typed trade proposal and market snapshot models.
- Decimal Forex contract risk with explicit pip/tick/lot-step metadata.
- Adverse-side conversion for stop-loss liabilities, signed PnL conversion, slippage and commission.
- Deterministic Forex policy gate requiring independent market-data confirmation.
- BiQuote bid/ask adapter candidate and Twelve Data 1-minute mid-price cross-check.
- Data freshness, timestamp alignment and divergence gate.
- SQLite immutable SHA-256 hash-chained event ledger with tamper detection and append lockout.
- Deterministic paper fill model for market entry/exit, gap-aware stops and PnL; default costs are $7/lot round-turn commission and 0.5 pip slippage per side, configurable through `.env`.
- Stateful paper broker with event replay, account balance/equity, open positions, mark-to-market, daily loss, drawdown, stop monitoring and audited rejections.
- Signed, expiring, single-use supervisor approvals with proposal fingerprinting and optional risk scaling.
- Separate loopback supervisor process: broker has no signing key; per-agent bearer token authenticates review requests.
- Deterministic supervisor gate checks agent identity, symbol allowlist and proposal freshness; approvals are signed by the supervisor process.
- Persistent agent governance ledger with ACTIVE/PROBATION/QUARANTINED/DISABLED transitions and reviewed recovery; probation reduces approved size.
- Idempotent supervisor outcome reporting with stable report IDs; pending broker reports can be retried through `PaperBroker.sync_pending_supervisor_outcomes()` or `bath supervisor-sync`.
- Independent supervisor account-risk preflight against the broker ledger, including fresh open-position marks, per-trade/aggregate risk, spread/slippage/commission buffers, daily loss, drawdown and circuit-breaker state.
- Read-only market-data check and verification CLI commands.
- Strict offline CSV Forex candle ingestion with UTC timestamps or epoch milliseconds, explicit mid/bid/ask metadata, OHLC validation, duplicate/future/incomplete-bar rejection, gap reporting and closed-bar-only strategy visibility.
- Dukascopy bid/ask tick CSV aggregation into mid OHLC bars with per-bar observed spread; the backtester uses variable spread when available.
- Deterministic no-lookahead backtester: signals on closed bars, next-bar-open fills, cost-aware sizing, stop-gap handling and variable spread when tick-derived data is available.
- Purged walk-forward evaluator trains strategy factories on past-only training windows and runs trades only in isolated test windows. CLI reports each fold and a no-trade baseline; SMA crossover remains a research baseline only.

## Not implemented yet
- Live provider reachability/quality validation from the intended Android/Termux or hosting environment.
- Verified historical data provenance, nested/untouched out-of-sample evaluation and independently reviewed Forex strategies.
- Margin, leverage, financing/swap, rollover, partial fills and liquidity impact.
- Automatic scheduling of `bath supervisor-sync`, LIMITED-state operations, cross-currency account risk, margin/leverage and financing models.
- Autonomous scheduling, model gateway and dashboard.
- Live execution is excluded from v1.

## Important
The paper broker is a library component, not an unattended trading service yet. Every entry requires a signed supervisor approval and both market-data sources; without either service/provider, entries fail closed. Run `bath supervisor-serve` in a separate process with a private `.env.supervisor` file. Keep the signing key out of the broker's `.env`; the broker uses only its per-agent token to request review. The current supervisor is a deterministic gate, not an AI reviewer. It enforces agent identity, symbol allowlist, proposal freshness, risk scaling and a separate account-risk preflight against the broker ledger; cross-currency exposure, margin/leverage and financing remain incomplete. Broker-observed policy failures and completed executions are reported to its persistent governance ledger; a failed report is retained as a pending event in the broker ledger; `sync_pending_supervisor_outcomes()` retries it safely with an idempotent report ID. A completed stop-loss is an execution success, not a profitability claim. Do not start autonomous paper operation until both data sources are validated from the deployment runtime, the remaining execution costs are modelled, and the strategy passes out-of-sample and walk-forward evaluation. Never commit secrets; keep .env local and .env.example secret-free.

# BlackBird Autonomous Trading Harness (BATH)

**Foundation and paper-only research framework — not a trading system yet.**

BATH is a model-agnostic Forex research harness. The current code provides deterministic configuration and policy checks, contract-aware Forex risk calculation, a strict market-data adapter candidate, and a tamper-evident event ledger.

## Safety boundary
- Paper/research only. No live broker integration or order execution exists.
- AI/model output is untrusted and cannot bypass deterministic policy.
- Missing, stale, future-dated, closed-market or malformed data fails closed.
- The generic policy path cannot approve a Forex proposal without explicit contract/account metadata.
- BiQuote is an unapproved provider candidate; live reachability and quality have not been certified.

## Quick start (Termux / Linux)
```bash
pkg install python git -y   # Termux; omit on ordinary Linux
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
pytest -q
bath health
```

Read-only market-data connectivity check (no orders):
```bash
bath marketdata-check EURUSD
```

If editable installation is inconvenient:
```bash
PYTHONPATH=src python -m bath.cli health
PYTHONPATH=src python -m bath.cli marketdata-check EURUSD
```

## Implemented
- Environment-based configuration with validation, including non-finite value rejection.
- Typed trade proposal and market snapshot models.
- Decimal-based Forex contract risk calculation with explicit instrument/account metadata.
- BUY/SELL executable quote handling, pip/tick/lot-step validation, conservative currency conversion, slippage and account-currency commission.
- Deterministic Forex policy integration and fail-closed legacy policy path.
- Provider-neutral market-data protocol, strict BiQuote REST adapter candidate, and optional Twelve Data mid-price cross-check.\n- Deterministic divergence gate requires independent sources before Forex policy approval.
- Read-only market-data connectivity check.
- SQLite immutable, hash-chained event ledger with tamper detection and append lockout.
- Unit tests and GitHub Actions matrix for Python 3.10 and 3.12.

## Not implemented yet
- Independently validated primary/secondary live market-data sources and divergence monitoring.
- Historical data ingestion and Forex strategy logic.
- Deterministic paper broker, margin, financing/swap, gaps and partial-fill modelling.
- Agent authority/supervisor state machine, model gateway and dashboard.
- Live execution is excluded from v1.

## Design rule
Do not connect a paper execution adapter until market data, risk, ledger and fill simulation are independently tested. Never place secrets in Git; use local environment variables and keep `.env.example` secret-free.

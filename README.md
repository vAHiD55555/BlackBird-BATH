# BlackBird Autonomous Trading Harness (BATH)

**Phase 0 foundation — not a trading system yet.**

BATH is a model-agnostic Forex research and paper-trading harness. This phase implements only the deterministic foundation: configuration, policy checks, typed trade proposals, append-only event recording, and health reporting.

## Safety boundary
- No live broker integration exists.
- No market orders are sent.
- AI/model output is not trusted or executed.
- A proposal can only be evaluated by deterministic policy code.
- Missing/invalid inputs fail closed.

## Quick start (Termux / Linux)
```bash
pkg install python git -y   # Termux; omit on ordinary Linux
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
pytest -q
bath health\n# Read-only market-data connectivity check (no orders)\nbath marketdata-check EURUSD
```

If editable installation is inconvenient:
```bash
PYTHONPATH=src python -m bath.cli health
```

## Current scope
Implemented:
- Environment-based configuration with validation.
- Typed trade proposal and market snapshot models.
- Deterministic risk/policy gate.
- SQLite immutable, hash-chained event ledger.\n- Strict BiQuote market-data adapter candidate and read-only connectivity check.
- Health command.
- Unit tests for safety boundaries.

Not implemented yet:
- Market-data providers, Forex strategy logic, paper broker, AI agents, dashboard, or live execution.

## Design rule
Do not add an execution adapter until the paper broker is complete and independently tested. Never place secrets in Git; use `.env` locally and keep `.env.example` secret-free.

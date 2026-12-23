import argparse
import json
import sqlite3
from pathlib import Path
from .config import Settings

def health(settings: Settings) -> dict:
    settings.validate()
    parent = Path(settings.db_path).parent
    parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(settings.db_path) as con:
        con.execute("SELECT 1").fetchone()
    return {
        "status": "ok",
        "component": "bath-phase0",
        "environment": settings.environment,
        "database": settings.db_path,
        "live_execution": False,
        "market_data": "not_configured",
    }

def main():
    parser = argparse.ArgumentParser(prog="bath")
    parser.add_argument("command", choices=["health"])
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.command == "health":
        print(json.dumps(health(settings), indent=2))

if __name__ == "__main__":
    main()

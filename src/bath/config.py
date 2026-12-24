from dataclasses import dataclass
import math
import os
import re
from pathlib import Path


def load_dotenv(path: str = ".env") -> None:
    """Load simple KEY=VALUE pairs without overriding process environment."""
    file_path = Path(path)
    if not file_path.is_file():
        return
    for raw_line in file_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", key) or key in os.environ:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        os.environ[key] = value


@dataclass(frozen=True)
class Settings:
    environment: str = "development"
    db_path: str = "data/bath.sqlite3"
    log_level: str = "INFO"
    initial_equity: float = 10_000.0
    risk_per_trade: float = 0.0025
    max_open_risk: float = 0.01
    daily_loss_limit: float = 0.01
    max_drawdown: float = 0.05

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        s = cls(
            environment=os.getenv("BATH_ENV", "development"),
            db_path=os.getenv("BATH_DB_PATH", "data/bath.sqlite3"),
            log_level=os.getenv("BATH_LOG_LEVEL", "INFO").upper(),
            initial_equity=float(os.getenv("BATH_INITIAL_EQUITY", "10000")),
            risk_per_trade=float(os.getenv("BATH_RISK_PER_TRADE", "0.0025")),
            max_open_risk=float(os.getenv("BATH_MAX_OPEN_RISK", "0.01")),
            daily_loss_limit=float(os.getenv("BATH_DAILY_LOSS_LIMIT", "0.01")),
            max_drawdown=float(os.getenv("BATH_MAX_DRAWDOWN", "0.05")),
        )
        s.validate()
        return s

    def validate(self) -> None:
        if self.environment not in {"development", "test", "production"}:
            raise ValueError("BATH_ENV must be development, test, or production")
        if not self.db_path.strip():
            raise ValueError("BATH_DB_PATH cannot be empty")
        if not math.isfinite(self.initial_equity) or self.initial_equity <= 0:
            raise ValueError("initial_equity must be finite and positive")
        for name in ("risk_per_trade", "max_open_risk", "daily_loss_limit", "max_drawdown"):
            value = getattr(self, name)
            if not math.isfinite(value) or not 0 < value < 1:
                raise ValueError(f"{name} must be finite and between 0 and 1")
        if self.risk_per_trade > self.max_open_risk:
            raise ValueError("risk_per_trade cannot exceed max_open_risk")

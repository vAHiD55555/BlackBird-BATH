from dataclasses import dataclass
import math
import os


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

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import math

class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"

@dataclass(frozen=True)
class MarketSnapshot:
    symbol: str
    bid: float
    ask: float
    timestamp: datetime
    source: str
    is_final: bool = True

    def validate(self) -> None:
        if not self.symbol or not self.source:
            raise ValueError("symbol and source are required")
        if not (math.isfinite(self.bid) and math.isfinite(self.ask)):
            raise ValueError("prices must be finite")
        if self.bid <= 0 or self.ask <= 0 or self.ask < self.bid:
            raise ValueError("invalid bid/ask")
        if self.timestamp.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware")
        if self.timestamp > datetime.now(timezone.utc):
            raise ValueError("future-dated market data rejected")
        if not self.is_final:
            raise ValueError("incomplete market snapshot rejected")

@dataclass(frozen=True)
class TradeProposal:
    proposal_id: str
    agent_id: str
    symbol: str
    side: Side
    entry: float
    stop_loss: float
    quantity: float
    created_at: datetime
    rationale: str = ""

    def validate(self) -> None:
        if not self.proposal_id or not self.agent_id or not self.symbol:
            raise ValueError("proposal_id, agent_id and symbol are required")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if not all(math.isfinite(x) for x in (self.entry, self.stop_loss, self.quantity)):
            raise ValueError("proposal values must be finite")
        if self.entry <= 0 or self.stop_loss <= 0 or self.quantity <= 0:
            raise ValueError("entry, stop_loss and quantity must be positive")
        if self.side == Side.BUY and self.stop_loss >= self.entry:
            raise ValueError("BUY stop loss must be below entry")
        if self.side == Side.SELL and self.stop_loss <= self.entry:
            raise ValueError("SELL stop loss must be above entry")

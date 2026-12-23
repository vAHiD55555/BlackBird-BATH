from dataclasses import dataclass
from .config import Settings
from .models import MarketSnapshot, TradeProposal

@dataclass(frozen=True)
class PolicyDecision:
    approved: bool
    reason: str
    estimated_risk_amount: float = 0.0

class PolicyEngine:
    """Deterministic pre-trade gate. It never places orders."""
    def __init__(self, settings: Settings):
        settings.validate()
        self.settings = settings

    def evaluate(self, proposal: TradeProposal, snapshot: MarketSnapshot,
                 equity: float, current_open_risk: float = 0.0,
                 daily_loss: float = 0.0, drawdown: float = 0.0,
                 supervisor_available: bool = True) -> PolicyDecision:
        try:
            proposal.validate()
            snapshot.validate()
        except (ValueError, TypeError) as exc:
            return PolicyDecision(False, f"invalid_input:{exc}")

        if not supervisor_available:
            return PolicyDecision(False, "supervisor_unavailable")
        if proposal.symbol != snapshot.symbol:
            return PolicyDecision(False, "symbol_mismatch")
        if equity <= 0:
            return PolicyDecision(False, "invalid_equity")
        if not 0 <= current_open_risk < 1:
            return PolicyDecision(False, "invalid_open_risk")
        if daily_loss < 0 or drawdown < 0:
            return PolicyDecision(False, "invalid_loss_metric")
        if daily_loss >= self.settings.daily_loss_limit:
            return PolicyDecision(False, "daily_loss_limit_reached")
        if drawdown >= self.settings.max_drawdown:
            return PolicyDecision(False, "drawdown_limit_reached")
        if not (snapshot.bid <= proposal.entry <= snapshot.ask):
            return PolicyDecision(False, "entry_outside_current_quote")

        risk_per_unit = abs(proposal.entry - proposal.stop_loss)
        risk_amount = risk_per_unit * proposal.quantity
        risk_fraction = risk_amount / equity
        if risk_fraction > self.settings.risk_per_trade:
            return PolicyDecision(False, "per_trade_risk_exceeded", risk_amount)
        if current_open_risk + risk_fraction > self.settings.max_open_risk:
            return PolicyDecision(False, "aggregate_open_risk_exceeded", risk_amount)
        return PolicyDecision(True, "approved_for_paper_pipeline_only", risk_amount)

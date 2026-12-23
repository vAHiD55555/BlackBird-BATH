from dataclasses import dataclass
import math

from .config import Settings
from .forex import AccountSpec, ConversionRate, ForexRiskCalculator, InstrumentSpec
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

    @staticmethod
    def _metrics_valid(equity: float, current_open_risk: float,
                       daily_loss: float, drawdown: float) -> bool:
        values = (equity, current_open_risk, daily_loss, drawdown)
        return all(math.isfinite(x) for x in values)

    def _check_account_limits(self, equity: float, current_open_risk: float,
                              daily_loss: float, drawdown: float) -> str | None:
        if not self._metrics_valid(equity, current_open_risk, daily_loss, drawdown):
            return "invalid_non_finite_account_metric"
        if equity <= 0:
            return "invalid_equity"
        if not 0 <= current_open_risk < 1:
            return "invalid_open_risk"
        if daily_loss < 0 or drawdown < 0:
            return "invalid_loss_metric"
        if daily_loss >= self.settings.daily_loss_limit:
            return "daily_loss_limit_reached"
        if drawdown >= self.settings.max_drawdown:
            return "drawdown_limit_reached"
        return None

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
        limit_error = self._check_account_limits(
            equity, current_open_risk, daily_loss, drawdown
        )
        if limit_error:
            return PolicyDecision(False, limit_error)
        if not (snapshot.bid <= proposal.entry <= snapshot.ask):
            return PolicyDecision(False, "entry_outside_current_quote")

        # The former price-difference × quantity shortcut is not valid for
        # Forex contracts. Without instrument and account metadata it must
        # never approve a proposal.
        return PolicyDecision(False, "forex_contract_metadata_required")


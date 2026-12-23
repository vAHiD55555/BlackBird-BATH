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

        risk_per_unit = abs(proposal.entry - proposal.stop_loss)
        risk_amount = risk_per_unit * proposal.quantity
        risk_fraction = risk_amount / equity
        if risk_fraction > self.settings.risk_per_trade:
            return PolicyDecision(False, "per_trade_risk_exceeded", risk_amount)
        if current_open_risk + risk_fraction > self.settings.max_open_risk:
            return PolicyDecision(False, "aggregate_open_risk_exceeded", risk_amount)
        return PolicyDecision(True, "approved_for_paper_pipeline_only", risk_amount)

    def evaluate_forex(self, proposal: TradeProposal, snapshot: MarketSnapshot,
                       instrument: InstrumentSpec, account: AccountSpec,
                       equity: float, current_open_risk: float = 0.0,
                       daily_loss: float = 0.0, drawdown: float = 0.0,
                       conversion: ConversionRate | None = None,
                       slippage_pips_per_side: str = "0",
                       commission_per_lot_round_turn: str = "0",
                       supervisor_available: bool = True) -> PolicyDecision:
        """Evaluate a Forex proposal using contract-aware account-currency risk.

        Proposal quantity is interpreted as lots. The proposal's entry must still
        be within the observed quote, while risk uses the executable side quote.
        """
        try:
            proposal.validate()
            snapshot.validate()
            instrument.validate()
            account.validate()
        except (ValueError, TypeError) as exc:
            return PolicyDecision(False, f"invalid_input:{exc}")

        if not supervisor_available:
            return PolicyDecision(False, "supervisor_unavailable")
        if proposal.symbol.upper() != snapshot.symbol.upper():
            return PolicyDecision(False, "symbol_mismatch")
        if proposal.symbol.upper() != instrument.symbol.upper():
            return PolicyDecision(False, "instrument_mismatch")
        limit_error = self._check_account_limits(
            equity, current_open_risk, daily_loss, drawdown
        )
        if limit_error:
            return PolicyDecision(False, limit_error)
        if not (snapshot.bid <= proposal.entry <= snapshot.ask):
            return PolicyDecision(False, "entry_outside_current_quote")

        try:
            risk = ForexRiskCalculator().calculate(
                instrument=instrument, account=account, snapshot=snapshot,
                side=proposal.side, stop_loss=proposal.stop_loss,
                lots=proposal.quantity, conversion=conversion,
                slippage_pips_per_side=slippage_pips_per_side,
                commission_per_lot_round_turn=commission_per_lot_round_turn,
            )
        except (ValueError, TypeError) as exc:
            return PolicyDecision(False, f"forex_risk_invalid:{exc}")

        amount = float(risk.risk_account_currency)
        if not math.isfinite(amount) or amount < 0:
            return PolicyDecision(False, "invalid_calculated_risk")
        fraction = amount / equity
        if fraction > self.settings.risk_per_trade:
            return PolicyDecision(False, "per_trade_risk_exceeded", amount)
        if current_open_risk + fraction > self.settings.max_open_risk:
            return PolicyDecision(False, "aggregate_open_risk_exceeded", amount)
        return PolicyDecision(True, "approved_for_paper_pipeline_only", amount)

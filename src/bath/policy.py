from dataclasses import dataclass
import math

from .config import Settings
from .forex import AccountSpec, ConversionRate, ForexRiskCalculator, InstrumentSpec
from .models import MarketSnapshot, TradeProposal
from .marketdata import DataQualityGate, MarketDataError, MarketMidSnapshot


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
        return all(math.isfinite(x) for x in
                   (equity, current_open_risk, daily_loss, drawdown))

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
        """Legacy entry point; deliberately fails closed without contract metadata."""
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
        return PolicyDecision(False, "forex_contract_metadata_required")

    def evaluate_forex(self, proposal: TradeProposal, snapshot: MarketSnapshot,
                       instrument: InstrumentSpec, account: AccountSpec,
                       equity: float, current_open_risk: float = 0.0,
                       daily_loss: float = 0.0, drawdown: float = 0.0,
                       conversion: ConversionRate | None = None,
                       secondary_mid: MarketMidSnapshot | None = None,
                       slippage_pips_per_side: str = "0",
                       commission_per_lot_round_turn_account: str = "0",
                       supervisor_available: bool = True,
                       now=None) -> PolicyDecision:
        """Evaluate Forex risk using explicit contract and account metadata.

        Proposal quantity is interpreted as lots. Risk is calculated using the
        executable side quote, not the untrusted proposed entry value.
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
        if secondary_mid is None:
            return PolicyDecision(False, "independent_data_source_missing")
        try:
            DataQualityGate().compare(
                snapshot, secondary_mid, pip_size=instrument.pip_size, now=now
            )
        except (MarketDataError, ValueError, TypeError) as exc:
            return PolicyDecision(False, f"market_data_quality_rejected:{exc}")

        try:
            risk = ForexRiskCalculator().calculate(
                instrument=instrument, account=account, snapshot=snapshot,
                side=proposal.side, stop_loss=proposal.stop_loss,
                lots=proposal.quantity, conversion=conversion,
                slippage_pips_per_side=slippage_pips_per_side,
                commission_per_lot_round_turn_account=commission_per_lot_round_turn_account,
                now=now,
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

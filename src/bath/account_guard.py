"""Read-only account-risk preflight for the independent supervisor."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from .authority import SupervisorApprovalError
from .ledger import EventLedger
from .models import TradeProposal


class SupervisorAccountStateError(SupervisorApprovalError):
    """Account ledger, mark or global risk state prevents review."""


class SupervisorProposalRiskError(SupervisorApprovalError):
    """This proposal exceeds deterministic supervisor risk rules."""


@dataclass(frozen=True)
class SupervisorAccountView:
    equity: Decimal
    balance: Decimal
    open_risk: Decimal
    daily_loss_fraction: Decimal
    drawdown_fraction: Decimal
    open_positions: int


class PaperAccountRiskGuard:
    """Reconstructs current paper exposure from the broker's immutable event ledger."""

    def __init__(self, ledger: EventLedger, *, account_currency: str = "USD",
                 contract_size: str = "100000", pip_size: str = "0.0001",
                 slippage_pips_per_side: str = "0.5",
                 max_spread_pips: str = "2",
                 commission_per_lot_round_turn: str = "7",
                 risk_per_trade: str = "0.0025",
                 max_open_risk: str = "0.01", daily_loss_limit: str = "0.01",
                 max_drawdown: str = "0.05", max_mark_age_seconds: int = 20):
        self.ledger = ledger
        self.account_currency = account_currency.strip().upper()
        self.contract_size = self._positive(contract_size, "contract_size")
        self.pip_size = self._positive(pip_size, "pip_size")
        self.slippage_pips_per_side = self._nonnegative(
            slippage_pips_per_side, "slippage_pips_per_side"
        )
        self.max_spread_pips = self._nonnegative(max_spread_pips, "max_spread_pips")
        self.commission_per_lot_round_turn = self._nonnegative(
            commission_per_lot_round_turn, "commission_per_lot_round_turn"
        )
        self.risk_per_trade = self._fraction(risk_per_trade, "risk_per_trade")
        self.max_open_risk = self._fraction(max_open_risk, "max_open_risk")
        self.daily_loss_limit = self._fraction(daily_loss_limit, "daily_loss_limit")
        self.max_drawdown = self._fraction(max_drawdown, "max_drawdown")
        if not 1 <= max_mark_age_seconds <= 300:
            raise ValueError("max_mark_age_seconds must be between 1 and 300")
        if self.account_currency != "USD":
            raise ValueError(
                "supervisor account preflight currently supports USD accounts only"
            )
        if self.risk_per_trade > self.max_open_risk:
            raise ValueError("risk_per_trade cannot exceed max_open_risk")
        self.max_mark_age_seconds = max_mark_age_seconds

    @staticmethod
    def _positive(value: str, name: str) -> Decimal:
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValueError(f"{name} must be a decimal") from exc
        if not number.is_finite() or number <= 0:
            raise ValueError(f"{name} must be finite and positive")
        return number

    @staticmethod
    def _nonnegative(value: str, name: str) -> Decimal:
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValueError(f"{name} must be a decimal") from exc
        if not number.is_finite() or number < 0:
            raise ValueError(f"{name} must be finite and non-negative")
        return number

    @classmethod
    def _fraction(cls, value: str, name: str) -> Decimal:
        number = cls._positive(value, name)
        if number >= 1:
            raise ValueError(f"{name} must be less than 1")
        return number

    def snapshot(self, *, now: datetime | None = None) -> SupervisorAccountView:
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise SupervisorAccountStateError("supervisor account clock must be timezone-aware")
        if not self.ledger.verify_integrity():
            raise SupervisorAccountStateError("paper account ledger integrity failure")
        events = self.ledger.read_all()
        initialized = next(
            (event["payload"] for event in events
             if event["event_type"] == "paper.account_initialized"),
            None,
        )
        if initialized is None:
            raise SupervisorAccountStateError("paper account is not initialized")
        if str(initialized.get("account_currency", "")).upper() != self.account_currency:
            raise SupervisorAccountStateError("paper account currency mismatch")

        positions: dict[str, dict] = {}
        latest_mark = None
        try:
            balance = Decimal(initialized["initial_equity"])
            if not balance.is_finite() or balance <= 0:
                raise ValueError("invalid initial equity")
            for event in events:
                kind = event["event_type"]
                data = event["payload"]
                if kind == "paper.position_opened":
                    positions[data["position_id"]] = data
                    balance = Decimal(data["balance_after"])
                elif kind == "paper.position_closed":
                    positions.pop(data["position_id"], None)
                    balance = Decimal(data["balance_after"])
                elif kind == "paper.account_marked":
                    latest_mark = data
                    balance = Decimal(data["balance"])
                elif kind == "paper.trading_halted":
                    raise SupervisorAccountStateError(
                        f"paper circuit breaker is latched: {data.get('reason', 'unknown')}"
                    )
        except SupervisorAccountStateError:
            raise
        except (KeyError, InvalidOperation, ValueError, TypeError) as exc:
            raise SupervisorAccountStateError("paper account ledger fields are malformed") from exc

        try:
            open_risk = sum(
                (Decimal(position["risk_amount"]) for position in positions.values()),
                Decimal("0"),
            )
        except (KeyError, InvalidOperation, ValueError, TypeError) as exc:
            raise SupervisorAccountStateError("paper open-position risk is malformed") from exc
        if positions:
            if latest_mark is None:
                raise SupervisorAccountStateError("open positions have no verified account mark")
            try:
                marked_at = datetime.fromisoformat(latest_mark["timestamp"])
                mark_age = (current - marked_at).total_seconds()
                marked_ids = {
                    item["position_id"] for item in latest_mark.get("marks", [])
                }
                equity = Decimal(latest_mark["equity"])
                daily_loss = Decimal(latest_mark["daily_loss_fraction"])
                drawdown = Decimal(latest_mark["drawdown_fraction"])
                marked_open_risk = Decimal(latest_mark["open_risk_amount"])
            except (KeyError, ValueError, InvalidOperation, TypeError) as exc:
                raise SupervisorAccountStateError("paper account mark is malformed") from exc
            if marked_at.tzinfo is None or mark_age < -2 or mark_age > self.max_mark_age_seconds:
                raise SupervisorAccountStateError("paper account mark is stale or future-dated")
            if marked_ids != set(positions):
                raise SupervisorAccountStateError("paper account mark does not cover every open position")
            if marked_open_risk != open_risk:
                raise SupervisorAccountStateError("paper account mark open-risk mismatch")
        else:
            equity = balance
            day_key = current.date().isoformat()
            try:
                if latest_mark is None:
                    initial_equity = Decimal(initialized["initial_equity"])
                    high_watermark = initial_equity
                    day_start = (
                        initial_equity
                        if initialized.get("day_key") == day_key else balance
                    )
                else:
                    high_watermark = max(
                        Decimal(latest_mark.get("high_watermark", balance)), balance
                    )
                    day_start = (
                        Decimal(latest_mark.get("day_start_equity", balance))
                        if latest_mark.get("day_key") == day_key else balance
                    )
                if (not high_watermark.is_finite() or high_watermark <= 0
                        or not day_start.is_finite() or day_start <= 0):
                    raise ValueError("invalid daily/high-watermark baseline")
                daily_loss = max(Decimal("0"), (day_start - equity) / day_start)
                drawdown = max(Decimal("0"), (high_watermark - equity) / high_watermark)
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise SupervisorAccountStateError("paper account baseline metrics are malformed") from exc

        if not balance.is_finite() or balance <= 0:
            raise SupervisorAccountStateError("paper account balance is non-positive or invalid")
        if not equity.is_finite() or equity <= 0:
            raise SupervisorAccountStateError("paper account equity is non-positive or invalid")
        if not open_risk.is_finite() or open_risk < 0:
            raise SupervisorAccountStateError("paper open risk is invalid")
        if (not daily_loss.is_finite() or not drawdown.is_finite()
                or daily_loss < 0 or drawdown < 0):
            raise SupervisorAccountStateError("paper loss/drawdown metrics are invalid")
        if daily_loss >= self.daily_loss_limit:
            raise SupervisorAccountStateError("paper daily-loss limit reached")
        if drawdown >= self.max_drawdown:
            raise SupervisorAccountStateError("paper maximum drawdown reached")
        return SupervisorAccountView(
            equity=equity,
            balance=balance,
            open_risk=open_risk,
            daily_loss_fraction=daily_loss,
            drawdown_fraction=drawdown,
            open_positions=len(positions),
        )

    def review(self, proposal: TradeProposal, *, risk_scale: str,
               now: datetime | None = None) -> SupervisorAccountView:
        view = self.snapshot(now=now)
        if proposal.symbol.upper() not in {"EURUSD", "GBPUSD"}:
            raise SupervisorProposalRiskError("supervisor account guard does not support this symbol")
        try:
            scale = Decimal(str(risk_scale))
            entry = Decimal(str(proposal.entry))
            stop = Decimal(str(proposal.stop_loss))
            quantity = Decimal(str(proposal.quantity))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise SupervisorProposalRiskError("proposal risk fields are invalid") from exc
        if not scale.is_finite() or not 0 < scale <= 1:
            raise SupervisorProposalRiskError("supervisor risk scale is invalid")
        cost_buffer = (
            Decimal("2") * self.slippage_pips_per_side + self.max_spread_pips
        ) * self.pip_size
        proposed_risk = (
            (abs(entry - stop) + cost_buffer) * self.contract_size * quantity * scale
            + self.commission_per_lot_round_turn * quantity * scale
        )
        if not proposed_risk.is_finite() or proposed_risk <= 0:
            raise SupervisorProposalRiskError("proposed account risk is invalid")
        if proposed_risk / view.equity > self.risk_per_trade:
            raise SupervisorProposalRiskError("supervisor per-trade risk limit exceeded")
        if (view.open_risk + proposed_risk) / view.equity > self.max_open_risk:
            raise SupervisorProposalRiskError("supervisor aggregate open-risk limit exceeded")
        return view

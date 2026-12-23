"""Stateful paper-only broker backed by verified market data and event ledger."""
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
import os
from typing import Mapping
from uuid import uuid4
from threading import RLock
from functools import wraps

from .config import Settings, load_dotenv
from .forex import AccountSpec, ConversionRate, InstrumentSpec
from .ledger import EventLedger
from .authority import (
    SupervisorApproval, SupervisorApprovalClient, SupervisorApprovalError, SupervisorUnavailableError,
    SupervisorAuthority,
)
from .marketdata import (
    BiQuoteProvider, MarketDataError, MarketDataProvider,
    MarketMidProvider, MarketMidSnapshot, TwelveDataMidProvider,
)
from .models import MarketSnapshot, Side, TradeProposal
from .paper import PaperExecutionModel, PaperFill
from .policy import PolicyEngine


class PaperExecutionRejected(RuntimeError):
    pass


def _state_locked(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self._state_lock:
            return method(self, *args, **kwargs)
    return wrapped


@dataclass(frozen=True)
class PaperPosition:
    position_id: str
    proposal_id: str
    agent_id: str
    instrument: InstrumentSpec
    side: Side
    lots: Decimal
    entry_price: Decimal
    stop_loss: Decimal
    opened_at: datetime
    entry_commission: Decimal
    risk_amount: Decimal
    source: str


@dataclass(frozen=True)
class PaperAccountMetrics:
    balance: Decimal
    equity: Decimal
    unrealized_pnl: Decimal
    open_risk_amount: Decimal
    open_risk_fraction: Decimal
    daily_loss_fraction: Decimal
    drawdown_fraction: Decimal
    high_watermark: Decimal
    day_start_equity: Decimal
    timestamp: datetime


@dataclass(frozen=True)
class PaperCloseResult:
    position_id: str
    fill: PaperFill
    pnl_quote: Decimal
    pnl_account: Decimal
    entry_commission: Decimal
    exit_commission: Decimal
    net_trade_pnl: Decimal
    balance_after: Decimal


class PaperBroker:
    """Paper-only position/account state. No live broker API exists."""

    def __init__(self, *, ledger: EventLedger, settings: Settings,
                 account: AccountSpec,
                 commission_per_lot_round_turn_account: str | None = None,
                 slippage_pips_per_side: str | None = None,
                 max_quote_age_seconds: int = 10,
                 primary_provider: MarketDataProvider | None = None,
                 secondary_provider: MarketMidProvider | None = None,
                 supervisor_authority: SupervisorApprovalClient | SupervisorAuthority | None = None):
        settings.validate()
        account.validate()
        self._state_lock = RLock()
        self.ledger = ledger
        self.settings = settings
        self.account = account
        if commission_per_lot_round_turn_account is None or slippage_pips_per_side is None:
            load_dotenv()
        commission_value = (
            commission_per_lot_round_turn_account
            if commission_per_lot_round_turn_account is not None
            else os.getenv("BATH_PAPER_COMMISSION_PER_LOT_ROUND_TURN", "7")
        )
        slippage_value = (
            slippage_pips_per_side
            if slippage_pips_per_side is not None
            else os.getenv("BATH_PAPER_SLIPPAGE_PIPS_PER_SIDE", "0.5")
        )
        self.commission = Decimal(str(commission_value))
        self.slippage = Decimal(str(slippage_value))
        if not self.commission.is_finite() or self.commission < 0:
            raise ValueError("commission must be finite and non-negative")
        if not self.slippage.is_finite() or self.slippage < 0:
            raise ValueError("slippage must be finite and non-negative")
        self.policy = PolicyEngine(settings)
        self.execution = PaperExecutionModel(
            max_quote_age_seconds=max_quote_age_seconds
        )
        self.primary_provider = primary_provider or BiQuoteProvider(
            max_quote_age_seconds=max_quote_age_seconds
        )
        self.secondary_provider = secondary_provider
        self.supervisor_authority = supervisor_authority
        self._used_approval_nonces: set[str] = set()
        self._balance = Decimal(str(settings.initial_equity))
        self._positions: dict[str, PaperPosition] = {}
        self._used_proposal_ids: set[str] = set()
        self._high_watermark = self._balance
        self._day_start_equity = self._balance
        self._day_key = datetime.now(timezone.utc).date().isoformat()
        self._last_metrics: PaperAccountMetrics | None = None
        self._trading_halted = False
        self._load_or_initialize()

    @staticmethod
    def _instrument_payload(instrument: InstrumentSpec) -> dict:
        return {
            "symbol": instrument.symbol,
            "base_currency": instrument.base_currency,
            "quote_currency": instrument.quote_currency,
            "contract_size": str(instrument.contract_size),
            "pip_size": str(instrument.pip_size),
            "tick_size": str(instrument.tick_size),
            "min_lot": str(instrument.min_lot),
            "lot_step": str(instrument.lot_step),
        }

    @staticmethod
    def _instrument_from_payload(data: dict) -> InstrumentSpec:
        return InstrumentSpec(
            data["symbol"], data["base_currency"], data["quote_currency"],
            Decimal(data["contract_size"]), Decimal(data["pip_size"]),
            Decimal(data["tick_size"]), Decimal(data["min_lot"]),
            Decimal(data["lot_step"]),
        )

    def _load_or_initialize(self) -> None:
        if not self.ledger.verify_integrity():
            raise PaperExecutionRejected("event ledger integrity failure")
        events = self.ledger.read_all()
        account_event = next(
            (e for e in events if e["event_type"] == "paper.account_initialized"),
            None,
        )
        initial = Decimal(str(self.settings.initial_equity))
        if account_event is None:
            if any(e["event_type"].startswith("paper.") for e in events):
                raise PaperExecutionRejected("paper events exist without account initialization")
            now = datetime.now(timezone.utc)
            self.ledger.append("paper.account_initialized", {
                "account_currency": self.account.currency.upper(),
                "initial_equity": str(initial),
                "day_key": now.date().isoformat(),
                "created_at": now.isoformat(),
            })
            self._day_key = now.date().isoformat()
            return
        payload = account_event["payload"]
        if payload["account_currency"].upper() != self.account.currency.upper():
            raise PaperExecutionRejected("ledger account currency mismatch")
        if Decimal(payload["initial_equity"]) != initial:
            raise PaperExecutionRejected("ledger initial equity mismatch")
        self._day_key = payload["day_key"]

        for event in events:
            data = event["payload"]
            if event["event_type"] == "paper.position_opened":
                position = PaperPosition(
                    position_id=data["position_id"],
                    proposal_id=data["proposal_id"],
                    agent_id=data["agent_id"],
                    instrument=self._instrument_from_payload(data["instrument"]),
                    side=Side(data["side"]),
                    lots=Decimal(data["lots"]),
                    entry_price=Decimal(data["entry_price"]),
                    stop_loss=Decimal(data["stop_loss"]),
                    opened_at=datetime.fromisoformat(data["opened_at"]),
                    entry_commission=Decimal(data["entry_commission"]),
                    risk_amount=Decimal(data["risk_amount"]),
                    source=data["source"],
                )
                self._positions[position.position_id] = position
                self._used_proposal_ids.add(position.proposal_id)
                self._balance = Decimal(data["balance_after"])
            elif event["event_type"] == "paper.position_closed":
                self._positions.pop(data["position_id"], None)
                self._used_proposal_ids.add(data["proposal_id"])
                self._balance = Decimal(data["balance_after"])
            elif event["event_type"] == "paper.supervisor_approval_consumed":
                self._used_approval_nonces.add(data["nonce"])
            elif event["event_type"] == "paper.trading_halted":
                self._trading_halted = True
            elif event["event_type"] == "paper.account_marked":
                self._balance = Decimal(data["balance"])
                self._high_watermark = Decimal(data["high_watermark"])
                self._day_start_equity = Decimal(data["day_start_equity"])
                self._day_key = data["day_key"]

    def _secondary(self) -> MarketMidProvider:
        if self.secondary_provider is None:
            self.secondary_provider = TwelveDataMidProvider.from_env()
        return self.secondary_provider

    def _authority(self) -> SupervisorApprovalClient | SupervisorAuthority:
        if self.supervisor_authority is None:
            self.supervisor_authority = SupervisorApprovalClient.from_env()
        return self.supervisor_authority

    def _primary_quote(self, symbol: str, now: datetime | None) -> MarketSnapshot:
        try:
            return self.primary_provider.get_snapshot(symbol, now=now)
        except (MarketDataError, ValueError, TypeError) as exc:
            raise PaperExecutionRejected(f"primary market data unavailable: {exc}") from exc

    def _conversion(self, instrument: InstrumentSpec,
                    now: datetime | None) -> ConversionRate | None:
        if instrument.quote_currency.upper() == self.account.currency.upper():
            return None
        try:
            return self.primary_provider.get_conversion(
                instrument.quote_currency, self.account.currency, now=now
            )
        except (MarketDataError, ValueError, TypeError) as exc:
            raise PaperExecutionRejected(f"currency conversion unavailable: {exc}") from exc

    def _market_inputs(self, instrument: InstrumentSpec,
                       now: datetime | None) -> tuple[MarketSnapshot, MarketMidSnapshot, ConversionRate | None]:
        snapshot = self._primary_quote(instrument.symbol, now)
        conversion = self._conversion(instrument, now)
        try:
            secondary = self._secondary().get_mid(instrument.symbol, now=now)
        except (MarketDataError, ValueError, TypeError) as exc:
            raise PaperExecutionRejected(f"independent market data unavailable: {exc}") from exc
        return snapshot, secondary, conversion

    def _metrics_without_positions(self, now: datetime) -> PaperAccountMetrics:
        equity = self._balance
        day_key = now.date().isoformat()
        day_start = equity if day_key != self._day_key else self._day_start_equity
        high_watermark = max(self._high_watermark, equity)
        daily_loss = max(Decimal("0"), (day_start - equity) / day_start)
        drawdown = max(Decimal("0"), (high_watermark - equity) / high_watermark)
        metrics = PaperAccountMetrics(
            self._balance, equity, Decimal("0"), Decimal("0"), Decimal("0"),
            daily_loss, drawdown, high_watermark, day_start, now,
        )
        self.ledger.append("paper.account_marked", {
            "balance": str(self._balance),
            "equity": str(equity),
            "unrealized_pnl": "0",
            "open_risk_amount": "0",
            "open_risk_fraction": "0",
            "daily_loss_fraction": str(daily_loss),
            "drawdown_fraction": str(drawdown),
            "high_watermark": str(high_watermark),
            "day_start_equity": str(day_start),
            "day_key": day_key,
            "timestamp": now.isoformat(),
            "marks": [],
        })
        if (daily_loss >= Decimal(str(self.settings.daily_loss_limit))
                or drawdown >= Decimal(str(self.settings.max_drawdown))):
            self._trip_halt(
                "daily_loss_limit" if daily_loss >= Decimal(str(self.settings.daily_loss_limit))
                else "max_drawdown", metrics, now
            )
        self._high_watermark = high_watermark
        self._day_start_equity = day_start
        self._day_key = day_key
        return metrics

    @property
    def balance(self) -> Decimal:
        return self._balance

    @property
    def positions(self) -> dict[str, PaperPosition]:
        return dict(self._positions)

    @property
    def used_proposal_ids(self) -> frozenset[str]:
        return frozenset(self._used_proposal_ids)

    @property
    def high_watermark(self) -> Decimal:
        return self._high_watermark

    @property
    def day_start_equity(self) -> Decimal:
        return self._day_start_equity

    @property
    def day_key(self) -> str:
        return self._day_key

    @property
    def trading_halted(self) -> bool:
        return self._trading_halted

    def _trip_halt(self, reason: str, metrics: PaperAccountMetrics,
                   now: datetime) -> None:
        if self._trading_halted:
            return
        self.ledger.append("paper.trading_halted", {
            "reason": reason,
            "timestamp": now.isoformat(),
            "equity": str(metrics.equity),
            "daily_loss_fraction": str(metrics.daily_loss_fraction),
            "drawdown_fraction": str(metrics.drawdown_fraction),
            "action": "block_new_entries; existing_positions_remain_under_stop_monitoring",
        })
        self._trading_halted = True

    @property
    def open_risk_amount(self) -> Decimal:
        return sum((p.risk_amount for p in self._positions.values()), Decimal("0"))

    def _block_if_halted(self, proposal_id: str, now: datetime) -> None:
        if self._trading_halted:
            self.ledger.append("paper.proposal_rejected", {
                "proposal_id": proposal_id,
                "reason": "paper_circuit_breaker_latched",
                "timestamp": now.isoformat(),
            })
            raise PaperExecutionRejected("paper circuit breaker is latched")


    def _report_supervisor_outcome(self, agent_id: str, *, success: bool,
                                   critical: bool = False, reason: str,
                                   report_id: str | None = None) -> None:
        report_id = report_id or str(uuid4())
        try:
            verifier = self.supervisor_authority or self._authority()
        except (SupervisorApprovalError, ValueError) as exc:
            self.ledger.append("paper.supervisor_outcome_pending", {
                "report_id": report_id,
                "agent_id": agent_id, "success": success, "critical": critical,
                "reason": reason[:500], "error": str(exc)[:500],
            })
            return
        reporter = getattr(verifier, "report_outcome", None)
        if not callable(reporter):
            return
        try:
            state = reporter(
                agent_id, success=success, critical=critical,
                reason=reason, report_id=report_id,
            )
            self.ledger.append("paper.supervisor_outcome_reported", {
                "report_id": report_id,
                "agent_id": agent_id,
                "success": success,
                "critical": critical,
                "reason": reason[:500],
                "supervisor_state": str(state),
            })
        except SupervisorApprovalError as exc:
            self.ledger.append("paper.supervisor_outcome_pending", {
                "report_id": report_id,
                "agent_id": agent_id,
                "success": success,
                "critical": critical,
                "reason": reason[:500],
                "error": str(exc)[:500],
            })

    def sync_pending_supervisor_outcomes(self) -> int:
        """Retry pending reports using stable IDs; ingestion is idempotent."""
        try:
            verifier = self.supervisor_authority or self._authority()
        except (SupervisorApprovalError, ValueError):
            return 0
        return sync_pending_supervisor_outcomes(self.ledger, verifier)

    @_state_locked
    def open_position(self, *, proposal: TradeProposal, instrument: InstrumentSpec,
                      approval: SupervisorApproval | None = None,
                      now: datetime | None = None) -> PaperPosition:
        explicit_clock = now is not None
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise PaperExecutionRejected("broker clock must be timezone-aware")
        self._block_if_halted(proposal.proposal_id, current)
        if proposal.proposal_id in self._used_proposal_ids:
            event_id = self.ledger.append("paper.proposal_rejected", {
                "proposal_id": proposal.proposal_id,
                "agent_id": proposal.agent_id,
                "reason": "proposal_id already consumed",
                "timestamp": current.isoformat(),
                "supervisor_outcome": {
                    "success": False, "critical": False,
                    "reason": "duplicate proposal ID",
                },
            })
            self._report_supervisor_outcome(
                proposal.agent_id, success=False, reason="duplicate proposal ID",
                report_id=event_id,
            )
            raise PaperExecutionRejected("proposal_id already consumed")
        if approval is None:
            event_id = self.ledger.append("paper.proposal_rejected", {
                "proposal_id": proposal.proposal_id,
                "agent_id": proposal.agent_id,
                "reason": "supervisor_approval_missing",
                "timestamp": current.isoformat(),
                "supervisor_outcome": {
                    "success": False, "critical": False,
                    "reason": "supervisor approval missing",
                },
            })
            self._report_supervisor_outcome(
                proposal.agent_id, success=False, reason="supervisor approval missing",
                report_id=event_id,
            )
            raise PaperExecutionRejected("supervisor approval is required")
        try:
            risk_scale = self._authority().verify(approval, proposal, now=current)
        except SupervisorUnavailableError as exc:
            self.ledger.append("paper.proposal_rejected", {
                "proposal_id": proposal.proposal_id,
                "reason": "supervisor_unavailable",
                "detail": str(exc),
                "timestamp": current.isoformat(),
                "agent_id": proposal.agent_id,
            })
            raise PaperExecutionRejected(
                "independent supervisor unavailable; proposal not executed"
            ) from exc
        except (SupervisorApprovalError, ValueError, TypeError) as exc:
            reason = f"supervisor approval invalid: {exc}"
            event_id = self.ledger.append("paper.proposal_rejected", {
                "proposal_id": proposal.proposal_id,
                "agent_id": proposal.agent_id,
                "reason": f"supervisor_approval_invalid:{exc}",
                "timestamp": current.isoformat(),
                "reviewer_id": approval.reviewer_id,
                "supervisor_outcome": {
                    "success": False, "critical": True, "reason": reason,
                },
            })
            self._report_supervisor_outcome(
                proposal.agent_id, success=False, critical=True,
                reason=reason, report_id=event_id,
            )
            raise PaperExecutionRejected(f"supervisor approval invalid: {exc}") from exc
        if approval.nonce in self._used_approval_nonces:
            reason = "supervisor approval replay rejected"
            event_id = self.ledger.append("paper.proposal_rejected", {
                "proposal_id": proposal.proposal_id,
                "agent_id": proposal.agent_id,
                "reason": "supervisor_approval_replay",
                "timestamp": current.isoformat(),
                "reviewer_id": approval.reviewer_id,
                "supervisor_outcome": {
                    "success": False, "critical": True, "reason": reason,
                },
            })
            self._report_supervisor_outcome(
                proposal.agent_id, success=False, critical=True,
                reason=reason, report_id=event_id,
            )
            raise PaperExecutionRejected("supervisor approval replay rejected")
        self.ledger.append("paper.supervisor_approval_consumed", {
            "proposal_id": proposal.proposal_id,
            "agent_id": proposal.agent_id,
            "reviewer_id": approval.reviewer_id,
            "nonce": approval.nonce,
            "proposal_fingerprint": approval.proposal_fingerprint,
            "risk_scale": str(risk_scale),
            "timestamp": current.isoformat(),
        })
        self._used_approval_nonces.add(approval.nonce)
        try:
            instrument.validate()
            raw_quantity = Decimal(str(proposal.quantity)) * risk_scale
            steps = (raw_quantity / instrument.lot_step).to_integral_value(
                rounding=ROUND_DOWN
            )
            effective_quantity = steps * instrument.lot_step
        except (ValueError, ArithmeticError) as exc:
            raise PaperExecutionRejected(
                f"invalid instrument lot metadata: {exc}"
            ) from exc
        if effective_quantity < instrument.min_lot:
            self.ledger.append("paper.proposal_rejected", {
                "proposal_id": proposal.proposal_id,
                "agent_id": proposal.agent_id,
                "reason": "supervisor_scaled_quantity_below_minimum_lot",
                "approved_risk_scale": str(risk_scale),
                "scaled_quantity": str(effective_quantity),
                "timestamp": current.isoformat(),
            })
            raise PaperExecutionRejected(
                "supervisor risk scaling leaves quantity below instrument minimum lot"
            )
        effective_proposal = replace(proposal, quantity=float(effective_quantity))
        if self._positions:
            metrics = self.mark_to_market(now=current if explicit_clock else None)
        else:
            metrics = self._metrics_without_positions(current)
        self._block_if_halted(proposal.proposal_id, current)

        try:
            snapshot, secondary_mid, conversion = self._market_inputs(
                instrument, current if explicit_clock else None
            )
            if not explicit_clock:
                current = datetime.now(timezone.utc)
        except PaperExecutionRejected as exc:
            self.ledger.append("paper.proposal_rejected", {
                "proposal_id": proposal.proposal_id,
                "symbol": proposal.symbol,
                "reason": str(exc),
                "timestamp": current.isoformat(),
                "agent_id": proposal.agent_id,
            })
            raise

        decision = self.policy.evaluate_forex(
            effective_proposal, snapshot, instrument, self.account,
            equity=float(metrics.equity),
            current_open_risk=float(metrics.open_risk_fraction),
            daily_loss=float(metrics.daily_loss_fraction),
            drawdown=float(metrics.drawdown_fraction),
            conversion=conversion,
            secondary_mid=secondary_mid,
            slippage_pips_per_side=str(self.slippage),
            commission_per_lot_round_turn_account=str(self.commission),
            supervisor_available=True,
            now=current,
        )
        if not decision.approved:
            event_id = self.ledger.append("paper.proposal_rejected", {
                "proposal_id": proposal.proposal_id,
                "agent_id": proposal.agent_id,
                "symbol": proposal.symbol,
                "reason": decision.reason,
                "supervisor_outcome": {
                    "success": False, "critical": False,
                    "reason": decision.reason,
                },
                "timestamp": current.isoformat(),
                "primary_source": snapshot.source,
                "primary_bid": str(snapshot.bid),
                "primary_ask": str(snapshot.ask),
                "secondary_source": secondary_mid.source,
                "secondary_mid": str(secondary_mid.mid),
                "secondary_timestamp": secondary_mid.timestamp.isoformat(),
                "conversion_bid": str(conversion.bid) if conversion else None,
                "conversion_ask": str(conversion.ask) if conversion else None,
                "conversion_source": conversion.source if conversion else None,
                "conversion_timestamp": conversion.timestamp.isoformat() if conversion else None,
                "agent_id": proposal.agent_id,
                    "proposal_entry": str(proposal.entry),
                "proposal_stop_loss": str(proposal.stop_loss),
                "proposal_created_at": proposal.created_at.isoformat(),
            })
            self._report_supervisor_outcome(
                proposal.agent_id, success=False, reason=decision.reason,
                report_id=event_id,
            )
            raise PaperExecutionRejected(decision.reason)

        fill = self.execution.entry_fill(
            snapshot=snapshot, instrument=instrument, side=proposal.side,
            slippage_pips_per_side=self.slippage, now=current,
        )
        lots = Decimal(str(effective_proposal.quantity))
        entry_commission = self.execution.commission_per_fill(
            lots=lots, commission_per_lot_round_turn_account=self.commission
        )
        balance_after = self._balance - entry_commission
        position = PaperPosition(
            str(uuid4()), proposal.proposal_id, proposal.agent_id,
            instrument, proposal.side, lots,
            fill.price, Decimal(str(proposal.stop_loss)), fill.timestamp,
            entry_commission, Decimal(str(decision.estimated_risk_amount)),
            snapshot.source,
        )
        self.ledger.append("paper.position_opened", {
            "position_id": position.position_id,
            "proposal_id": position.proposal_id,
            "symbol": instrument.symbol,
            "side": position.side.value,
            "lots": str(position.lots),
            "entry_price": str(position.entry_price),
            "stop_loss": str(position.stop_loss),
            "opened_at": position.opened_at.isoformat(),
            "entry_commission": str(position.entry_commission),
            "risk_amount": str(position.risk_amount),
            "source": position.source,
            "quote_bid": str(snapshot.bid),
            "quote_ask": str(snapshot.ask),
            "quote_timestamp": snapshot.timestamp.isoformat(),
            "slippage_price": str(fill.slippage_price),
            "commission_per_lot_round_turn_account": str(self.commission),
            "secondary_source": secondary_mid.source,
            "secondary_mid": str(secondary_mid.mid),
            "secondary_timestamp": secondary_mid.timestamp.isoformat(),
            "conversion_bid": str(conversion.bid) if conversion else None,
            "conversion_ask": str(conversion.ask) if conversion else None,
            "conversion_source": conversion.source if conversion else None,
            "conversion_timestamp": conversion.timestamp.isoformat() if conversion else None,
            "agent_id": proposal.agent_id,
            "proposal_entry": str(proposal.entry),
            "proposal_quantity": str(proposal.quantity),
            "approved_quantity": str(effective_proposal.quantity),
            "approval_reviewer_id": approval.reviewer_id,
            "approval_risk_scale": str(risk_scale),
            "approval_nonce": approval.nonce,
            "proposal_created_at": proposal.created_at.isoformat(),
            "policy_equity": str(metrics.equity),
            "policy_open_risk_fraction": str(metrics.open_risk_fraction),
            "policy_daily_loss_fraction": str(metrics.daily_loss_fraction),
            "policy_drawdown_fraction": str(metrics.drawdown_fraction),
            "policy_reason": decision.reason,
            "instrument": self._instrument_payload(instrument),
            "balance_after": str(balance_after),
        })
        self._positions[position.position_id] = position
        self._used_proposal_ids.add(position.proposal_id)
        self._balance = balance_after
        self._last_metrics = None
        return position

    def _close_position_with_data(self, *, position: PaperPosition,
                                  snapshot: MarketSnapshot,
                                  conversion: ConversionRate | None,
                                  stop_triggered: bool,
                                  current: datetime) -> PaperCloseResult:
        if stop_triggered:
            fill = self.execution.stop_fill(
                snapshot=snapshot, instrument=position.instrument,
                position_side=position.side, stop_loss=position.stop_loss,
                slippage_pips_per_side=self.slippage, now=current,
            )
        else:
            fill = self.execution.exit_fill(
                snapshot=snapshot, instrument=position.instrument,
                position_side=position.side,
                slippage_pips_per_side=self.slippage, now=current,
            )
        pnl_quote = self.execution.gross_pnl_quote(
            position_side=position.side, entry_price=position.entry_price,
            exit_price=fill.price, lots=position.lots,
            instrument=position.instrument,
        )
        pnl_account = self.execution.pnl_account_currency(
            pnl_quote=pnl_quote, instrument=position.instrument,
            account=self.account, conversion=conversion, now=current,
        )
        exit_commission = self.execution.commission_per_fill(
            lots=position.lots, commission_per_lot_round_turn_account=self.commission
        )
        balance_after = self._balance + pnl_account - exit_commission
        net_trade_pnl = pnl_account - position.entry_commission - exit_commission
        event_id = self.ledger.append("paper.position_closed", {
            "supervisor_outcome": {
                "success": True, "critical": False,
                "reason": f"paper execution closed: {fill.reason}",
            },
            "position_id": position.position_id,
            "proposal_id": position.proposal_id,
            "agent_id": position.agent_id,
            "symbol": position.instrument.symbol,
            "closed_at": fill.timestamp.isoformat(),
            "exit_price": str(fill.price),
            "reason": fill.reason,
            "quote_bid": str(snapshot.bid),
            "quote_ask": str(snapshot.ask),
            "quote_timestamp": snapshot.timestamp.isoformat(),
            "source": snapshot.source,
            "slippage_price": str(fill.slippage_price),
            "conversion_bid": str(conversion.bid) if conversion else None,
            "conversion_ask": str(conversion.ask) if conversion else None,
            "conversion_source": conversion.source if conversion else None,
            "conversion_timestamp": conversion.timestamp.isoformat() if conversion else None,
            "pnl_quote": str(pnl_quote),
            "pnl_account": str(pnl_account),
            "entry_commission": str(position.entry_commission),
            "exit_commission": str(exit_commission),
            "net_trade_pnl": str(net_trade_pnl),
            "balance_after": str(balance_after),
        })
        del self._positions[position.position_id]
        self._balance = balance_after
        self._last_metrics = None
        try:
            if self._positions:
                self.mark_to_market(now=current)
            else:
                self._metrics_without_positions(current)
        except (PaperExecutionRejected, MarketDataError, ValueError):
            # The close is committed. Missing marks keep later entries fail-closed.
            self._last_metrics = None
        self._report_supervisor_outcome(
            position.agent_id, success=True,
            reason=f"paper execution closed: {fill.reason}",
            report_id=event_id,
        )
        return PaperCloseResult(
            position.position_id, fill, pnl_quote, pnl_account,
            position.entry_commission, exit_commission,
            net_trade_pnl, balance_after,
        )

    @_state_locked
    def close_position(self, *, position_id: str,
                       stop_triggered: bool = False,
                       now: datetime | None = None) -> PaperCloseResult:
        position = self._positions.get(position_id)
        if position is None:
            raise PaperExecutionRejected("position not found")
        explicit_clock = now is not None
        current = now or datetime.now(timezone.utc)
        try:
            snapshot = self._primary_quote(
                position.instrument.symbol, current if explicit_clock else None
            )
            conversion = self._conversion(
                position.instrument, current if explicit_clock else None
            )
            if not explicit_clock:
                current = datetime.now(timezone.utc)
            return self._close_position_with_data(
                position=position, snapshot=snapshot, conversion=conversion,
                stop_triggered=stop_triggered, current=current,
            )
        except PaperExecutionRejected as exc:
            self.ledger.append("paper.close_rejected", {
                "position_id": position.position_id,
                "proposal_id": position.proposal_id,
                "reason": str(exc),
                "timestamp": current.isoformat(),
            })
            raise

    @_state_locked
    def check_stops(self, *, now: datetime | None = None) -> list[PaperCloseResult]:
        explicit_clock = now is not None
        current = now or datetime.now(timezone.utc)
        results = []
        quotes: dict[str, MarketSnapshot] = {}
        for position in list(self._positions.values()):
            symbol = position.instrument.symbol
            try:
                if symbol not in quotes:
                    quotes[symbol] = self._primary_quote(
                        symbol, current if explicit_clock else None
                    )
                snapshot = quotes[symbol]
                if not explicit_clock:
                    current = datetime.now(timezone.utc)
                self.execution._validate(snapshot, position.instrument, current)
            except (MarketDataError, PaperExecutionRejected, ValueError):
                continue
            bid = Decimal(str(snapshot.bid))
            ask = Decimal(str(snapshot.ask))
            triggered = (
                bid <= position.stop_loss
                if position.side == Side.BUY
                else ask >= position.stop_loss
            )
            if triggered:
                try:
                    conversion = self._conversion(
                        position.instrument, current if explicit_clock else None
                    )
                except (MarketDataError, PaperExecutionRejected, ValueError):
                    continue
                if not explicit_clock:
                    current = datetime.now(timezone.utc)
                results.append(self._close_position_with_data(
                    position=position, snapshot=snapshot, conversion=conversion,
                    stop_triggered=True, current=current,
                ))
        return results

    @_state_locked
    def mark_to_market(self, *, now: datetime | None = None) -> PaperAccountMetrics:
        explicit_clock = now is not None
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise PaperExecutionRejected("broker clock must be timezone-aware")
        unrealized = Decimal("0")
        risk_amount = Decimal("0")
        marks = []
        quote_cache: dict[str, MarketSnapshot] = {}
        conversion_cache: dict[str, ConversionRate | None] = {}
        for position in self._positions.values():
            symbol = position.instrument.symbol
            if symbol not in quote_cache:
                quote_cache[symbol] = self._primary_quote(
                    symbol, current if explicit_clock else None
                )
            if position.instrument.quote_currency not in conversion_cache:
                conversion_cache[position.instrument.quote_currency] = self._conversion(
                    position.instrument, current if explicit_clock else None
                )
            if not explicit_clock:
                current = datetime.now(timezone.utc)
            snapshot = quote_cache[symbol]
            conversion = conversion_cache[position.instrument.quote_currency]
            fill = self.execution.exit_fill(
                snapshot=snapshot, instrument=position.instrument,
                position_side=position.side,
                slippage_pips_per_side=self.slippage, now=current,
            )
            pnl_quote = self.execution.gross_pnl_quote(
                position_side=position.side, entry_price=position.entry_price,
                exit_price=fill.price, lots=position.lots,
                instrument=position.instrument,
            )
            pnl_account = self.execution.pnl_account_currency(
                pnl_quote=pnl_quote, instrument=position.instrument,
                account=self.account, conversion=conversion, now=current,
            )
            exit_commission = self.execution.commission_per_fill(
                lots=position.lots,
                commission_per_lot_round_turn_account=self.commission,
            )
            unrealized += pnl_account - exit_commission
            risk_amount += position.risk_amount
            marks.append({
                "position_id": position.position_id,
                "symbol": symbol,
                "bid": str(snapshot.bid),
                "ask": str(snapshot.ask),
                "timestamp": snapshot.timestamp.isoformat(),
                "source": snapshot.source,
                "conversion_bid": str(conversion.bid) if conversion else None,
                "conversion_ask": str(conversion.ask) if conversion else None,
                "conversion_source": conversion.source if conversion else None,
                "conversion_timestamp": conversion.timestamp.isoformat() if conversion else None,
                "mark_price": str(fill.price),
                "unrealized_net": str(pnl_account - exit_commission),
            })

        equity = self._balance + unrealized
        if equity <= 0:
            raise PaperExecutionRejected("non-positive account equity")
        day_key = current.date().isoformat()
        day_start = self._day_start_equity
        if day_key != self._day_key:
            day_start = equity
        high_watermark = max(self._high_watermark, equity)
        daily_loss = max(Decimal("0"), (day_start - equity) / day_start)
        drawdown = max(Decimal("0"), (high_watermark - equity) / high_watermark)
        open_risk_fraction = risk_amount / equity
        metrics = PaperAccountMetrics(
            self._balance, equity, unrealized, risk_amount,
            open_risk_fraction, daily_loss, drawdown,
            high_watermark, day_start, current,
        )
        self.ledger.append("paper.account_marked", {
            "balance": str(self._balance),
            "equity": str(equity),
            "unrealized_pnl": str(unrealized),
            "open_risk_amount": str(risk_amount),
            "open_risk_fraction": str(open_risk_fraction),
            "daily_loss_fraction": str(daily_loss),
            "drawdown_fraction": str(drawdown),
            "high_watermark": str(high_watermark),
            "day_start_equity": str(day_start),
            "day_key": day_key,
            "timestamp": current.isoformat(),
            "marks": marks,
        })
        if (daily_loss >= Decimal(str(self.settings.daily_loss_limit))
                or drawdown >= Decimal(str(self.settings.max_drawdown))):
            self._trip_halt(
                "daily_loss_limit" if daily_loss >= Decimal(str(self.settings.daily_loss_limit))
                else "max_drawdown", metrics, current
            )
        self._high_watermark = high_watermark
        self._day_start_equity = day_start
        self._day_key = day_key
        self._last_metrics = metrics
        return metrics


def sync_pending_supervisor_outcomes(ledger: EventLedger, reporter) -> int:
    """Retry broker-ledger pending reports with stable IDs."""
    report = getattr(reporter, "report_outcome", None)
    if not callable(report):
        return 0
    events = ledger.read_all()
    reported = {
        event["payload"].get("report_id")
        for event in events
        if event["event_type"] == "paper.supervisor_outcome_reported"
        and event["payload"].get("report_id")
    }
    pending = {
        event["payload"].get("report_id") or event["event_id"]
        for event in events
        if event["event_type"] == "paper.supervisor_outcome_pending"
    }
    # Reconstruct an outbox item from a durable source event if the process
    # stopped after that event committed but before the pending record existed.
    for source_event in events:
        outcome = source_event["payload"].get("supervisor_outcome")
        if (source_event["event_type"] not in {
                "paper.proposal_rejected", "paper.position_closed"
            } or not isinstance(outcome, dict)):
            continue
        report_id = source_event["event_id"]
        if report_id in reported or report_id in pending:
            continue
        ledger.append("paper.supervisor_outcome_pending", {
            "report_id": report_id,
            "agent_id": source_event["payload"]["agent_id"],
            "success": bool(outcome["success"]),
            "critical": bool(outcome.get("critical", False)),
            "reason": str(outcome.get("reason", ""))[:500],
            "error": "recovered from durable source event",
            "recovered_from_event": report_id,
        })
        pending.add(report_id)
    events = ledger.read_all()
    synced = 0
    for event in events:
        if event["event_type"] != "paper.supervisor_outcome_pending":
            continue
        data = event["payload"]
        report_id = data.get("report_id") or event["event_id"]
        if report_id in reported:
            continue
        try:
            state = report(
                data["agent_id"],
                success=data["success"],
                critical=data.get("critical", False),
                reason=data.get("reason", ""),
                report_id=report_id,
            )
        except SupervisorApprovalError:
            continue
        ledger.append("paper.supervisor_outcome_reported", {
            "report_id": report_id,
            "agent_id": data["agent_id"],
            "success": data["success"],
            "critical": data.get("critical", False),
            "reason": data.get("reason", ""),
            "supervisor_state": str(state),
            "reconciled_from_event": event["event_id"],
        })
        reported.add(report_id)
        synced += 1
    return synced

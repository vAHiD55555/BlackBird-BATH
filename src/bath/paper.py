"""Deterministic paper fill model. This module has no broker or live-order API."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from .forex import (
    AccountSpec, ConversionRate, InstrumentSpec, Number, convert_quote_amount, dec,
)
from .models import MarketSnapshot, Side


@dataclass(frozen=True)
class PaperFill:
    side: Side
    price: Decimal
    timestamp: datetime
    reason: str
    slippage_price: Decimal


class PaperExecutionModel:
    """Conservative market/stop fill calculations for simulated Forex trades."""

    def __init__(self, *, max_quote_age_seconds: int = 10):
        if max_quote_age_seconds <= 0:
            raise ValueError("max_quote_age_seconds must be positive")
        self.max_quote_age_seconds = max_quote_age_seconds

    def _validate(self, snapshot: MarketSnapshot, instrument: InstrumentSpec,
                  now: datetime | None) -> tuple[Decimal, Decimal, datetime]:
        instrument.validate()
        snapshot.validate()
        if snapshot.symbol.upper() != instrument.symbol.upper():
            raise ValueError("snapshot/instrument symbol mismatch")
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise ValueError("local validation time must be timezone-aware")
        age = (current.astimezone(timezone.utc)
               - snapshot.timestamp.astimezone(timezone.utc)).total_seconds()
        if age < 0:
            raise ValueError("future market snapshot rejected")
        if age > self.max_quote_age_seconds:
            raise ValueError("stale market snapshot rejected")
        return dec(snapshot.bid, "bid"), dec(snapshot.ask, "ask"), current

    @staticmethod
    def _slippage(instrument: InstrumentSpec, slippage_pips_per_side: Number) -> Decimal:
        pips = dec(slippage_pips_per_side, "slippage_pips_per_side")
        if pips < 0:
            raise ValueError("slippage cannot be negative")
        return pips * dec(instrument.pip_size, "pip_size")

    def entry_fill(self, *, snapshot: MarketSnapshot, instrument: InstrumentSpec,
                   side: Side, slippage_pips_per_side: Number = "0",
                   now: datetime | None = None) -> PaperFill:
        bid, ask, _ = self._validate(snapshot, instrument, now)
        slip = self._slippage(instrument, slippage_pips_per_side)
        if side == Side.BUY:
            return PaperFill(side, ask + slip, snapshot.timestamp, "market_entry", slip)
        if side == Side.SELL:
            return PaperFill(side, bid - slip, snapshot.timestamp, "market_entry", slip)
        raise ValueError("unsupported trade side")

    def exit_fill(self, *, snapshot: MarketSnapshot, instrument: InstrumentSpec,
                  position_side: Side, slippage_pips_per_side: Number = "0",
                  now: datetime | None = None) -> PaperFill:
        bid, ask, _ = self._validate(snapshot, instrument, now)
        slip = self._slippage(instrument, slippage_pips_per_side)
        if position_side == Side.BUY:
            return PaperFill(position_side, bid - slip, snapshot.timestamp, "market_exit", slip)
        if position_side == Side.SELL:
            return PaperFill(position_side, ask + slip, snapshot.timestamp, "market_exit", slip)
        raise ValueError("unsupported trade side")

    def stop_fill(self, *, snapshot: MarketSnapshot, instrument: InstrumentSpec,
                  position_side: Side, stop_loss: Number,
                  slippage_pips_per_side: Number = "0",
                  now: datetime | None = None) -> PaperFill:
        bid, ask, _ = self._validate(snapshot, instrument, now)
        stop = dec(stop_loss, "stop_loss")
        if stop <= 0:
            raise ValueError("stop_loss must be positive")
        tick = dec(instrument.tick_size, "tick_size")
        if (stop / tick) != (stop / tick).to_integral_value():
            raise ValueError("stop_loss is not aligned to instrument tick size")
        slip = self._slippage(instrument, slippage_pips_per_side)
        if position_side == Side.BUY:
            if bid > stop:
                raise ValueError("BUY stop has not been triggered")
            price = min(stop, bid) - slip
        elif position_side == Side.SELL:
            if ask < stop:
                raise ValueError("SELL stop has not been triggered")
            price = max(stop, ask) + slip
        else:
            raise ValueError("unsupported trade side")
        return PaperFill(position_side, price, snapshot.timestamp, "stop_loss", slip)

    @staticmethod
    def gross_pnl_quote(*, position_side: Side, entry_price: Number,
                        exit_price: Number, lots: Number,
                        instrument: InstrumentSpec) -> Decimal:
        instrument.validate()
        entry = dec(entry_price, "entry_price")
        exit_ = dec(exit_price, "exit_price")
        quantity = dec(lots, "lots")
        if entry <= 0 or exit_ <= 0:
            raise ValueError("entry and exit prices must be positive")
        if quantity < dec(instrument.min_lot, "min_lot"):
            raise ValueError("lots below minimum")
        step = dec(instrument.lot_step, "lot_step")
        if (quantity / step) != (quantity / step).to_integral_value():
            raise ValueError("lots do not match lot step")
        units = dec(instrument.contract_size, "contract_size") * quantity
        if position_side == Side.BUY:
            return (exit_ - entry) * units
        if position_side == Side.SELL:
            return (entry - exit_) * units
        raise ValueError("unsupported trade side")

    @staticmethod
    def pnl_account_currency(*, pnl_quote: Number, instrument: InstrumentSpec,
                             account: AccountSpec,
                             conversion: ConversionRate | None,
                             now: datetime | None = None) -> Decimal:
        return convert_quote_amount(
            pnl_quote, instrument=instrument, account=account,
            conversion=conversion, now=now,
        )

    @staticmethod
    def commission_per_fill(*, lots: Number,
                            commission_per_lot_round_turn_account: Number) -> Decimal:
        quantity = dec(lots, "lots")
        commission = dec(
            commission_per_lot_round_turn_account,
            "commission_per_lot_round_turn_account",
        )
        if quantity <= 0 or commission < 0:
            raise ValueError("lots must be positive and commission non-negative")
        return quantity * commission / Decimal("2")

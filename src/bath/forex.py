"""Contract-aware Forex risk calculations for the paper-trading pipeline.

All monetary calculations use Decimal. A conversion quote must explicitly convert
the instrument's quote currency into the account currency; no implicit FX lookup
or guessed conversion is performed.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Union

from .models import MarketSnapshot, Side

Number = Union[str, int, float, Decimal]


def dec(value: Number, name: str) -> Decimal:
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{name} must be a finite decimal") from exc
    if not result.is_finite():
        raise ValueError(f"{name} must be a finite decimal")
    return result


@dataclass(frozen=True)
class InstrumentSpec:
    symbol: str
    base_currency: str
    quote_currency: str
    contract_size: Decimal
    pip_size: Decimal
    tick_size: Decimal
    min_lot: Decimal
    lot_step: Decimal

    def validate(self) -> None:
        if (not self.symbol.strip() or len(self.base_currency) != 3
                or len(self.quote_currency) != 3
                or not self.base_currency.isalpha() or not self.quote_currency.isalpha()):
            raise ValueError("valid symbol and three-letter currencies are required")
        for name in ("contract_size", "pip_size", "tick_size", "min_lot", "lot_step"):
            value = dec(getattr(self, name), name)
            if value <= 0:
                raise ValueError(f"{name} must be positive")
        if self.base_currency.upper() == self.quote_currency.upper():
            raise ValueError("base and quote currencies must differ")


@dataclass(frozen=True)
class AccountSpec:
    currency: str

    def validate(self) -> None:
        if len(self.currency) != 3 or not self.currency.isalpha():
            raise ValueError("account currency must be a three-letter code")


@dataclass(frozen=True)
class ConversionRate:
    """Rate converting one unit of from_currency into to_currency."""
    from_currency: str
    to_currency: str
    rate: Decimal
    timestamp: datetime
    source: str

    def validate(self, max_age_seconds: int, now: datetime | None = None) -> None:
        if len(self.from_currency) != 3 or len(self.to_currency) != 3:
            raise ValueError("conversion currencies must be three-letter codes")
        if self.from_currency.upper() == self.to_currency.upper():
            raise ValueError("conversion currencies must differ")
        if dec(self.rate, "conversion rate") <= 0:
            raise ValueError("conversion rate must be positive")
        if not self.source.strip() or self.timestamp.tzinfo is None:
            raise ValueError("conversion source and timezone-aware timestamp are required")
        current = now or datetime.now(timezone.utc)
        age = (current - self.timestamp.astimezone(timezone.utc)).total_seconds()
        if age < 0:
            raise ValueError("future conversion rate rejected")
        if age > max_age_seconds:
            raise ValueError("stale conversion rate rejected")


@dataclass(frozen=True)
class ForexRiskResult:
    approved_calculation: bool
    symbol: str
    side: Side
    lots: Decimal
    executable_entry: Decimal
    stop_loss: Decimal
    price_risk_quote: Decimal
    costs_quote: Decimal
    conversion_rate: Decimal
    risk_account_currency: Decimal
    account_currency: str


class ForexRiskCalculator:
    """Conservative stop-risk estimate including spread, slippage and commission.

    slippage_pips_per_side is applied once at entry and once at stop exit.
    commission_per_lot_round_turn is the provider's total round-turn fee per lot.
    This estimates risk, not margin.
    """
    def __init__(self, max_quote_age_seconds: int = 10,
                 max_conversion_age_seconds: int = 60):
        if max_quote_age_seconds <= 0 or max_conversion_age_seconds <= 0:
            raise ValueError("freshness limits must be positive")
        self.max_quote_age_seconds = max_quote_age_seconds
        self.max_conversion_age_seconds = max_conversion_age_seconds

    @staticmethod
    def _conversion_factor(instrument: InstrumentSpec, account: AccountSpec,
                           conversion: ConversionRate | None) -> Decimal:
        quote = instrument.quote_currency.upper()
        target = account.currency.upper()
        if quote == target:
            return Decimal("1")
        if conversion is None:
            raise ValueError("explicit quote-to-account conversion is required")
        source = conversion.from_currency.upper()
        destination = conversion.to_currency.upper()
        rate = dec(conversion.rate, "conversion rate")
        if source == quote and destination == target:
            return rate
        if source == target and destination == quote:
            return Decimal("1") / rate
        raise ValueError("conversion rate does not connect quote and account currencies")

    def calculate(self, *, instrument: InstrumentSpec, account: AccountSpec,
                  snapshot: MarketSnapshot, side: Side, stop_loss: Number,
                  lots: Number, conversion: ConversionRate | None = None,
                  slippage_pips_per_side: Number = "0",
                  commission_per_lot_round_turn: Number = "0",
                  now: datetime | None = None) -> ForexRiskResult:
        instrument.validate()
        account.validate()
        snapshot.validate()
        if snapshot.symbol.upper() != instrument.symbol.upper():
            raise ValueError("snapshot/instrument symbol mismatch")
        current = now or datetime.now(timezone.utc)
        quote_age = (current - snapshot.timestamp.astimezone(timezone.utc)).total_seconds()
        if quote_age < 0:
            raise ValueError("future market snapshot rejected")
        if quote_age > self.max_quote_age_seconds:
            raise ValueError("stale market snapshot rejected")

        quantity = dec(lots, "lots")
        stop = dec(stop_loss, "stop_loss")
        contract_size = dec(instrument.contract_size, "contract_size")
        pip_size = dec(instrument.pip_size, "pip_size")
        tick_size = dec(instrument.tick_size, "tick_size")
        min_lot = dec(instrument.min_lot, "min_lot")
        lot_step = dec(instrument.lot_step, "lot_step")
        slip = dec(slippage_pips_per_side, "slippage_pips_per_side")
        commission = dec(commission_per_lot_round_turn, "commission_per_lot_round_turn")
        if quantity < min_lot:
            raise ValueError("lots below minimum")
        steps = quantity / lot_step
        if steps != steps.to_integral_value():
            raise ValueError("lots do not match lot step")
        if slip < 0 or commission < 0:
            raise ValueError("slippage and commission cannot be negative")

        bid, ask = dec(snapshot.bid, "bid"), dec(snapshot.ask, "ask")
        for field_name, price in (("bid", bid), ("ask", ask), ("stop_loss", stop)):
            if (price / tick_size) != (price / tick_size).to_integral_value():
                raise ValueError(f"{field_name} is not aligned to instrument tick size")
        if side == Side.BUY:
            entry = ask
            if stop >= bid:
                raise ValueError("BUY stop must be below current bid")
        elif side == Side.SELL:
            entry = bid
            if stop <= ask:
                raise ValueError("SELL stop must be above current ask")
        else:
            raise ValueError("unsupported trade side")

        distance = abs(entry - stop) + (Decimal("2") * slip * pip_size)
        units = contract_size * quantity
        price_risk = distance * units
        costs = commission * quantity
        factor = self._conversion_factor(instrument, account, conversion)
        if conversion is not None and instrument.quote_currency.upper() != account.currency.upper():
            conversion.validate(self.max_conversion_age_seconds, current)
        total_account = (price_risk + costs) * factor
        return ForexRiskResult(
            approved_calculation=True, symbol=instrument.symbol, side=side,
            lots=quantity, executable_entry=entry, stop_loss=stop,
            price_risk_quote=price_risk, costs_quote=costs,
            conversion_rate=factor, risk_account_currency=total_account,
            account_currency=account.currency.upper(),
        )

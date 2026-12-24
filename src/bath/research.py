"""Deterministic, no-lookahead Forex backtesting with explicit execution costs."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from typing import Callable, Protocol, Sequence

from .history import Candle, CandleSeries
from .models import Side


@dataclass(frozen=True)
class TradeSignal:
    side: Side
    stop_loss: Decimal
    max_hold_bars: int | None = None

    def __post_init__(self):
        try:
            object.__setattr__(self, "stop_loss", Decimal(str(self.stop_loss)))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValueError("signal stop_loss must be a decimal") from exc

    def validate(self) -> None:
        if not isinstance(self.side, Side):
            raise ValueError("signal side is invalid")
        if not self.stop_loss.is_finite() or self.stop_loss <= 0:
            raise ValueError("signal stop_loss must be finite and positive")
        if self.max_hold_bars is not None and self.max_hold_bars < 1:
            raise ValueError("max_hold_bars must be positive")


class Strategy(Protocol):
    name: str

    def signal(self, closed_history: Sequence[Candle]) -> TradeSignal | None:
        """Return a signal using only bars already closed at decision time."""


@dataclass(frozen=True)
class BacktestConfig:
    initial_equity: Decimal = Decimal("10000")
    risk_per_trade: Decimal = Decimal("0.0025")
    contract_size: Decimal = Decimal("100000")
    pip_size: Decimal = Decimal("0.0001")
    spread_pips: Decimal = Decimal("1.2")
    slippage_pips_per_side: Decimal = Decimal("0.5")
    commission_per_lot_round_turn: Decimal = Decimal("7")
    lot_step: Decimal = Decimal("0.01")
    min_lot: Decimal = Decimal("0.01")
    max_lot: Decimal = Decimal("10")
    max_hold_bars: int = 24

    def __post_init__(self):
        for name in (
            "initial_equity", "risk_per_trade", "contract_size", "pip_size",
            "spread_pips", "slippage_pips_per_side",
            "commission_per_lot_round_turn", "lot_step", "min_lot", "max_lot",
        ):
            try:
                object.__setattr__(self, name, Decimal(str(getattr(self, name))))
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise ValueError(f"{name} must be a decimal") from exc

    def validate(self) -> None:
        positive = {
            "initial_equity": self.initial_equity,
            "risk_per_trade": self.risk_per_trade,
            "contract_size": self.contract_size,
            "pip_size": self.pip_size,
            "lot_step": self.lot_step,
            "min_lot": self.min_lot,
            "max_lot": self.max_lot,
        }
        for name, value in positive.items():
            if not value.is_finite() or value <= 0:
                raise ValueError(f"{name} must be finite and positive")
        if self.risk_per_trade >= 1:
            raise ValueError("risk_per_trade must be less than 1")
        for name, value in {
            "spread_pips": self.spread_pips,
            "slippage_pips_per_side": self.slippage_pips_per_side,
            "commission_per_lot_round_turn": self.commission_per_lot_round_turn,
        }.items():
            if not value.is_finite() or value < 0:
                raise ValueError(f"{name} must be finite and non-negative")
        if self.min_lot > self.max_lot or self.max_hold_bars < 1:
            raise ValueError("lot bounds or max_hold_bars are invalid")


@dataclass(frozen=True)
class BacktestTrade:
    side: Side
    entry_time: datetime
    exit_time: datetime
    entry_mid: Decimal
    exit_mid: Decimal
    entry_fill: Decimal
    exit_fill: Decimal
    stop_loss: Decimal
    lots: Decimal
    gross_pnl: Decimal
    spread_cost: Decimal
    slippage_cost: Decimal
    commission: Decimal
    net_pnl: Decimal
    exit_reason: str


@dataclass(frozen=True)
class EquityPoint:
    timestamp: datetime
    equity: Decimal


@dataclass(frozen=True)
class BacktestResult:
    strategy: str
    trades: tuple[BacktestTrade, ...]
    equity_curve: tuple[EquityPoint, ...]
    initial_equity: Decimal
    ending_equity: Decimal
    gross_pnl: Decimal
    spread_cost: Decimal
    slippage_cost: Decimal
    commission: Decimal
    net_pnl: Decimal
    total_return_fraction: Decimal
    max_drawdown_fraction: Decimal
    win_rate: Decimal
    profit_factor: Decimal | None


@dataclass
class _OpenTrade:
    signal: TradeSignal
    entry_bar: Candle
    entry_mid: Decimal
    entry_fill: Decimal
    lots: Decimal
    entry_spread_pips: Decimal
    bars_held: int = 0


class BacktestEngine:
    """One-position-at-a-time bar engine. Signals at close, fills at next open."""

    def __init__(self, config: BacktestConfig | None = None):
        self.config = config or BacktestConfig()
        self.config.validate()

    def _spread(self, bar: Candle) -> Decimal:
        if (bar.spread_pip_size is not None
                and bar.spread_pip_size != self.config.pip_size):
            raise ValueError("observed spread pip-size does not match backtest pip_size")
        return bar.spread_pips if bar.spread_pips is not None else self.config.spread_pips

    def _lots(self, equity: Decimal, entry: Decimal,
              stop: Decimal, entry_spread_pips: Decimal) -> Decimal:
        c = self.config
        distance = abs(entry - stop)
        conservative_spread = max(entry_spread_pips, c.spread_pips)
        cost_buffer = (
            conservative_spread + Decimal("2") * c.slippage_pips_per_side
        ) * c.pip_size
        risk_per_lot = (
            (distance + cost_buffer) * c.contract_size
            + c.commission_per_lot_round_turn
        )
        if risk_per_lot <= 0:
            return Decimal("0")
        raw = min(
            (equity * c.risk_per_trade) / risk_per_lot,
            c.max_lot,
        )
        lots = (raw / c.lot_step).to_integral_value(rounding=ROUND_DOWN) * c.lot_step
        return lots if lots >= c.min_lot else Decimal("0")

    def _costs(self, lots: Decimal, entry_spread_pips: Decimal,
               exit_spread_pips: Decimal) -> tuple[Decimal, Decimal, Decimal]:
        c = self.config
        average_spread = (entry_spread_pips + exit_spread_pips) / Decimal("2")
        spread = average_spread * c.pip_size * c.contract_size * lots
        slippage = (
            Decimal("2") * c.slippage_pips_per_side
            * c.pip_size * c.contract_size * lots
        )
        commission = c.commission_per_lot_round_turn * lots
        return spread, slippage, commission

    def _close(self, position: _OpenTrade, bar: Candle, mid_exit: Decimal,
               reason: str) -> BacktestTrade:
        c = self.config
        direction = Decimal("1") if position.signal.side == Side.BUY else Decimal("-1")
        exit_spread = self._spread(bar)
        half_spread = exit_spread * c.pip_size / Decimal("2")
        slip = c.slippage_pips_per_side * c.pip_size
        exit_fill = mid_exit - direction * (half_spread + slip)
        gross = (mid_exit - position.entry_mid) * direction * c.contract_size * position.lots
        spread, slippage, commission = self._costs(
            position.lots, position.entry_spread_pips, exit_spread
        )
        net = gross - spread - slippage - commission
        return BacktestTrade(
            side=position.signal.side,
            entry_time=position.entry_bar.open_time,
            exit_time=bar.close_time,
            entry_mid=position.entry_mid,
            exit_mid=mid_exit,
            entry_fill=position.entry_fill,
            exit_fill=exit_fill,
            stop_loss=position.signal.stop_loss,
            lots=position.lots,
            gross_pnl=gross,
            spread_cost=spread,
            slippage_cost=slippage,
            commission=commission,
            net_pnl=net,
            exit_reason=reason,
        )

    def _stop_exit(self, position: _OpenTrade, bar: Candle) -> Decimal | None:
        stop = position.signal.stop_loss
        if position.signal.side == Side.BUY:
            if bar.low <= stop:
                return min(bar.open, stop)
        elif bar.high >= stop:
            return max(bar.open, stop)
        return None

    def _mark_equity(self, balance: Decimal, position: _OpenTrade | None,
                     bar: Candle) -> Decimal:
        if position is None:
            return balance
        direction = Decimal("1") if position.signal.side == Side.BUY else Decimal("-1")
        gross = (bar.close - position.entry_mid) * direction * self.config.contract_size * position.lots
        spread, slippage, commission = self._costs(
            position.lots, position.entry_spread_pips, self._spread(bar)
        )
        return balance + gross - spread - slippage - commission

    def run(self, series: CandleSeries, strategy: Strategy, *,
            start_index: int = 0, end_index: int | None = None) -> BacktestResult:
        self.config.validate()
        if series.price_type != "mid":
            raise ValueError("backtest requires explicitly identified mid-price candles")
        bars = series.candles
        end = len(bars) if end_index is None else end_index
        if (start_index < 0 or end > len(bars) or start_index >= end
                or end - start_index < 2):
            raise ValueError("backtest window must contain at least two valid bars")
        balance = self.config.initial_equity
        position: _OpenTrade | None = None
        pending: TradeSignal | None = None
        trades: list[BacktestTrade] = []
        equity_curve: list[EquityPoint] = [
            EquityPoint(bars[start_index].open_time, balance)
        ]

        for index in range(start_index, end):
            bar = bars[index]
            if position is None and pending is not None:
                pending.validate()
                direction = Decimal("1") if pending.side == Side.BUY else Decimal("-1")
                if ((pending.side == Side.BUY and pending.stop_loss >= bar.open)
                        or (pending.side == Side.SELL and pending.stop_loss <= bar.open)):
                    pending = None
                else:
                    entry_spread = self._spread(bar)
                    lots = self._lots(balance, bar.open, pending.stop_loss, entry_spread)
                    if lots > 0:
                        half_spread = entry_spread * self.config.pip_size / Decimal("2")
                        slip = self.config.slippage_pips_per_side * self.config.pip_size
                        entry_fill = bar.open + direction * (half_spread + slip)
                        position = _OpenTrade(
                            pending, bar, bar.open, entry_fill, lots, entry_spread
                        )
                    pending = None

            if position is not None:
                stop_exit = self._stop_exit(position, bar)
                if stop_exit is not None:
                    trade = self._close(position, bar, stop_exit, "stop_loss")
                    trades.append(trade)
                    balance += trade.net_pnl
                    position = None
                else:
                    position.bars_held += 1
                    hold_limit = (
                        position.signal.max_hold_bars
                        if position.signal.max_hold_bars is not None
                        else self.config.max_hold_bars
                    )
                    if position.bars_held >= hold_limit:
                        trade = self._close(position, bar, bar.close, "time_exit")
                        trades.append(trade)
                        balance += trade.net_pnl
                        position = None

            equity_curve.append(EquityPoint(
                bar.close_time, self._mark_equity(balance, position, bar)
            ))

            if position is None and index < end - 1:
                visible_history = tuple(bars[:index + 1])
                pending = strategy.signal(visible_history)
                if pending is not None:
                    pending.validate()

        if position is not None:
            last = bars[end - 1]
            trade = self._close(position, last, last.close, "end_of_data")
            trades.append(trade)
            balance += trade.net_pnl
            equity_curve[-1] = EquityPoint(last.close_time, balance)

        gross = sum((trade.gross_pnl for trade in trades), Decimal("0"))
        spread = sum((trade.spread_cost for trade in trades), Decimal("0"))
        slippage = sum((trade.slippage_cost for trade in trades), Decimal("0"))
        commission = sum((trade.commission for trade in trades), Decimal("0"))
        net = sum((trade.net_pnl for trade in trades), Decimal("0"))
        wins = sum(1 for trade in trades if trade.net_pnl > 0)
        losses = sum((trade.net_pnl for trade in trades if trade.net_pnl < 0), Decimal("0"))
        gains = sum((trade.net_pnl for trade in trades if trade.net_pnl > 0), Decimal("0"))
        peak = self.config.initial_equity
        max_drawdown = Decimal("0")
        for point in equity_curve:
            peak = max(peak, point.equity)
            if peak > 0:
                max_drawdown = max(max_drawdown, (peak - point.equity) / peak)
        profit_factor = gains / abs(losses) if losses < 0 else None
        count = len(trades)
        return BacktestResult(
            strategy=getattr(strategy, "name", strategy.__class__.__name__),
            trades=tuple(trades),
            equity_curve=tuple(equity_curve),
            initial_equity=self.config.initial_equity,
            ending_equity=balance,
            gross_pnl=gross,
            spread_cost=spread,
            slippage_cost=slippage,
            commission=commission,
            net_pnl=net,
            total_return_fraction=net / self.config.initial_equity,
            max_drawdown_fraction=max_drawdown,
            win_rate=Decimal(wins) / Decimal(count) if count else Decimal("0"),
            profit_factor=profit_factor,
        )


class SmaCrossStrategy:
    """Research baseline only; not a claim of edge or production strategy."""

    name = "sma-crossover-baseline"

    def __init__(self, fast_period: int = 5, slow_period: int = 20,
                 stop_distance_pips: str = "20", pip_size: str = "0.0001",
                 max_hold_bars: int = 24):
        if fast_period < 1 or slow_period <= fast_period or max_hold_bars < 1:
            raise ValueError("moving-average periods or holding limit are invalid")
        self.fast_period = fast_period
        self.slow_period = slow_period
        stop_pips = Decimal(str(stop_distance_pips))
        pip = Decimal(str(pip_size))
        if (not stop_pips.is_finite() or stop_pips <= 0
                or not pip.is_finite() or pip <= 0):
            raise ValueError("stop distance and pip size must be finite and positive")
        self.stop_distance = stop_pips * pip
        if not self.stop_distance.is_finite() or self.stop_distance <= 0:
            raise ValueError("stop distance must be finite and positive")
        self.max_hold_bars = max_hold_bars

    @staticmethod
    def _mean(values: Sequence[Decimal]) -> Decimal:
        return sum(values, Decimal("0")) / Decimal(len(values))

    def signal(self, closed_history: Sequence[Candle]) -> TradeSignal | None:
        needed = self.slow_period + 1
        if len(closed_history) < needed:
            return None
        closes = [bar.close for bar in closed_history]
        current_fast = self._mean(closes[-self.fast_period:])
        current_slow = self._mean(closes[-self.slow_period:])
        previous_fast = self._mean(closes[-self.fast_period - 1:-1])
        previous_slow = self._mean(closes[-self.slow_period - 1:-1])
        last_close = closes[-1]
        if previous_fast <= previous_slow and current_fast > current_slow:
            return TradeSignal(
                Side.BUY, last_close - self.stop_distance, self.max_hold_bars
            )
        if previous_fast >= previous_slow and current_fast < current_slow:
            return TradeSignal(
                Side.SELL, last_close + self.stop_distance, self.max_hold_bars
            )
        return None


@dataclass(frozen=True)
class WalkForwardFold:
    train_start: int
    train_end: int
    test_start: int
    test_end: int


def walk_forward_folds(total_bars: int, *, train_bars: int, test_bars: int,
                       purge_bars: int, step_bars: int | None = None) -> tuple[WalkForwardFold, ...]:
    if total_bars < 1 or train_bars < 1 or test_bars < 2 or purge_bars < 0:
        raise ValueError("walk-forward sizes are invalid")
    step = step_bars if step_bars is not None else test_bars
    if step < test_bars:
        raise ValueError("step_bars must be at least test_bars to prevent overlapping test windows")
    folds = []
    train_start = 0
    while True:
        train_end = train_start + train_bars
        test_start = train_end + purge_bars
        test_end = test_start + test_bars
        if test_end > total_bars:
            break
        folds.append(WalkForwardFold(train_start, train_end, test_start, test_end))
        train_start += step
    return tuple(folds)


@dataclass(frozen=True)
class WalkForwardFoldResult:
    fold: WalkForwardFold
    training_bar_count: int
    test_bar_count: int
    result: BacktestResult


@dataclass(frozen=True)
class WalkForwardReport:
    folds: tuple[WalkForwardFoldResult, ...]

    @property
    def total_trades(self) -> int:
        return sum(len(item.result.trades) for item in self.folds)

    @property
    def total_net_pnl(self) -> Decimal:
        return sum(
            (item.result.net_pnl for item in self.folds), Decimal("0")
        )

    @property
    def total_gross_pnl(self) -> Decimal:
        return sum((item.result.gross_pnl for item in self.folds), Decimal("0"))

    @property
    def total_spread_cost(self) -> Decimal:
        return sum((item.result.spread_cost for item in self.folds), Decimal("0"))

    @property
    def total_slippage_cost(self) -> Decimal:
        return sum((item.result.slippage_cost for item in self.folds), Decimal("0"))

    @property
    def total_commission(self) -> Decimal:
        return sum((item.result.commission for item in self.folds), Decimal("0"))

    @property
    def profitable_folds(self) -> int:
        return sum(1 for item in self.folds if item.result.net_pnl > 0)

    @property
    def mean_fold_return(self) -> Decimal:
        if not self.folds:
            return Decimal("0")
        return sum(
            (item.result.total_return_fraction for item in self.folds),
            Decimal("0"),
        ) / Decimal(len(self.folds))

    @property
    def worst_fold_drawdown(self) -> Decimal:
        return max(
            (item.result.max_drawdown_fraction for item in self.folds),
            default=Decimal("0"),
        )


class WalkForwardEvaluator:
    """Train each fold on past-only data and evaluate trades only in its test window."""

    def __init__(self, config: BacktestConfig | None = None):
        self.config = config or BacktestConfig()
        self.config.validate()

    def evaluate(self, series: CandleSeries,
                 strategy_factory: Callable[[CandleSeries], Strategy], *,
                 train_bars: int, test_bars: int, purge_bars: int,
                 step_bars: int | None = None) -> WalkForwardReport:
        if series.price_type != "mid":
            raise ValueError("walk-forward evaluation requires mid-price candles")
        folds = walk_forward_folds(
            len(series.candles), train_bars=train_bars,
            test_bars=test_bars, purge_bars=purge_bars,
            step_bars=step_bars,
        )
        if not folds:
            raise ValueError("dataset is too short for the requested walk-forward plan")
        engine = BacktestEngine(self.config)
        results = []
        for fold in folds:
            training = CandleSeries(
                series.symbol,
                series.timeframe,
                series.candles[fold.train_start:fold.train_end],
                series.source,
                price_type=series.price_type,
            )
            strategy = strategy_factory(training)
            test_result = engine.run(
                series, strategy,
                start_index=fold.test_start,
                end_index=fold.test_end,
            )
            results.append(WalkForwardFoldResult(
                fold=fold,
                training_bar_count=len(training.candles),
                test_bar_count=fold.test_end - fold.test_start,
                result=test_result,
            ))
        return WalkForwardReport(tuple(results))

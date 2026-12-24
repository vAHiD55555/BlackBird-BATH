from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from bath.history import Candle, CandleSeries
from bath.models import Side
from bath.research import (
    BacktestConfig, BacktestEngine, SmaCrossStrategy, TradeSignal,
    WalkForwardEvaluator, walk_forward_folds,
)


START = datetime(2026, 12, 23, 9, 0, tzinfo=timezone.utc)


def bar(minute, opened, high, low, closed, spread_pips=None):
    return Candle(
        "EURUSD", "M1", START + timedelta(minutes=minute),
        Decimal(opened), Decimal(high), Decimal(low), Decimal(closed),
        spread_pips=Decimal(str(spread_pips)) if spread_pips is not None else None,
    )


def sample_series(*bars):
    return CandleSeries("EURUSD", "M1", tuple(bars), "synthetic-test", price_type="mid")


class OneShotStrategy:
    name = "one-shot-test"

    def __init__(self, stop="1.0990"):
        self.stop = Decimal(stop)
        self.seen_lengths = []

    def signal(self, closed_history):
        self.seen_lengths.append(len(closed_history))
        if len(closed_history) == 1:
            return TradeSignal(Side.BUY, self.stop)
        return None


def standard_bars():
    return sample_series(
        bar(0, "1.1000", "1.1010", "1.0995", "1.1000"),
        bar(1, "1.1001", "1.1005", "1.0995", "1.1002"),
        bar(2, "1.1010", "1.1012", "1.0988", "1.0990"),
    )


def test_backtest_executes_signal_on_next_bar_and_models_all_costs():
    strategy = OneShotStrategy()
    result = BacktestEngine().run(standard_bars(), strategy)
    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.entry_time == START + timedelta(minutes=1)
    assert trade.exit_time == START + timedelta(minutes=3)
    assert trade.entry_mid == Decimal("1.1001")
    assert trade.exit_mid == Decimal("1.0990")
    assert trade.lots == Decimal("0.17")
    assert trade.entry_fill == Decimal("1.10021")
    assert trade.exit_fill == Decimal("1.09889")
    assert trade.gross_pnl == Decimal("-18.700000")
    assert trade.spread_cost == Decimal("2.040000")
    assert trade.slippage_cost == Decimal("1.700000")
    assert trade.commission == Decimal("1.19")
    assert trade.net_pnl == Decimal("-23.630000")
    assert result.ending_equity == Decimal("9976.370000")
    assert result.net_pnl == Decimal("-23.630000")


def test_strategy_receives_only_history_closed_before_next_execution():
    class RecordingNoSignal:
        def __init__(self):
            self.histories = []
        def signal(self, closed_history):
            self.histories.append(tuple(closed_history))
            return None

    strategy = RecordingNoSignal()
    BacktestEngine().run(standard_bars(), strategy)
    assert [len(history) for history in strategy.histories] == [1, 2]
    assert strategy.histories[0][-1].open_time == START
    assert strategy.histories[1][-1].open_time == START + timedelta(minutes=1)


def test_gap_through_stop_fills_at_adverse_bar_open():
    series = sample_series(
        bar(0, "1.1000", "1.1010", "1.0995", "1.1000"),
        bar(1, "1.1001", "1.1005", "1.0995", "1.1002"),
        bar(2, "1.0985", "1.0990", "1.0980", "1.0988"),
    )
    trade = BacktestEngine().run(series, OneShotStrategy()).trades[0]
    assert trade.exit_reason == "stop_loss"
    assert trade.exit_mid == Decimal("1.0985")


def test_entry_is_skipped_when_next_open_gaps_beyond_stop():
    series = sample_series(
        bar(0, "1.1000", "1.1010", "1.0995", "1.1000"),
        bar(1, "1.0985", "1.0990", "1.0980", "1.0988"),
        bar(2, "1.0988", "1.0990", "1.0980", "1.0985"),
    )
    result = BacktestEngine().run(series, OneShotStrategy())
    assert result.trades == ()


def test_time_exit_uses_bar_close_and_charges_round_turn_costs():
    config = BacktestConfig(max_hold_bars=1)
    series = sample_series(
        bar(0, "1.1000", "1.1010", "1.0995", "1.1000"),
        bar(1, "1.1001", "1.1005", "1.0995", "1.1002"),
        bar(2, "1.1002", "1.1005", "1.0995", "1.1003"),
    )
    trade = BacktestEngine(config).run(series, OneShotStrategy()).trades[0]
    assert trade.exit_reason == "time_exit"
    assert trade.exit_time == START + timedelta(minutes=2)


def test_end_of_data_closes_open_position_deterministically():
    series = sample_series(
        bar(0, "1.1000", "1.1010", "1.0995", "1.1000"),
        bar(1, "1.1001", "1.1005", "1.0995", "1.1002"),
    )
    trade = BacktestEngine(BacktestConfig(max_hold_bars=10)).run(
        series, OneShotStrategy()
    ).trades[0]
    assert trade.exit_reason == "end_of_data"
    assert trade.exit_time == START + timedelta(minutes=2)


def test_no_signal_baseline_returns_no_trades_and_zero_return():
    class NoSignal:
        def signal(self, closed_history):
            return None
    result = BacktestEngine().run(standard_bars(), NoSignal())
    assert result.trades == ()
    assert result.ending_equity == result.initial_equity
    assert result.total_return_fraction == 0
    assert result.win_rate == 0


def test_sma_crossover_waits_for_closed_history_lookback():
    strategy = SmaCrossStrategy(fast_period=2, slow_period=3)
    bars = tuple(
        bar(i, "1.1000", "1.1010", "1.0990", "1.1000")
        for i in range(3)
    )
    assert strategy.signal(bars[:3]) is None


def test_walk_forward_folds_keep_purge_gap_between_train_and_test():
    folds = walk_forward_folds(
        100, train_bars=40, test_bars=20, purge_bars=5, step_bars=20
    )
    assert len(folds) == 2
    assert folds[0].train_end == 40
    assert folds[0].test_start == 45
    assert folds[1].train_start == 20
    assert folds[1].test_start - folds[1].train_end == 5


def test_walk_forward_rejects_invalid_sizes():
    with pytest.raises(ValueError, match="invalid"):
        walk_forward_folds(100, train_bars=0, test_bars=20, purge_bars=5)


def test_backtest_rejects_invalid_cost_configuration():
    with pytest.raises(ValueError, match="spread_pips"):
        BacktestEngine(BacktestConfig(spread_pips=Decimal("-1")))


def test_backtest_rejects_bid_or_unknown_price_series():
    bars = standard_bars().candles
    bid_series = CandleSeries("EURUSD", "M1", bars, "dukascopy:bid", price_type="bid")
    with pytest.raises(ValueError, match="mid-price"):
        BacktestEngine().run(bid_series, OneShotStrategy())


def test_backtest_uses_observed_per_bar_spread_when_available():
    series = sample_series(
        bar(0, "1.1000", "1.1010", "1.0995", "1.1000", "1"),
        bar(1, "1.1001", "1.1005", "1.0995", "1.1002", "2"),
        bar(2, "1.1010", "1.1012", "1.0988", "1.0990", "4"),
    )
    trade = BacktestEngine().run(series, OneShotStrategy()).trades[0]
    assert trade.lots == Decimal("0.17")
    assert trade.entry_fill == Decimal("1.10025")
    assert trade.exit_fill == Decimal("1.09875")
    assert trade.spread_cost == Decimal("5.100000")
    assert trade.net_pnl == Decimal("-26.690000")


def test_backtest_can_run_only_a_test_window_with_prior_history_context():
    class SignalAfterTwoBars:
        def signal(self, closed_history):
            if len(closed_history) == 2:
                return TradeSignal(Side.BUY, Decimal("1.0990"))
            return None

    result = BacktestEngine().run(
        standard_bars(), SignalAfterTwoBars(), start_index=1, end_index=3
    )
    assert len(result.trades) == 1
    assert result.trades[0].entry_time == START + timedelta(minutes=2)
    assert result.equity_curve[0].timestamp == START + timedelta(minutes=1)


def test_backtest_rejects_invalid_test_window():
    with pytest.raises(ValueError, match="window"):
        BacktestEngine().run(
            standard_bars(), OneShotStrategy(), start_index=2, end_index=3
        )


def test_walk_forward_evaluator_trains_on_past_and_trades_only_test_windows():
    bars = tuple(
        Candle(
            "EURUSD", "H1", START + timedelta(hours=index),
            Decimal("1.1000"), Decimal("1.1010"),
            Decimal("1.0990"), Decimal("1.1000"),
            source="walk-forward-fixture",
        )
        for index in range(100)
    )
    series = CandleSeries(
        "EURUSD", "H1", bars, "walk-forward-fixture", price_type="mid"
    )
    seen_training = []

    class NoSignal:
        def signal(self, closed_history):
            return None

    def factory(training_series):
        seen_training.append((
            len(training_series.candles),
            training_series.candles[-1].open_time,
        ))
        return NoSignal()

    report = WalkForwardEvaluator().evaluate(
        series, factory, train_bars=20, test_bars=10,
        purge_bars=5, step_bars=10,
    )
    assert len(report.folds) == 7
    assert all(item.training_bar_count == 20 for item in report.folds)
    assert all(item.test_bar_count == 10 for item in report.folds)
    assert seen_training[0][1] == START + timedelta(hours=19)
    assert report.folds[0].fold.test_start == 25
    assert report.folds[0].result.equity_curve[0].timestamp == bars[25].open_time
    assert report.total_trades == 0
    assert report.profitable_folds == 0
    assert report.mean_fold_return == 0
    assert report.worst_fold_drawdown == 0


def test_walk_forward_rejects_overlapping_test_windows():
    with pytest.raises(ValueError, match="overlapping"):
        walk_forward_folds(
            100, train_bars=20, test_bars=10, purge_bars=5, step_bars=5
        )


def test_backtest_lot_cap_is_rounded_down_to_valid_lot_step():
    config = BacktestConfig(
        max_lot=Decimal("0.015"),
        min_lot=Decimal("0.01"),
        lot_step=Decimal("0.01"),
    )
    lots = BacktestEngine(config)._lots(
        Decimal("10000"), Decimal("1.1000"), Decimal("1.0990"),
        Decimal("1.0"),
    )
    assert lots == Decimal("0.01")
    assert lots / config.lot_step == (lots / config.lot_step).to_integral_value()


def test_backtest_rejects_observed_spread_with_mismatched_pip_unit():
    bars = list(standard_bars().candles)
    bars[1] = Candle(
        bars[1].symbol, bars[1].timeframe, bars[1].open_time,
        bars[1].open, bars[1].high, bars[1].low, bars[1].close,
        bars[1].volume, bars[1].source,
        spread_pips=Decimal("1.2"), spread_pip_size=Decimal("0.01"),
    )
    series = CandleSeries(
        "EURUSD", "M1", tuple(bars), "unit-test", price_type="mid"
    )
    with pytest.raises(ValueError, match="pip-size"):
        BacktestEngine(BacktestConfig(pip_size=Decimal("0.0001"))).run(
            series, OneShotStrategy()
        )

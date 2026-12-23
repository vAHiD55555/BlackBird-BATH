from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from bath.forex import AccountSpec, ConversionRate, InstrumentSpec
from bath.models import MarketSnapshot, Side
from bath.paper import PaperExecutionModel

NOW = datetime.now(timezone.utc)


def instrument(symbol="EURUSD", quote_currency="USD"):
    return InstrumentSpec(
        symbol, "EUR", quote_currency, Decimal("100000"),
        Decimal("0.01") if quote_currency == "JPY" else Decimal("0.0001"),
        Decimal("0.001") if quote_currency == "JPY" else Decimal("0.00001"),
        Decimal("0.01"), Decimal("0.01"),
    )


def snapshot(symbol="EURUSD", bid=1.0999, ask=1.1001, timestamp=NOW):
    return MarketSnapshot(symbol, bid, ask, timestamp, "biquote:feed")


def test_entry_fills_use_correct_side_and_adverse_slippage():
    model = PaperExecutionModel()
    buy = model.entry_fill(
        snapshot=snapshot(), instrument=instrument(), side=Side.BUY,
        slippage_pips_per_side="0.5", now=NOW,
    )
    sell = model.entry_fill(
        snapshot=snapshot(), instrument=instrument(), side=Side.SELL,
        slippage_pips_per_side="0.5", now=NOW,
    )
    assert buy.price == Decimal("1.10015")
    assert sell.price == Decimal("1.09985")


def test_exit_fills_use_correct_side_and_adverse_slippage():
    model = PaperExecutionModel()
    buy_exit = model.exit_fill(
        snapshot=snapshot(), instrument=instrument(), position_side=Side.BUY,
        slippage_pips_per_side="0.5", now=NOW,
    )
    sell_exit = model.exit_fill(
        snapshot=snapshot(), instrument=instrument(), position_side=Side.SELL,
        slippage_pips_per_side="0.5", now=NOW,
    )
    assert buy_exit.price == Decimal("1.09985")
    assert sell_exit.price == Decimal("1.10015")


def test_buy_stop_fill_accounts_for_gap_below_stop():
    model = PaperExecutionModel()
    fill = model.stop_fill(
        snapshot=snapshot(bid=1.0980, ask=1.0982), instrument=instrument(),
        position_side=Side.BUY, stop_loss="1.0990",
        slippage_pips_per_side="0.5", now=NOW,
    )
    assert fill.price == Decimal("1.09795")
    assert fill.reason == "stop_loss"


def test_sell_stop_fill_accounts_for_gap_above_stop():
    model = PaperExecutionModel()
    fill = model.stop_fill(
        snapshot=snapshot(bid=1.1018, ask=1.1020), instrument=instrument(),
        position_side=Side.SELL, stop_loss="1.1010",
        slippage_pips_per_side="0.5", now=NOW,
    )
    assert fill.price == Decimal("1.10205")


def test_stop_fill_rejects_untriggered_stop():
    with pytest.raises(ValueError, match="not been triggered"):
        PaperExecutionModel().stop_fill(
            snapshot=snapshot(), instrument=instrument(),
            position_side=Side.BUY, stop_loss="1.0990", now=NOW,
        )


def test_gross_pnl_buy_and_sell():
    model = PaperExecutionModel()
    buy_pnl = model.gross_pnl_quote(
        position_side=Side.BUY, entry_price="1.1000", exit_price="1.1010",
        lots="0.10", instrument=instrument(),
    )
    sell_pnl = model.gross_pnl_quote(
        position_side=Side.SELL, entry_price="1.1000", exit_price="1.0990",
        lots="0.10", instrument=instrument(),
    )
    assert buy_pnl == Decimal("10.0000")
    assert sell_pnl == Decimal("10.0000")


def test_signed_pnl_uses_adverse_conversion_side():
    conversion = ConversionRate(
        "JPY", "USD", Decimal("0.00669"), Decimal("0.00671"), NOW, "fx-feed"
    )
    model = PaperExecutionModel()
    positive = model.pnl_account_currency(
        pnl_quote="1000", instrument=instrument("EURJPY", "JPY"),
        account=AccountSpec("USD"), conversion=conversion, now=NOW,
    )
    negative = model.pnl_account_currency(
        pnl_quote="-1000", instrument=instrument("EURJPY", "JPY"),
        account=AccountSpec("USD"), conversion=conversion, now=NOW,
    )
    assert positive == Decimal("6.69000")
    assert negative == Decimal("-6.71000")


def test_inverse_signed_pnl_uses_adverse_conversion_side():
    conversion = ConversionRate(
        "USD", "JPY", Decimal("149.99"), Decimal("150.01"), NOW, "fx-feed"
    )
    model = PaperExecutionModel()
    positive = model.pnl_account_currency(
        pnl_quote="1000", instrument=instrument("EURJPY", "JPY"),
        account=AccountSpec("USD"), conversion=conversion, now=NOW,
    )
    negative = model.pnl_account_currency(
        pnl_quote="-1000", instrument=instrument("EURJPY", "JPY"),
        account=AccountSpec("USD"), conversion=conversion, now=NOW,
    )
    assert positive == Decimal("1000") / Decimal("150.01")
    assert negative == Decimal("-1000") / Decimal("149.99")


def test_round_turn_commission_is_split_across_two_fills():
    result = PaperExecutionModel.commission_per_fill(
        lots="0.10", commission_per_lot_round_turn_account="7"
    )
    assert result == Decimal("0.35")


def test_paper_fill_rejects_stale_and_future_quotes():
    model = PaperExecutionModel(max_quote_age_seconds=10)
    with pytest.raises(ValueError, match="stale"):
        model.entry_fill(
            snapshot=snapshot(timestamp=NOW - timedelta(seconds=11)),
            instrument=instrument(), side=Side.BUY, now=NOW,
        )
    with pytest.raises(ValueError, match="future"):
        model.entry_fill(
            snapshot=snapshot(timestamp=NOW + timedelta(seconds=1)),
            instrument=instrument(), side=Side.BUY, now=NOW,
        )


def test_gross_pnl_rejects_invalid_lot_step():
    with pytest.raises(ValueError, match="lot step"):
        PaperExecutionModel.gross_pnl_quote(
            position_side=Side.BUY, entry_price="1.1000", exit_price="1.1010",
            lots="0.015", instrument=instrument(),
        )

def test_paper_fill_rejects_non_positive_stop_and_prices():
    with pytest.raises(ValueError, match="stop_loss must be positive"):
        PaperExecutionModel().stop_fill(
            snapshot=snapshot(bid=1.0980, ask=1.0982), instrument=instrument(),
            position_side=Side.BUY, stop_loss="0", now=NOW,
        )
    with pytest.raises(ValueError, match="prices must be positive"):
        PaperExecutionModel.gross_pnl_quote(
            position_side=Side.BUY, entry_price="0", exit_price="1.1010",
            lots="0.10", instrument=instrument(),
        )


def test_fill_timestamp_uses_execution_clock_not_quote_timestamp():
    quote_time = NOW - timedelta(seconds=3)
    fill = PaperExecutionModel().entry_fill(
        snapshot=snapshot(timestamp=quote_time), instrument=instrument(),
        side=Side.BUY, now=NOW,
    )
    assert fill.timestamp == NOW

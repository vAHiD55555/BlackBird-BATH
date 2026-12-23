from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from bath.forex import AccountSpec, ConversionRate, ForexRiskCalculator, InstrumentSpec
from bath.models import MarketSnapshot, Side

NOW = datetime.now(timezone.utc)


def instrument(symbol="EURUSD", quote_currency="USD"):
    return InstrumentSpec(
        symbol, "EUR", quote_currency,
        Decimal("100000"),
        Decimal("0.01") if quote_currency == "JPY" else Decimal("0.0001"),
        Decimal("0.001") if quote_currency == "JPY" else Decimal("0.00001"),
        Decimal("0.01"), Decimal("0.01"),
    )


def quote(symbol="EURUSD", bid="1.0999", ask="1.1001", at=NOW):
    return MarketSnapshot(symbol, float(bid), float(ask), at, "test-feed")


def test_buy_uses_ask_and_includes_spread_and_two_sided_slippage():
    result = ForexRiskCalculator().calculate(
        instrument=instrument(), account=AccountSpec("USD"),
        snapshot=quote(), side=Side.BUY, stop_loss="1.0990", lots="0.10",
        slippage_pips_per_side="0.5",
        commission_per_lot_round_turn_account="7", now=NOW,
    )
    assert result.executable_entry == Decimal("1.1001")
    assert result.price_risk_quote == Decimal("12.0")
    assert result.commission_account_currency == Decimal("0.70")
    assert result.risk_account_currency == Decimal("12.700")


def test_sell_uses_bid_and_checks_stop_against_ask():
    result = ForexRiskCalculator().calculate(
        instrument=instrument(), account=AccountSpec("USD"),
        snapshot=quote(), side=Side.SELL, stop_loss="1.1010",
        lots="0.10", now=NOW,
    )
    assert result.executable_entry == Decimal("1.0999")
    assert result.price_risk_quote == Decimal("11.0000")


def test_quote_currency_conversion_is_explicit_and_applied():
    conversion = ConversionRate("JPY", "USD", Decimal("0.00669"), Decimal("0.00671"), NOW, "fx-feed")
    result = ForexRiskCalculator().calculate(
        instrument=instrument("EURJPY", "JPY"), account=AccountSpec("USD"),
        snapshot=quote("EURJPY", "160.00", "160.02"), side=Side.BUY,
        stop_loss="159.90", lots="0.10", conversion=conversion, now=NOW,
    )
    assert result.risk_account_currency == Decimal("8.052000")


def test_inverse_conversion_is_supported():
    conversion = ConversionRate("USD", "JPY", Decimal("149.99"), Decimal("150.01"), NOW, "fx-feed")
    result = ForexRiskCalculator().calculate(
        instrument=instrument("EURJPY", "JPY"), account=AccountSpec("USD"),
        snapshot=quote("EURJPY", "160.00", "160.02"), side=Side.BUY,
        stop_loss="159.90", lots="0.10", conversion=conversion, now=NOW,
    )
    assert result.conversion_rate == Decimal(1) / Decimal("149.99")


@pytest.mark.parametrize("age", [11, 3600])
def test_stale_quote_rejected(age):
    old = NOW - timedelta(seconds=age)
    with pytest.raises(ValueError, match="stale market snapshot"):
        ForexRiskCalculator(max_quote_age_seconds=10).calculate(
            instrument=instrument(), account=AccountSpec("USD"),
            snapshot=quote(at=old), side=Side.BUY, stop_loss="1.0990",
            lots="0.10", now=NOW,
        )


def test_stale_conversion_rejected():
    old = NOW - timedelta(seconds=61)
    conversion = ConversionRate("JPY", "USD", Decimal("0.00669"), Decimal("0.00671"), old, "fx-feed")
    with pytest.raises(ValueError, match="stale conversion"):
        ForexRiskCalculator().calculate(
            instrument=instrument("EURJPY", "JPY"), account=AccountSpec("USD"),
            snapshot=quote("EURJPY", "160.00", "160.02"), side=Side.BUY,
            stop_loss="159.90", lots="0.10", conversion=conversion, now=NOW,
        )


def test_missing_conversion_rejected():
    with pytest.raises(ValueError, match="explicit quote-to-account"):
        ForexRiskCalculator().calculate(
            instrument=instrument("EURJPY", "JPY"), account=AccountSpec("USD"),
            snapshot=quote("EURJPY", "160.00", "160.02"), side=Side.BUY,
            stop_loss="159.90", lots="0.10", now=NOW,
        )


def test_wrong_side_stop_rejected():
    with pytest.raises(ValueError, match="BUY stop"):
        ForexRiskCalculator().calculate(
            instrument=instrument(), account=AccountSpec("USD"),
            snapshot=quote(), side=Side.BUY, stop_loss="1.1000",
            lots="0.10", now=NOW,
        )


def test_invalid_lot_step_rejected():
    with pytest.raises(ValueError, match="lot step"):
        ForexRiskCalculator().calculate(
            instrument=instrument(), account=AccountSpec("USD"),
            snapshot=quote(), side=Side.BUY, stop_loss="1.0990",
            lots="0.015", now=NOW,
        )


def test_nan_commission_rejected():
    with pytest.raises(ValueError, match="finite decimal"):
        ForexRiskCalculator().calculate(
            instrument=instrument(), account=AccountSpec("USD"),
            snapshot=quote(), side=Side.BUY, stop_loss="1.0990",
            lots="0.10", commission_per_lot_round_turn_account="NaN", now=NOW,
        )

def test_stop_price_must_align_to_instrument_tick():
    with pytest.raises(ValueError, match="tick size"):
        ForexRiskCalculator().calculate(
            instrument=instrument(), account=AccountSpec("USD"),
            snapshot=quote(), side=Side.BUY, stop_loss="1.099001",
            lots="0.10", now=NOW,
        )

def test_jpy_pair_uses_explicit_jpy_pip_size_for_slippage():
    conversion = ConversionRate("JPY", "USD", Decimal("0.00669"), Decimal("0.00671"), NOW, "fx-feed")
    result = ForexRiskCalculator().calculate(
        instrument=instrument("EURJPY", "JPY"), account=AccountSpec("USD"),
        snapshot=quote("EURJPY", "160.00", "160.02"), side=Side.BUY,
        stop_loss="159.90", lots="0.10", conversion=conversion,
        slippage_pips_per_side="1", now=NOW,
    )
    assert result.price_risk_quote == Decimal("1400.00")
    assert result.risk_account_currency == Decimal("9.394000")

def test_conversion_uses_adverse_ask_and_account_currency_commission():
    conversion = ConversionRate("JPY", "USD", Decimal("0.00669"),
                                Decimal("0.00671"), NOW, "fx-feed")
    result = ForexRiskCalculator().calculate(
        instrument=instrument("EURJPY", "JPY"), account=AccountSpec("USD"),
        snapshot=quote("EURJPY", "160.00", "160.02"), side=Side.BUY,
        stop_loss="159.90", lots="0.10", conversion=conversion,
        commission_per_lot_round_turn_account="7", now=NOW,
    )
    assert result.conversion_rate == Decimal("0.00671")
    assert result.price_risk_quote == Decimal("1200.00")
    assert result.commission_account_currency == Decimal("0.70")
    assert result.risk_account_currency == Decimal("8.752000")

def test_invalid_conversion_spread_rejected():
    conversion = ConversionRate("JPY", "USD", Decimal("0.00671"),
                                Decimal("0.00669"), NOW, "fx-feed")
    with pytest.raises(ValueError, match="invalid conversion bid/ask"):
        ForexRiskCalculator().calculate(
            instrument=instrument("EURJPY", "JPY"), account=AccountSpec("USD"),
            snapshot=quote("EURJPY", "160.00", "160.02"), side=Side.BUY,
            stop_loss="159.90", lots="0.10", conversion=conversion, now=NOW,
        )


def test_instrument_rejects_symbol_currency_mismatch():
    bad = InstrumentSpec(
        "EURUSD", "EUR", "EUR",
        Decimal("100000"), Decimal("0.0001"), Decimal("0.00001"),
        Decimal("0.01"), Decimal("0.01"),
    )
    with pytest.raises(ValueError, match="base and quote"):
        bad.validate()


def test_inverse_conversion_zero_bid_is_rejected_without_division_error():
    conversion = ConversionRate(
        "USD", "JPY", Decimal("0"), Decimal("0.01"), NOW, "fx-feed"
    )
    with pytest.raises(ValueError, match="conversion bid/ask"):
        ForexRiskCalculator().calculate(
            instrument=instrument("EURJPY", "JPY"),
            account=AccountSpec("USD"),
            snapshot=quote("EURJPY", "160.000", "160.010"),
            side=Side.BUY, stop_loss="159.900", lots="0.10",
            conversion=conversion, now=NOW,
        )

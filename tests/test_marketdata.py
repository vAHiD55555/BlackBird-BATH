from datetime import datetime, timezone, timedelta
from io import BytesIO
import json
from urllib.error import HTTPError

import pytest

from bath.marketdata import BiQuoteProvider, MarketDataError
from bath.models import MarketSnapshot

NOW = datetime.now(timezone.utc)


def payload(**changes):
    data = {
        "symbol": "EURUSD",
        "bid": 1.0999,
        "ask": 1.1001,
        "timestamp": NOW.isoformat(),
        "source": "ScoreCM.com",
        "marketState": "open",
        "stale": False,
        "quoteAgeSeconds": 1,
    }
    data.update(changes)
    return data


def provider_for(data):
    raw = json.dumps(data).encode()
    return BiQuoteProvider(opener=lambda request, timeout: BytesIO(raw))


def test_valid_quote_is_normalized_and_source_is_preserved():
    quote = provider_for(payload()).get_snapshot("EURUSD", now=NOW)
    assert quote.symbol == "EURUSD"
    assert quote.bid == 1.0999
    assert quote.ask == 1.1001
    assert quote.source == "biquote:ScoreCM.com"


@pytest.mark.parametrize("changes, message", [
    ({"stale": True}, "stale"),
    ({"stale": None}, "stale"),
    ({"marketState": "closed"}, "not open"),
    ({"quoteAgeSeconds": 11}, "freshness"),
    ({"quoteAgeSeconds": float("nan")}, "quote age"),
    ({"source": ""}, "source missing"),
    ({"symbol": "GBPUSD"}, "symbol mismatch"),
    ({"ask": 1.0}, "failed validation"),
])
def test_untrusted_or_stale_quote_fails_closed(changes, message):
    with pytest.raises(MarketDataError, match=message):
        provider_for(payload(**changes)).get_snapshot("EURUSD", now=NOW)


def test_future_timestamp_rejected():
    future = (NOW + timedelta(seconds=2)).isoformat()
    with pytest.raises(MarketDataError, match="future-dated"):
        provider_for(payload(timestamp=future)).get_snapshot("EURUSD", now=NOW)


def test_naive_local_clock_rejected():
    with pytest.raises(MarketDataError, match="timezone-aware"):
        provider_for(payload()).get_snapshot("EURUSD", now=datetime.now())


def test_symbol_path_is_validated_before_network_call():
    def forbidden(*args, **kwargs):
        raise AssertionError("network must not be called")
    with pytest.raises(MarketDataError, match="six letters"):
        BiQuoteProvider(opener=forbidden).get_snapshot("../../bad")


def test_inverse_conversion_fallback_only_when_direct_symbol_missing():
    def opener(request, timeout):
        if request.full_url.endswith("/JPYUSD?allowStale=false"):
            raise HTTPError(request.full_url, 404, "Not Found", None, None)
        data = payload(symbol="USDJPY", bid=149.99, ask=150.01)
        return BytesIO(json.dumps(data).encode())

    conversion = BiQuoteProvider(opener=opener).get_conversion("JPY", "USD", now=NOW)
    assert conversion.from_currency == "USD"
    assert conversion.to_currency == "JPY"
    assert str(conversion.bid) == "149.99"
    assert str(conversion.ask) == "150.01"


def test_direct_conversion_preserves_bid_ask():
    data = payload(symbol="JPYUSD", bid=0.00669, ask=0.00671)
    conversion = provider_for(data).get_conversion("JPY", "USD", now=NOW)
    assert conversion.from_currency == "JPY"
    assert conversion.to_currency == "USD"
    assert str(conversion.bid) == "0.00669"
    assert str(conversion.ask) == "0.00671"


def test_invalid_response_json_rejected():
    provider = BiQuoteProvider(opener=lambda request, timeout: BytesIO(b"not-json"))
    with pytest.raises(MarketDataError, match="invalid JSON"):
        provider.get_snapshot("EURUSD", now=NOW)

@pytest.mark.parametrize("changes", [
    {"bid": True},
    {"ask": False},
    {"quoteAgeSeconds": True},
])
def test_boolean_market_fields_rejected(changes):
    with pytest.raises(MarketDataError):
        provider_for(payload(**changes)).get_snapshot("EURUSD", now=NOW)

from decimal import Decimal
from bath.marketdata import DataQualityGate, MarketMidSnapshot, TwelveDataMidProvider


def test_twelve_data_mid_provider_parses_utc_candle_and_uses_api_key():
    request_urls = []
    data = {
        "meta": {"symbol": "EUR/USD"},
        "values": [{"datetime": NOW.strftime("%Y-%m-%d %H:%M:%S"), "close": "1.10000"}],
    }
    def opener(request, timeout):
        request_urls.append(request.full_url)
        return BytesIO(json.dumps(data).encode())
    result = TwelveDataMidProvider("test-secret", opener=opener).get_mid("EURUSD", now=NOW)
    assert result.symbol == "EURUSD"
    assert result.mid == Decimal("1.10000")
    assert "apikey=test-secret" in request_urls[0]
    assert "interval=1min" in request_urls[0]


def test_twelve_data_mid_provider_rejects_stale_candle():
    old = NOW - timedelta(seconds=181)
    data = {
        "meta": {"symbol": "EUR/USD"},
        "values": [{"datetime": old.strftime("%Y-%m-%d %H:%M:%S"), "close": "1.10000"}],
    }
    with pytest.raises(MarketDataError, match="stale"):
        TwelveDataMidProvider("key", opener=lambda request, timeout:
                              BytesIO(json.dumps(data).encode())).get_mid("EURUSD", now=NOW)


def test_twelve_data_mid_provider_requires_api_key():
    with pytest.raises(ValueError, match="API key"):
        TwelveDataMidProvider("")


def test_data_quality_gate_accepts_aligned_independent_mid():
    primary = MarketSnapshot("EURUSD", 1.0999, 1.1001, NOW, "biquote:feed")
    secondary = MarketMidSnapshot("EURUSD", Decimal("1.10000"), NOW, "twelvedata:mid_1min")
    result = DataQualityGate().compare(primary, secondary, pip_size="0.0001", now=NOW)
    assert result.accepted
    assert result.divergence_pips == Decimal("0")


def test_data_quality_gate_rejects_divergent_mid():
    primary = MarketSnapshot("EURUSD", 1.0999, 1.1001, NOW, "biquote:feed")
    secondary = MarketMidSnapshot("EURUSD", Decimal("1.1005"), NOW, "twelvedata:mid_1min")
    with pytest.raises(MarketDataError, match="divergence"):
        DataQualityGate(max_divergence_pips="3").compare(
            primary, secondary, pip_size="0.0001", now=NOW
        )


def test_data_quality_gate_rejects_stale_primary():
    old = NOW - timedelta(seconds=11)
    primary = MarketSnapshot("EURUSD", 1.0999, 1.1001, old, "biquote:feed")
    secondary = MarketMidSnapshot("EURUSD", Decimal("1.1000"), old, "twelvedata:mid_1min")
    with pytest.raises(MarketDataError, match="primary market data is stale"):
        DataQualityGate().compare(primary, secondary, pip_size="0.0001", now=NOW)

def test_twelve_data_provider_from_env_requires_key(monkeypatch):
    monkeypatch.delenv("BATH_TWELVE_DATA_API_KEY", raising=False)
    with pytest.raises(MarketDataError, match="not configured"):
        TwelveDataMidProvider.from_env()
    monkeypatch.setenv("BATH_TWELVE_DATA_API_KEY", "local-test-key")
    provider = TwelveDataMidProvider.from_env()
    assert provider._api_key == "local-test-key"

def test_data_quality_gate_rejects_same_provider_twice():
    primary = MarketSnapshot("EURUSD", 1.0999, 1.1001, NOW, "biquote:feed")
    secondary = MarketMidSnapshot("EURUSD", Decimal("1.1000"), NOW, "biquote:second-endpoint")
    with pytest.raises(MarketDataError, match="independent market data providers"):
        DataQualityGate().compare(primary, secondary, pip_size="0.0001", now=NOW)

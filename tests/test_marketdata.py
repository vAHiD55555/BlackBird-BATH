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

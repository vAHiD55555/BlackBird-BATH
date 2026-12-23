"""Strict, dependency-free market-data adapter for the BATH paper pipeline.

The BiQuote adapter is an indicative-data integration only. It never submits
orders. All remote data is treated as untrusted and must pass local validation.
"""
from datetime import datetime, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
import json
import math
import re
from typing import Callable, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .forex import ConversionRate
from .models import MarketSnapshot


class MarketDataProvider(Protocol):
    def get_snapshot(self, symbol: str, *, now: datetime | None = None) -> MarketSnapshot: ...

    def get_conversion(self, from_currency: str, to_currency: str,
                       *, now: datetime | None = None) -> ConversionRate: ...


class MarketDataError(RuntimeError):
    """The provider did not return a usable, fresh quote."""


class MarketDataNotFound(MarketDataError):
    """The requested provider symbol is unavailable."""


class BiQuoteProvider:
    BASE_URL = "https://biquote.io/api"

    def __init__(self, *, timeout_seconds: float = 5.0,
                 max_quote_age_seconds: int = 10,
                 opener: Callable = urlopen):
        if timeout_seconds <= 0 or max_quote_age_seconds <= 0:
            raise ValueError("timeout and quote-age limits must be positive")
        self.timeout_seconds = timeout_seconds
        self.max_quote_age_seconds = max_quote_age_seconds
        self._opener = opener

    @staticmethod
    def _parse_timestamp(value: str) -> datetime:
        if not isinstance(value, str) or not value.strip():
            raise MarketDataError("provider timestamp missing")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise MarketDataError("provider timestamp invalid") from exc
        if parsed.tzinfo is None:
            raise MarketDataError("provider timestamp must be timezone-aware")
        return parsed.astimezone(timezone.utc)

    def _get_payload(self, symbol: str) -> dict:
        if not isinstance(symbol, str):\n            raise MarketDataError("Forex symbol must be text")\n        normalized = symbol.upper()
        if not re.fullmatch(r"[A-Z]{6}", normalized):
            raise MarketDataError("Forex symbol must contain exactly six letters")
        request = Request(
            f"{self.BASE_URL}/{normalized}?allowStale=false",
            headers={"Accept": "application/json", "User-Agent": "BlackBird-BATH/0.1"},
        )
        try:
            with self._opener(request, timeout=self.timeout_seconds) as response:
                raw = response.read(65537)
        except HTTPError as exc:
            if exc.code == 404:
                raise MarketDataNotFound(f"provider has no fresh quote for {normalized}") from exc
            raise MarketDataError(f"provider HTTP error: {exc.code}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise MarketDataError(f"provider transport failure: {exc}") from exc
        if len(raw) > 65536:
            raise MarketDataError("provider response exceeds size limit")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MarketDataError("provider returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise MarketDataError("provider response must be a JSON object")
        return payload

    def get_snapshot(self, symbol: str, *, now: datetime | None = None) -> MarketSnapshot:
        payload = self._get_payload(symbol)
        expected = symbol.upper()
        if str(payload.get("symbol", "")).upper() != expected:
            raise MarketDataError("provider symbol mismatch")
        if payload.get("marketState") != "open":
            raise MarketDataError("market is not open")
        if payload.get("stale") is not False:
            raise MarketDataError("provider marks quote stale or freshness unknown")
        raw_age = payload.get("quoteAgeSeconds")
        if isinstance(raw_age, bool) or not isinstance(raw_age, (int, float)):
            raise MarketDataError("provider quote age missing or invalid")
        provider_age = float(raw_age)
        if not math.isfinite(provider_age) or provider_age < 0:
            raise MarketDataError("provider quote age is invalid")
        if provider_age > self.max_quote_age_seconds:
            raise MarketDataError("provider quote exceeds local freshness limit")
        timestamp = self._parse_timestamp(payload.get("timestamp"))
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise MarketDataError("local validation time must be timezone-aware")
        age = (current.astimezone(timezone.utc) - timestamp).total_seconds()
        if age < 0:
            raise MarketDataError("future-dated provider quote rejected")
        if age > self.max_quote_age_seconds:
            raise MarketDataError("provider timestamp exceeds local freshness limit")
        source = payload.get("source")
        if not isinstance(source, str) or not source.strip():
            raise MarketDataError("provider source missing")
        raw_bid, raw_ask = payload.get("bid"), payload.get("ask")
        if (isinstance(raw_bid, bool) or isinstance(raw_ask, bool)
                or not isinstance(raw_bid, (int, float))
                or not isinstance(raw_ask, (int, float))):
            raise MarketDataError("provider bid/ask missing or invalid")
        bid, ask = float(raw_bid), float(raw_ask)
        snapshot = MarketSnapshot(
            symbol=expected, bid=bid, ask=ask, timestamp=timestamp,
            source=f"biquote:{source.strip()}", is_final=True,
        )
        try:
            snapshot.validate()
        except (ValueError, TypeError) as exc:
            raise MarketDataError(f"provider quote failed validation: {exc}") from exc
        return snapshot

    def get_conversion(self, from_currency: str, to_currency: str,
                       *, now: datetime | None = None) -> ConversionRate:
        source = from_currency.upper()
        target = to_currency.upper()
        if (len(source) != 3 or len(target) != 3 or source == target
                or not source.isascii() or not target.isascii()
                or not source.isalpha() or not target.isalpha()):
            raise MarketDataError("conversion requires two distinct ISO currency codes")
        try:
            snapshot = self.get_snapshot(source + target, now=now)
            return ConversionRate(
                source, target, Decimal(str(snapshot.bid)), Decimal(str(snapshot.ask)),
                snapshot.timestamp, snapshot.source,
            )
        except MarketDataNotFound:
            snapshot = self.get_snapshot(target + source, now=now)
            return ConversionRate(
                target, source, Decimal(str(snapshot.bid)), Decimal(str(snapshot.ask)),
                snapshot.timestamp, snapshot.source,
            )

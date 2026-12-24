"""Strict, dependency-free market-data adapter for the BATH paper pipeline.

The BiQuote adapter is an indicative-data integration only. It never submits
orders. All remote data is treated as untrusted and must pass local validation.
"""
from datetime import datetime, timezone
from dataclasses import dataclass
from decimal import Decimal
import json
import math
import os
import re
from typing import Callable, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .forex import ConversionRate, Number, dec
from .models import MarketSnapshot


class MarketDataProvider(Protocol):
    def get_snapshot(self, symbol: str, *, now: datetime | None = None) -> MarketSnapshot: ...

    def get_conversion(self, from_currency: str, to_currency: str,
                       *, now: datetime | None = None) -> ConversionRate: ...


class MarketMidProvider(Protocol):
    def get_mid(self, symbol: str, *, now: datetime | None = None) -> "MarketMidSnapshot": ...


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
        if not isinstance(symbol, str):
            raise MarketDataError("Forex symbol must be text")
        normalized = symbol.upper()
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


@dataclass(frozen=True)
class MarketMidSnapshot:
    symbol: str
    mid: Decimal
    timestamp: datetime
    source: str


class TwelveDataMidProvider:
    """Optional independent mid-price cross-check; never an executable quote."""

    BASE_URL = "https://api.twelvedata.com/time_series"

    def __init__(self, api_key: str, *, timeout_seconds: float = 5.0,
                 max_age_seconds: int = 180, opener: Callable = urlopen):
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("Twelve Data API key is required")
        if timeout_seconds <= 0 or max_age_seconds <= 0:
            raise ValueError("timeout and age limits must be positive")
        self._api_key = api_key.strip()
        self.timeout_seconds = timeout_seconds
        self.max_age_seconds = max_age_seconds
        self._opener = opener

    @classmethod
    def from_env(cls, **kwargs):
        api_key = os.getenv("BATH_TWELVE_DATA_API_KEY", "")
        if not api_key.strip():
            raise MarketDataError("BATH_TWELVE_DATA_API_KEY is not configured")
        return cls(api_key, **kwargs)

    def get_mid(self, symbol: str, *, now: datetime | None = None) -> MarketMidSnapshot:
        if not isinstance(symbol, str) or not re.fullmatch(r"[A-Z]{6}", symbol.upper()):
            raise MarketDataError("Forex symbol must contain exactly six letters")
        normalized = symbol.upper()
        params = {
            "symbol": f"{normalized[:3]}/{normalized[3:]}",
            "interval": "1min",
            "outputsize": "1",
            "timezone": "UTC",
            "apikey": self._api_key,
        }
        from urllib.parse import urlencode
        request = Request(
            f"{self.BASE_URL}?{urlencode(params)}",
            headers={"Accept": "application/json", "User-Agent": "BlackBird-BATH/0.1"},
        )
        try:
            with self._opener(request, timeout=self.timeout_seconds) as response:
                raw = response.read(65537)
        except HTTPError as exc:
            raise MarketDataError(f"Twelve Data HTTP error: {exc.code}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise MarketDataError(f"Twelve Data transport failure: {exc}") from exc
        if len(raw) > 65536:
            raise MarketDataError("Twelve Data response exceeds size limit")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MarketDataError("Twelve Data returned invalid JSON") from exc
        if not isinstance(payload, dict) or payload.get("status") == "error":
            raise MarketDataError("Twelve Data returned an API error")
        meta = payload.get("meta")
        values = payload.get("values")
        if not isinstance(meta, dict) or not isinstance(values, list) or not values:
            raise MarketDataError("Twelve Data response missing meta or values")
        meta_symbol = str(meta.get("symbol", "")).replace("/", "").upper()
        if meta_symbol != normalized:
            raise MarketDataError("Twelve Data symbol mismatch")
        item = values[0]
        if not isinstance(item, dict):
            raise MarketDataError("Twelve Data candle is malformed")
        try:
            mid = dec(item["close"], "Twelve Data mid price")
        except (KeyError, ValueError, TypeError) as exc:
            raise MarketDataError("Twelve Data mid price missing or invalid") from exc
        if not mid.is_finite() or mid <= 0:
            raise MarketDataError("Twelve Data mid price must be finite and positive")
        timestamp_text = item.get("datetime")
        try:
            timestamp = datetime.strptime(timestamp_text, "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=timezone.utc
            )
        except (TypeError, ValueError) as exc:
            raise MarketDataError("Twelve Data timestamp invalid") from exc
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise MarketDataError("local validation time must be timezone-aware")
        age = (current.astimezone(timezone.utc) - timestamp).total_seconds()
        if age < 0:
            raise MarketDataError("future-dated Twelve Data point rejected")
        if age > self.max_age_seconds:
            raise MarketDataError("Twelve Data point is stale")
        return MarketMidSnapshot(normalized, mid, timestamp, "twelvedata:mid_1min")


@dataclass(frozen=True)
class DataQualityReport:
    accepted: bool
    symbol: str
    primary_mid: Decimal
    secondary_mid: Decimal
    divergence_pips: Decimal
    timestamp_skew_seconds: float


class DataQualityGate:
    """Requires an independent mid-price cross-check before paper approval."""

    def __init__(self, *, max_timestamp_skew_seconds: int = 180,
                 max_primary_age_seconds: int = 10,
                 max_divergence_pips: Number = "3"):
        if (max_timestamp_skew_seconds <= 0 or max_primary_age_seconds <= 0
                or dec(max_divergence_pips, "max_divergence_pips") <= 0):
            raise ValueError("data quality thresholds must be positive")
        self.max_timestamp_skew_seconds = max_timestamp_skew_seconds
        self.max_primary_age_seconds = max_primary_age_seconds
        self.max_divergence_pips = dec(max_divergence_pips, "max_divergence_pips")

    def compare(self, primary: MarketSnapshot, secondary: MarketMidSnapshot,
                *, pip_size: Number, now: datetime | None = None) -> DataQualityReport:
        primary.validate()
        pip = dec(pip_size, "pip_size")
        if pip <= 0:
            raise MarketDataError("pip_size must be positive")
        if primary.symbol.replace("/", "").upper() != secondary.symbol.replace("/", "").upper():
            raise MarketDataError("market data providers disagree on symbol")
        if not isinstance(primary.source, str) or not primary.source.strip():
            raise MarketDataError("primary market data source is missing")
        if not isinstance(secondary.source, str) or not secondary.source.strip():
            raise MarketDataError("secondary market data source is missing")
        primary_provider = primary.source.split(":", 1)[0].lower()
        secondary_provider = secondary.source.split(":", 1)[0].lower()
        if not primary_provider or primary_provider == secondary_provider:
            raise MarketDataError("independent market data providers are required")
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None or secondary.timestamp.tzinfo is None:
            raise MarketDataError("data quality timestamps must be timezone-aware")
        p_age = (current.astimezone(timezone.utc) - primary.timestamp.astimezone(timezone.utc)).total_seconds()
        s_age = (current.astimezone(timezone.utc) - secondary.timestamp.astimezone(timezone.utc)).total_seconds()
        if p_age < 0 or s_age < 0:
            raise MarketDataError("future data rejected by quality gate")
        if p_age > self.max_primary_age_seconds:
            raise MarketDataError("primary market data is stale")
        if s_age > self.max_timestamp_skew_seconds:
            raise MarketDataError("secondary market data is stale")
        skew = abs((primary.timestamp - secondary.timestamp).total_seconds())
        if skew > self.max_timestamp_skew_seconds:
            raise MarketDataError("market data timestamps are not aligned")
        secondary_mid = dec(secondary.mid, "secondary_mid")
        if (secondary_mid <= 0 or not isinstance(secondary.source, str)
                or not secondary.source.strip()):
            raise MarketDataError("secondary market data is invalid")
        primary_mid = (Decimal(str(primary.bid)) + Decimal(str(primary.ask))) / Decimal("2")
        divergence = abs(primary_mid - secondary_mid) / pip
        if divergence > self.max_divergence_pips:
            raise MarketDataError("independent market data divergence exceeds threshold")
        return DataQualityReport(
            True, primary.symbol, primary_mid, secondary_mid, divergence, skew
        )

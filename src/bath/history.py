"""Offline Forex candle ingestion with strict UTC and no-lookahead boundaries."""
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path


TIMEFRAME_SECONDS = {
    "M1": 60,
    "M5": 300,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
    "D1": 86400,
}


@dataclass(frozen=True)
class Candle:
    symbol: str
    timeframe: str
    open_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None = None
    source: str = "csv"
    spread_pips: Decimal | None = None

    @property
    def close_time(self) -> datetime:
        return self.open_time + timedelta(seconds=TIMEFRAME_SECONDS[self.timeframe])

    def validate(self) -> None:
        if not self.symbol or not self.source:
            raise ValueError("candle symbol and source are required")
        if self.timeframe not in TIMEFRAME_SECONDS:
            raise ValueError("unsupported candle timeframe")
        if self.open_time.tzinfo is None:
            raise ValueError("candle timestamp must be timezone-aware")
        prices = (self.open, self.high, self.low, self.close)
        if any(not value.is_finite() or value <= 0 for value in prices):
            raise ValueError("OHLC prices must be finite and positive")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("candle high is inconsistent with OHLC")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("candle low is inconsistent with OHLC")
        if self.volume is not None and (
            not self.volume.is_finite() or self.volume < 0
        ):
            raise ValueError("candle volume must be finite and non-negative")
        if self.spread_pips is not None and (
            not self.spread_pips.is_finite() or self.spread_pips < 0
        ):
            raise ValueError("candle spread must be finite and non-negative")


@dataclass(frozen=True)
class CandleSeries:
    symbol: str
    timeframe: str
    candles: tuple[Candle, ...]
    source: str
    price_type: str = "unknown"

    def __post_init__(self):
        if self.price_type not in {"unknown", "mid", "bid", "ask"}:
            raise ValueError("price_type must be unknown, mid, bid or ask")
        if self.timeframe not in TIMEFRAME_SECONDS:
            raise ValueError("unsupported candle timeframe")
        if not self.symbol or not self.source or not self.candles:
            raise ValueError("candle series requires symbol, source and candles")
        previous = None
        for candle in self.candles:
            candle.validate()
            if candle.symbol != self.symbol or candle.timeframe != self.timeframe:
                raise ValueError("candle series contains mixed instruments or timeframes")
            if previous is not None and candle.open_time <= previous:
                raise ValueError("candles must be strictly ordered with no duplicates")
            previous = candle.open_time

    @property
    def gap_count(self) -> int:
        interval = TIMEFRAME_SECONDS[self.timeframe]
        gaps = 0
        for left, right in zip(self.candles, self.candles[1:]):
            delta = int((right.open_time - left.open_time).total_seconds())
            if delta > interval:
                gaps += max(0, (delta + interval - 1) // interval - 1)
        return gaps

    def visible_at(self, decision_time: datetime) -> tuple[Candle, ...]:
        """Only bars fully closed by decision_time are visible to a strategy."""
        if decision_time.tzinfo is None:
            raise ValueError("decision_time must be timezone-aware")
        return tuple(
            candle for candle in self.candles
            if candle.close_time <= decision_time
        )


class CsvCandleProvider:
    """Load a user-supplied CSV; no network or third-party dependency."""

    REQUIRED_COLUMNS = {"timestamp", "open", "high", "low", "close"}

    def load(self, path: str | Path, *, symbol: str, timeframe: str,
             now: datetime | None = None, source: str = "csv",
             price_type: str = "unknown") -> CandleSeries:
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise ValueError("current time must be timezone-aware")
        normalized_symbol = symbol.strip().upper()
        normalized_timeframe = timeframe.strip().upper()
        normalized_price_type = price_type.strip().lower()
        if normalized_price_type not in {"unknown", "mid", "bid", "ask"}:
            raise ValueError("price_type must be unknown, mid, bid or ask")
        if not normalized_symbol:
            raise ValueError("symbol is required")
        if normalized_timeframe not in TIMEFRAME_SECONDS:
            raise ValueError("unsupported candle timeframe")
        file_path = Path(path)
        if not file_path.is_file():
            raise FileNotFoundError(str(file_path))

        candles: list[Candle] = []
        seen: set[datetime] = set()
        with file_path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            columns = {name.strip().lower() for name in (reader.fieldnames or [])}
            missing = self.REQUIRED_COLUMNS - columns
            if missing:
                raise ValueError(f"CSV missing required columns: {', '.join(sorted(missing))}")
            for row_number, raw in enumerate(reader, start=2):
                row = {str(key).strip().lower(): value for key, value in raw.items() if key}
                try:
                    timestamp_text = str(row["timestamp"]).strip()
                    if timestamp_text.endswith("Z"):
                        timestamp_text = timestamp_text[:-1] + "+00:00"
                    if timestamp_text.isdigit() and len(timestamp_text) >= 10:
                        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
                        if len(timestamp_text) >= 13:
                            opened_at = epoch + timedelta(milliseconds=int(timestamp_text))
                        else:
                            opened_at = epoch + timedelta(seconds=int(timestamp_text))
                    else:
                        opened_at = datetime.fromisoformat(timestamp_text)
                    if opened_at.tzinfo is None:
                        raise ValueError("naive timestamp")
                    opened_at = opened_at.astimezone(timezone.utc)
                    if opened_at > current:
                        raise ValueError("future-dated candle")
                    if opened_at in seen:
                        raise ValueError("duplicate candle timestamp")
                    values = {
                        name: Decimal(str(row[name]).strip())
                        for name in ("open", "high", "low", "close")
                    }
                    volume_text = str(row.get("volume", "") or "").strip()
                    volume = Decimal(volume_text) if volume_text else None
                    candle = Candle(
                        normalized_symbol, normalized_timeframe, opened_at,
                        values["open"], values["high"], values["low"],
                        values["close"], volume, source,
                    )
                    candle.validate()
                except (KeyError, ValueError, InvalidOperation, TypeError) as exc:
                    raise ValueError(f"invalid candle at CSV row {row_number}: {exc}") from exc
                seen.add(opened_at)
                if candle.close_time <= current:
                    candles.append(candle)

        candles.sort(key=lambda item: item.open_time)
        if not candles:
            raise ValueError("CSV contains no fully closed candles")
        return CandleSeries(
            normalized_symbol, normalized_timeframe, tuple(candles), source,
            normalized_price_type,
        )


def merge_bid_ask_series(bid: CandleSeries, ask: CandleSeries, *,
                         pip_size: str = "0.0001") -> CandleSeries:
    """Create mid OHLC candles and per-bar spread from matched bid/ask series."""
    try:
        pip = Decimal(str(pip_size))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("pip_size must be a decimal") from exc
    if not pip.is_finite() or pip <= 0:
        raise ValueError("pip_size must be finite and positive")
    if bid.price_type != "bid" or ask.price_type != "ask":
        raise ValueError("merge requires one bid series and one ask series")
    if bid.symbol != ask.symbol or bid.timeframe != ask.timeframe:
        raise ValueError("bid/ask instrument or timeframe mismatch")
    if len(bid.candles) != len(ask.candles):
        raise ValueError("bid/ask candle counts do not match")

    merged = []
    for bid_bar, ask_bar in zip(bid.candles, ask.candles):
        if bid_bar.open_time != ask_bar.open_time:
            raise ValueError("bid/ask timestamps do not match")
        differences = (
            ask_bar.open - bid_bar.open,
            ask_bar.high - bid_bar.high,
            ask_bar.low - bid_bar.low,
            ask_bar.close - bid_bar.close,
        )
        if any(value < 0 for value in differences):
            raise ValueError("ask OHLC cannot be below bid OHLC")
        spread_pips = sum(differences, Decimal("0")) / Decimal("4") / pip
        merged.append(Candle(
            symbol=bid.symbol,
            timeframe=bid.timeframe,
            open_time=bid_bar.open_time,
            open=(bid_bar.open + ask_bar.open) / Decimal("2"),
            high=(bid_bar.high + ask_bar.high) / Decimal("2"),
            low=(bid_bar.low + ask_bar.low) / Decimal("2"),
            close=(bid_bar.close + ask_bar.close) / Decimal("2"),
            volume=None,
            source=f"merged:{bid.source}+{ask.source}",
            spread_pips=spread_pips,
        ))
    return CandleSeries(
        bid.symbol, bid.timeframe, tuple(merged),
        f"merged:{bid.source}+{ask.source}", price_type="mid",
    )

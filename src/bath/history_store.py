"""Immutable, content-addressed SQLite storage for normalized research candles."""
from dataclasses import dataclass
from datetime import datetime, timezone
from contextlib import contextmanager
from decimal import InvalidOperation
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3

from .history import Candle, CandleSeries


@dataclass(frozen=True)
class DatasetInfo:
    dataset_id: str
    symbol: str
    timeframe: str
    source: str
    price_type: str
    bar_count: int
    gap_count: int
    first_open_time: str
    last_close_time: str
    imported_at: str


class CandleStore:
    """Versioned append-only candle store; identical content imports are idempotent."""

    def __init__(self, path: str | Path = "data/history.sqlite3"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(str(self.path), timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self):
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS datasets (
                    dataset_id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    source TEXT NOT NULL,
                    price_type TEXT NOT NULL,
                    bar_count INTEGER NOT NULL CHECK(bar_count > 0),
                    gap_count INTEGER NOT NULL CHECK(gap_count >= 0),
                    first_open_time TEXT NOT NULL,
                    last_close_time TEXT NOT NULL,
                    imported_at TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS candles (
                    dataset_id TEXT NOT NULL,
                    ordinal INTEGER NOT NULL CHECK(ordinal >= 0),
                    open_time TEXT NOT NULL,
                    open TEXT NOT NULL,
                    high TEXT NOT NULL,
                    low TEXT NOT NULL,
                    close TEXT NOT NULL,
                    volume TEXT,
                    spread_pips TEXT,
                    candle_source TEXT,
                    spread_pip_size TEXT,
                    PRIMARY KEY(dataset_id, ordinal),
                    UNIQUE(dataset_id, open_time),
                    FOREIGN KEY(dataset_id) REFERENCES datasets(dataset_id)
                );
                CREATE INDEX IF NOT EXISTS idx_candles_time
                    ON candles(dataset_id, open_time);
                CREATE TRIGGER IF NOT EXISTS datasets_immutable_update
                BEFORE UPDATE ON datasets BEGIN
                    SELECT RAISE(ABORT, 'dataset records are immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS datasets_immutable_delete
                BEFORE DELETE ON datasets BEGIN
                    SELECT RAISE(ABORT, 'dataset records are immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS candles_immutable_update
                BEFORE UPDATE ON candles BEGIN
                    SELECT RAISE(ABORT, 'candle records are immutable');
                END;
                CREATE TRIGGER IF NOT EXISTS candles_immutable_delete
                BEFORE DELETE ON candles BEGIN
                    SELECT RAISE(ABORT, 'candle records are immutable');
                END;
            """)
            columns = {
                row["name"] for row in connection.execute(
                    "PRAGMA table_info(candles)"
                ).fetchall()
            }
            if "candle_source" not in columns:
                connection.execute(
                    "ALTER TABLE candles ADD COLUMN candle_source TEXT"
                )
            if "spread_pip_size" not in columns:
                connection.execute(
                    "ALTER TABLE candles ADD COLUMN spread_pip_size TEXT"
                )

    @staticmethod
    def _canonical(series: CandleSeries) -> bytes:
        payload = {
            "symbol": series.symbol,
            "timeframe": series.timeframe,
            "source": series.source,
            "price_type": series.price_type,
            "candles": [
                {
                    "open_time": candle.open_time.astimezone(timezone.utc).isoformat(),
                    "open": str(candle.open),
                    "high": str(candle.high),
                    "low": str(candle.low),
                    "close": str(candle.close),
                    "volume": str(candle.volume) if candle.volume is not None else None,
                    "spread_pips": (
                        str(candle.spread_pips)
                        if candle.spread_pips is not None else None
                    ),
                    "candle_source": candle.source,
                    "spread_pip_size": (
                        str(candle.spread_pip_size)
                        if candle.spread_pip_size is not None else None
                    ),
                }
                for candle in series.candles
            ],
        }
        return json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("utf-8")

    @classmethod
    def legacy_content_hash(cls, series: CandleSeries) -> str:
        """Hash format used before per-candle source/spread-unit provenance."""
        payload = {
            "symbol": series.symbol,
            "timeframe": series.timeframe,
            "source": series.source,
            "price_type": series.price_type,
            "candles": [
                {
                    "open_time": candle.open_time.astimezone(timezone.utc).isoformat(),
                    "open": str(candle.open),
                    "high": str(candle.high),
                    "low": str(candle.low),
                    "close": str(candle.close),
                    "volume": str(candle.volume) if candle.volume is not None else None,
                    "spread_pips": (
                        str(candle.spread_pips)
                        if candle.spread_pips is not None else None
                    ),
                }
                for candle in series.candles
            ],
        }
        raw = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    @classmethod
    def content_hash(cls, series: CandleSeries) -> str:
        return hashlib.sha256(cls._canonical(series)).hexdigest()

    def import_series(self, series: CandleSeries, *,
                      imported_at: datetime | None = None) -> DatasetInfo:
        if not isinstance(series, CandleSeries):
            raise TypeError("series must be a validated CandleSeries")
        digest = self.content_hash(series)
        imported = imported_at or datetime.now(timezone.utc)
        if imported.tzinfo is None:
            raise ValueError("imported_at must be timezone-aware")
        imported_text = imported.astimezone(timezone.utc).isoformat()
        info = DatasetInfo(
            dataset_id=digest,
            symbol=series.symbol,
            timeframe=series.timeframe,
            source=series.source,
            price_type=series.price_type,
            bar_count=len(series.candles),
            gap_count=series.gap_count,
            first_open_time=series.candles[0].open_time.astimezone(timezone.utc).isoformat(),
            last_close_time=series.candles[-1].close_time.astimezone(timezone.utc).isoformat(),
            imported_at=imported_text,
        )
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT * FROM datasets WHERE dataset_id=?", (digest,)
            ).fetchone()
            if existing is not None:
                return self._info(existing)
            connection.execute(
                """INSERT INTO datasets
                (dataset_id,symbol,timeframe,source,price_type,bar_count,gap_count,
                 first_open_time,last_close_time,imported_at,content_sha256)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    info.dataset_id, info.symbol, info.timeframe, info.source,
                    info.price_type, info.bar_count, info.gap_count,
                    info.first_open_time, info.last_close_time, info.imported_at,
                    digest,
                ),
            )
            connection.executemany(
                """INSERT INTO candles
                (dataset_id,ordinal,open_time,open,high,low,close,volume,spread_pips,
                 candle_source,spread_pip_size)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                [
                    (
                        digest, index,
                        candle.open_time.astimezone(timezone.utc).isoformat(),
                        str(candle.open), str(candle.high), str(candle.low),
                        str(candle.close),
                        str(candle.volume) if candle.volume is not None else None,
                        str(candle.spread_pips) if candle.spread_pips is not None else None,
                        candle.source,
                        str(candle.spread_pip_size) if candle.spread_pip_size is not None else None,
                    )
                    for index, candle in enumerate(series.candles)
                ],
            )
        return info

    @staticmethod
    def _info(row: sqlite3.Row) -> DatasetInfo:
        return DatasetInfo(**{field: row[field] for field in DatasetInfo.__dataclass_fields__})

    def metadata(self, dataset_id: str) -> DatasetInfo:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM datasets WHERE dataset_id=?", (dataset_id,)
            ).fetchone()
        if row is None:
            raise KeyError("unknown dataset_id")
        return self._info(row)

    def list_datasets(self, *, symbol: str | None = None) -> tuple[DatasetInfo, ...]:
        query = "SELECT * FROM datasets"
        parameters = ()
        if symbol:
            query += " WHERE symbol=?"
            parameters = (symbol.strip().upper(),)
        query += " ORDER BY imported_at, dataset_id"
        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return tuple(self._info(row) for row in rows)

    def load_series(self, dataset_id: str) -> CandleSeries:
        with self._connect() as connection:
            dataset = connection.execute(
                "SELECT * FROM datasets WHERE dataset_id=?", (dataset_id,)
            ).fetchone()
            if dataset is None:
                raise KeyError("unknown dataset_id")
            rows = connection.execute(
                "SELECT * FROM candles WHERE dataset_id=? ORDER BY ordinal",
                (dataset_id,),
            ).fetchall()
        try:
            candles = tuple(
                Candle(
                    symbol=dataset["symbol"],
                    timeframe=dataset["timeframe"],
                    open_time=datetime.fromisoformat(row["open_time"]),
                    open=Decimal(row["open"]),
                    high=Decimal(row["high"]),
                    low=Decimal(row["low"]),
                    close=Decimal(row["close"]),
                    volume=Decimal(row["volume"]) if row["volume"] is not None else None,
                    source=row["candle_source"] or dataset["source"],
                    spread_pips=(
                        Decimal(row["spread_pips"])
                        if row["spread_pips"] is not None else None
                    ),
                    spread_pip_size=(
                        Decimal(row["spread_pip_size"])
                        if row["spread_pip_size"] is not None else None
                    ),
                )
                for row in rows
            )
            series = CandleSeries(
                dataset["symbol"], dataset["timeframe"], candles,
                dataset["source"], price_type=dataset["price_type"],
            )
        except (InvalidOperation, ValueError, TypeError, KeyError) as exc:
            raise RuntimeError("stored research dataset contains invalid candle data") from exc
        if (self.content_hash(series) != dataset["content_sha256"]
                and self.legacy_content_hash(series) != dataset["content_sha256"]):
            raise RuntimeError("stored research dataset hash mismatch")
        if len(candles) != dataset["bar_count"]:
            raise RuntimeError("stored research dataset bar count mismatch")
        if (series.gap_count != dataset["gap_count"]
                or candles[0].open_time.isoformat() != dataset["first_open_time"]
                or candles[-1].close_time.isoformat() != dataset["last_close_time"]):
            raise RuntimeError("stored research dataset metadata mismatch")
        return series

    def verify_integrity(self) -> bool:
        try:
            with self._connect() as connection:
                check = connection.execute("PRAGMA integrity_check").fetchone()[0]
                foreign_key_error = connection.execute("PRAGMA foreign_key_check").fetchone()
                if foreign_key_error is not None:
                    return False
                ids = [
                    row["dataset_id"]
                    for row in connection.execute(
                        "SELECT dataset_id FROM datasets"
                    ).fetchall()
                ]
            if check != "ok":
                return False
            for dataset_id in ids:
                self.load_series(dataset_id)
            return True
        except (sqlite3.DatabaseError, KeyError, ValueError, RuntimeError, InvalidOperation):
            return False

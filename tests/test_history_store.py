from datetime import datetime, timedelta, timezone
from decimal import Decimal
import sqlite3

import pytest

from bath.history import Candle, CandleSeries
from bath.history_store import CandleStore


START = datetime(2026, 12, 1, tzinfo=timezone.utc)


def series(close="1.1005"):
    bars = (
        Candle(
            "EURUSD", "H1", START,
            Decimal("1.1000"), Decimal("1.1010"), Decimal("1.0990"),
            Decimal(close), Decimal("100"), "feed-a",
            spread_pips=Decimal("1.4"), spread_pip_size=Decimal("0.0001"),
        ),
        Candle(
            "EURUSD", "H1", START + timedelta(hours=1),
            Decimal("1.1005"), Decimal("1.1020"), Decimal("1.1000"),
            Decimal("1.1015"), Decimal("120"), "feed-b",
            spread_pips=Decimal("1.2"), spread_pip_size=Decimal("0.0001"),
        ),
    )
    return CandleSeries(
        "EURUSD", "H1", bars, "combined", price_type="mid"
    )


def test_candle_store_round_trips_normalized_series_and_spread(tmp_path):
    store = CandleStore(tmp_path / "history.sqlite3")
    original = series()
    info = store.import_series(original)
    restored = store.load_series(info.dataset_id)
    assert restored == original
    assert info.bar_count == 2
    assert info.price_type == "mid"
    assert info.gap_count == 0
    assert store.verify_integrity()


def test_candle_store_import_is_idempotent_for_identical_content(tmp_path):
    store = CandleStore(tmp_path / "history.sqlite3")
    first = store.import_series(
        series(), imported_at=datetime(2026, 12, 23, tzinfo=timezone.utc)
    )
    second = store.import_series(
        series(), imported_at=datetime(2026, 12, 24, tzinfo=timezone.utc)
    )
    assert first.dataset_id == second.dataset_id
    assert first.imported_at == second.imported_at
    assert len(store.list_datasets()) == 1


def test_candle_store_keeps_new_content_as_a_separate_version(tmp_path):
    store = CandleStore(tmp_path / "history.sqlite3")
    first = store.import_series(series("1.1005"))
    second = store.import_series(series("1.1006"))
    assert first.dataset_id != second.dataset_id
    assert len(store.list_datasets(symbol="EURUSD")) == 2
    assert store.load_series(first.dataset_id).candles[0].close == Decimal("1.1005")
    assert store.load_series(second.dataset_id).candles[0].close == Decimal("1.1006")


def test_candle_store_prevents_dataset_and_candle_mutation(tmp_path):
    store = CandleStore(tmp_path / "history.sqlite3")
    info = store.import_series(series())
    with sqlite3.connect(store.path) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            connection.execute(
                "UPDATE datasets SET source='changed' WHERE dataset_id=?",
                (info.dataset_id,),
            )
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            connection.execute(
                "DELETE FROM candles WHERE dataset_id=?",
                (info.dataset_id,),
            )


def test_candle_store_detects_out_of_band_content_tampering(tmp_path):
    store = CandleStore(tmp_path / "history.sqlite3")
    info = store.import_series(series())
    with sqlite3.connect(store.path) as connection:
        connection.execute("DROP TRIGGER candles_immutable_update")
        connection.execute(
            "UPDATE candles SET close='1.1006' WHERE dataset_id=? AND ordinal=0",
            (info.dataset_id,),
        )
    assert not store.verify_integrity()
    with pytest.raises(RuntimeError, match="hash mismatch"):
        store.load_series(info.dataset_id)


def test_candle_store_rejects_unknown_dataset(tmp_path):
    store = CandleStore(tmp_path / "history.sqlite3")
    with pytest.raises(KeyError, match="unknown"):
        store.load_series("not-a-real-dataset")


def test_candle_store_requires_timezone_aware_import_time(tmp_path):
    store = CandleStore(tmp_path / "history.sqlite3")
    with pytest.raises(ValueError, match="timezone-aware"):
        store.import_series(series(), imported_at=datetime(2026, 12, 23))


def test_candle_store_detects_metadata_tampering(tmp_path):
    store = CandleStore(tmp_path / "history.sqlite3")
    info = store.import_series(series())
    with sqlite3.connect(store.path) as connection:
        connection.execute("DROP TRIGGER datasets_immutable_update")
        connection.execute(
            "UPDATE datasets SET gap_count=99 WHERE dataset_id=?",
            (info.dataset_id,),
        )
    with pytest.raises(RuntimeError, match="metadata mismatch"):
        store.load_series(info.dataset_id)
    assert not store.verify_integrity()


def test_candle_store_reads_legacy_dataset_schema_after_provenance_migration(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    original = series()
    digest = CandleStore.legacy_content_hash(original)
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            CREATE TABLE datasets (
                dataset_id TEXT PRIMARY KEY, symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL, source TEXT NOT NULL,
                price_type TEXT NOT NULL, bar_count INTEGER NOT NULL,
                gap_count INTEGER NOT NULL, first_open_time TEXT NOT NULL,
                last_close_time TEXT NOT NULL, imported_at TEXT NOT NULL,
                content_sha256 TEXT NOT NULL UNIQUE
            );
            CREATE TABLE candles (
                dataset_id TEXT NOT NULL, ordinal INTEGER NOT NULL,
                open_time TEXT NOT NULL, open TEXT NOT NULL, high TEXT NOT NULL,
                low TEXT NOT NULL, close TEXT NOT NULL, volume TEXT,
                spread_pips TEXT, PRIMARY KEY(dataset_id, ordinal)
            );
        """)
        connection.execute(
            "INSERT INTO datasets VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                digest, original.symbol, original.timeframe, original.source,
                original.price_type, len(original.candles), original.gap_count,
                original.candles[0].open_time.isoformat(),
                original.candles[-1].close_time.isoformat(),
                START.isoformat(), digest,
            ),
        )
        for index, candle in enumerate(original.candles):
            connection.execute(
                "INSERT INTO candles VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    digest, index, candle.open_time.isoformat(),
                    str(candle.open), str(candle.high), str(candle.low),
                    str(candle.close),
                    str(candle.volume) if candle.volume is not None else None,
                    str(candle.spread_pips) if candle.spread_pips is not None else None,
                ),
            )
    store = CandleStore(path)
    restored = store.load_series(digest)
    assert restored.symbol == original.symbol
    assert restored.candles[0].source == original.source
    assert restored.candles[0].spread_pip_size is None
    assert store.verify_integrity()

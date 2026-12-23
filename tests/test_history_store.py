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

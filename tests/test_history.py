from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from bath.history import Candle, CandleSeries, CsvCandleProvider


NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)


def write_csv(tmp_path, rows, header="timestamp,open,high,low,close,volume"):
    path = tmp_path / "candles.csv"
    path.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_csv_provider_loads_closed_candles_and_excludes_incomplete_bar(tmp_path):
    path = write_csv(tmp_path, [
        "2026-12-23T11:55:00Z,1.1000,1.1010,1.0990,1.1005,100",
        "2026-12-23T11:56:00Z,1.1005,1.1020,1.1000,1.1015,120",
        "2026-12-23T11:59:30Z,1.1015,1.1020,1.1010,1.1018,20",
    ])
    series = CsvCandleProvider().load(
        path, symbol="eurusd", timeframe="M1", now=NOW
    )
    assert series.symbol == "EURUSD"
    assert len(series.candles) == 2
    assert series.candles[-1].close == Decimal("1.1015")


def test_strategy_view_never_exposes_unclosed_candle(tmp_path):
    path = write_csv(tmp_path, [
        "2026-12-23T11:55:00Z,1.1000,1.1010,1.0990,1.1005,100",
        "2026-12-23T11:56:00Z,1.1005,1.1020,1.1000,1.1015,120",
    ])
    series = CsvCandleProvider().load(
        path, symbol="EURUSD", timeframe="M1", now=NOW
    )
    visible = series.visible_at(
        datetime(2026, 12, 23, 11, 56, 59, tzinfo=timezone.utc)
    )
    assert len(visible) == 1
    assert visible[0].open_time.minute == 55


def test_csv_provider_rejects_naive_timestamps(tmp_path):
    path = write_csv(tmp_path, [
        "2026-12-23T11:55:00,1.1000,1.1010,1.0990,1.1005,100",
    ])
    with pytest.raises(ValueError, match="naive timestamp"):
        CsvCandleProvider().load(path, symbol="EURUSD", timeframe="M1", now=NOW)


def test_csv_provider_rejects_inconsistent_ohlc(tmp_path):
    path = write_csv(tmp_path, [
        "2026-12-23T11:55:00Z,1.1000,1.0990,1.0980,1.1005,100",
    ])
    with pytest.raises(ValueError, match="high is inconsistent"):
        CsvCandleProvider().load(path, symbol="EURUSD", timeframe="M1", now=NOW)


def test_csv_provider_rejects_duplicate_timestamps(tmp_path):
    row = "2026-12-23T11:55:00Z,1.1000,1.1010,1.0990,1.1005,100"
    path = write_csv(tmp_path, [row, row])
    with pytest.raises(ValueError, match="duplicate candle timestamp"):
        CsvCandleProvider().load(path, symbol="EURUSD", timeframe="M1", now=NOW)


def test_csv_provider_rejects_future_dated_candles(tmp_path):
    path = write_csv(tmp_path, [
        "2026-12-23T12:01:00Z,1.1000,1.1010,1.0990,1.1005,100",
    ])
    with pytest.raises(ValueError, match="future-dated"):
        CsvCandleProvider().load(path, symbol="EURUSD", timeframe="M1", now=NOW)


def test_csv_provider_requires_at_least_one_fully_closed_candle(tmp_path):
    path = write_csv(tmp_path, [
        "2026-12-23T11:59:30Z,1.1000,1.1010,1.0990,1.1005,100",
    ])
    with pytest.raises(ValueError, match="no fully closed"):
        CsvCandleProvider().load(path, symbol="EURUSD", timeframe="M1", now=NOW)


def test_csv_provider_rejects_negative_volume(tmp_path):
    path = write_csv(tmp_path, [
        "2026-12-23T11:55:00Z,1.1000,1.1010,1.0990,1.1005,-1",
    ])
    with pytest.raises(ValueError, match="volume"):
        CsvCandleProvider().load(path, symbol="EURUSD", timeframe="M1", now=NOW)


def test_candle_series_counts_gaps_without_silently_filling_them():
    bars = (
        Candle("EURUSD", "M1", NOW - timedelta(minutes=5),
               Decimal("1.1"), Decimal("1.2"), Decimal("1.0"), Decimal("1.15")),
        Candle("EURUSD", "M1", NOW - timedelta(minutes=2),
               Decimal("1.15"), Decimal("1.2"), Decimal("1.1"), Decimal("1.18")),
    )
    series = CandleSeries("EURUSD", "M1", bars, "test")
    assert series.gap_count == 2
    assert len(series.candles) == 2


def test_candle_series_counts_irregular_gap_as_missing_data():
    bars = (
        Candle("EURUSD", "M1", NOW - timedelta(minutes=5),
               Decimal("1.1"), Decimal("1.2"), Decimal("1.0"), Decimal("1.15")),
        Candle("EURUSD", "M1", NOW - timedelta(minutes=3, seconds=30),
               Decimal("1.15"), Decimal("1.2"), Decimal("1.1"), Decimal("1.18")),
    )
    assert CandleSeries("EURUSD", "M1", bars, "test").gap_count == 1


def test_csv_provider_accepts_utc_epoch_milliseconds_and_preserves_price_type(tmp_path):
    opened = NOW - timedelta(minutes=5)
    timestamp_ms = int(opened.timestamp() * 1000)
    path = write_csv(tmp_path, [
        f"{timestamp_ms},1.1000,1.1010,1.0990,1.1005,100",
    ])
    series = CsvCandleProvider().load(
        path, symbol="EURUSD", timeframe="M1", now=NOW, price_type="bid"
    )
    assert series.price_type == "bid"
    assert series.candles[0].open_time == opened


def write_ticks(tmp_path, rows):
    path = tmp_path / "ticks.csv"
    path.write_text(
        "timestamp,askPrice,bidPrice,askVolume,bidVolume\n"
        + "\n".join(rows) + "\n",
        encoding="utf-8",
    )
    return path


def test_dukascopy_tick_provider_builds_mid_candles_and_observed_spread(tmp_path):
    from bath.history import DukascopyTickCsvProvider

    base = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    rows = [
        f"{int(base.timestamp()*1000)},1.1002,1.1000,1,1",
        f"{int((base+timedelta(seconds=30)).timestamp()*1000)},1.1006,1.1002,1,1",
        f"{int((base+timedelta(minutes=1)).timestamp()*1000)},1.1003,1.1001,1,1",
        f"{int((base+timedelta(seconds=90)).timestamp()*1000)},1.1005,1.1003,1,1",
        f"{int((base+timedelta(minutes=2)).timestamp()*1000)},1.1008,1.1006,1,1",
    ]
    path = write_ticks(tmp_path, rows)
    series = DukascopyTickCsvProvider().load_candles(
        path, symbol="EURUSD", timeframe="M1", pip_size="0.0001",
        now=base + timedelta(minutes=2),
    )
    assert series.price_type == "mid"
    assert len(series.candles) == 2
    assert series.candles[0].open == Decimal("1.1001")
    assert series.candles[0].high == Decimal("1.1004")
    assert series.candles[0].close == Decimal("1.1004")
    assert series.candles[0].spread_pips == Decimal("3")
    assert series.candles[1].spread_pips == Decimal("2")


def test_dukascopy_tick_provider_rejects_crossed_market(tmp_path):
    from bath.history import DukascopyTickCsvProvider
    path = write_ticks(tmp_path, [
        f"{int(NOW.timestamp()*1000)},1.0999,1.1000,1,1",
    ])
    with pytest.raises(ValueError, match="bid/ask is invalid"):
        DukascopyTickCsvProvider().load_candles(
            path, symbol="EURUSD", timeframe="M1", now=NOW
        )


def test_dukascopy_tick_provider_rejects_out_of_order_ticks(tmp_path):
    from bath.history import DukascopyTickCsvProvider
    first = NOW - timedelta(minutes=2)
    second = NOW - timedelta(minutes=3)
    path = write_ticks(tmp_path, [
        f"{int(first.timestamp()*1000)},1.1002,1.1000,1,1",
        f"{int(second.timestamp()*1000)},1.1002,1.1000,1,1",
    ])
    with pytest.raises(ValueError, match="not ordered"):
        DukascopyTickCsvProvider().load_candles(
            path, symbol="EURUSD", timeframe="M1", now=NOW
        )


def test_dukascopy_tick_provider_excludes_incomplete_current_bar(tmp_path):
    from bath.history import DukascopyTickCsvProvider
    path = write_ticks(tmp_path, [
        f"{int(NOW.timestamp()*1000)},1.1002,1.1000,1,1",
    ])
    with pytest.raises(ValueError, match="no fully closed"):
        DukascopyTickCsvProvider().load_candles(
            path, symbol="EURUSD", timeframe="M1", now=NOW
        )


def test_csv_provider_rejects_overlapping_candle_intervals(tmp_path):
    path = write_csv(tmp_path, [
        "2026-12-23T11:55:00Z,1.1000,1.1010,1.0990,1.1005,100",
        "2026-12-23T11:55:30Z,1.1005,1.1020,1.1000,1.1015,120",
    ])
    with pytest.raises(ValueError, match="non-overlapping"):
        CsvCandleProvider().load(
            path, symbol="EURUSD", timeframe="M1", now=NOW
        )


@pytest.mark.parametrize("timestamps", [
    ("946684800", "946684860"),
    ("946684800000", "946684860000"),
])
def test_csv_provider_parses_early_unix_seconds_and_milliseconds(tmp_path, timestamps):
    path = write_csv(tmp_path, [
        f"{timestamps[0]},1.1000,1.1010,1.0990,1.1005,100",
        f"{timestamps[1]},1.1005,1.1020,1.1000,1.1015,120",
    ])
    series = CsvCandleProvider().load(
        path, symbol="EURUSD", timeframe="M1", now=NOW
    )
    assert len(series.candles) == 2
    assert series.candles[0].open_time == datetime(2000, 1, 1, tzinfo=timezone.utc)

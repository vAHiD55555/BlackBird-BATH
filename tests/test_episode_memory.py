from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from bath.episode_memory import EpisodeMemory, EpisodeMemoryError, context_digest
from bath.ledger import EventLedger


HASH = "a" * 64
NOW = datetime.now(timezone.utc)


def memory(tmp_path):
    ledger = EventLedger(str(tmp_path / "episodes.sqlite3"))
    return EpisodeMemory(ledger), ledger


def forecast(memory_store, episode_id="ep-001", created_at=NOW):
    return memory_store.record_forecast(
        episode_id=episode_id,
        agent_id="researcher",
        symbol="eurusd",
        context_hash=HASH,
        forecast={
            "side": "BUY",
            "stop_loss": "1.0990",
            "rationale": "test hypothesis",
        },
        created_at=created_at,
    )


def test_forecast_is_recorded_before_outcome_and_reconstructed(tmp_path):
    store, ledger = memory(tmp_path)
    forecast_id = forecast(store)
    assert len(ledger.read_all()) == 1
    assert store.episodes()[0]["forecast"]["event_id"] == forecast_id
    assert store.episodes()[0]["outcome"] is None

    outcome_id = store.record_outcome(
        episode_id="ep-001",
        net_pnl_after_costs="12.50",
        metrics={"fees": "1.20", "bars_held": 4},
        observed_at=datetime.now(timezone.utc),
    )
    episode = store.episodes()[0]
    assert episode["outcome"]["event_id"] == outcome_id
    assert episode["outcome"]["forecast_event_id"] == forecast_id
    assert episode["outcome"]["result"] == "WIN"
    assert episode["outcome"]["net_pnl_after_costs"] == "12.50"
    assert ledger.verify_integrity()


def test_outcome_cannot_precede_forecast(tmp_path):
    store, _ = memory(tmp_path)
    with pytest.raises(EpisodeMemoryError, match="forecast"):
        store.record_outcome(
            episode_id="missing",
            net_pnl_after_costs="1",
            observed_at=NOW,
        )


def test_forecast_retry_is_idempotent_but_mutation_is_rejected(tmp_path):
    store, ledger = memory(tmp_path)
    first = forecast(store)
    second = forecast(store)
    assert first == second
    assert len(ledger.read_all()) == 1

    with pytest.raises(EpisodeMemoryError, match="different event content"):
        store.record_forecast(
            episode_id="ep-001",
            agent_id="researcher",
            symbol="EURUSD",
            context_hash="b" * 64,
            forecast={"side": "SELL"},
            created_at=NOW,
        )


def test_outcome_retry_is_idempotent_and_conflict_is_rejected(tmp_path):
    store, ledger = memory(tmp_path)
    forecast(store)
    first = store.record_outcome(
        episode_id="ep-001",
        net_pnl_after_costs="-2.25",
        metrics={"fees": "0.25"},
        observed_at=datetime.now(timezone.utc),
    )
    second = store.record_outcome(
        episode_id="ep-001",
        net_pnl_after_costs="-2.25",
        metrics={"fees": "0.25"},
        observed_at=datetime.now(timezone.utc),
    )
    assert first == second
    assert len(ledger.read_all()) == 2

    with pytest.raises(EpisodeMemoryError, match="different event content"):
        store.record_outcome(
            episode_id="ep-001",
            net_pnl_after_costs="9.00",
            metrics={"fees": "0.25"},
            observed_at=datetime.now(timezone.utc),
        )


def test_invalid_or_unbounded_forecast_is_rejected(tmp_path):
    store, ledger = memory(tmp_path)
    with pytest.raises(EpisodeMemoryError, match="SHA-256"):
        store.record_forecast(
            episode_id="ep-bad",
            agent_id="researcher",
            symbol="EURUSD",
            context_hash="not-a-hash",
            forecast={"side": "BUY"},
        )
    with pytest.raises(EpisodeMemoryError, match="finite JSON"):
        store.record_forecast(
            episode_id="ep-bad",
            agent_id="researcher",
            symbol="EURUSD",
            context_hash=HASH,
            forecast={"score": float("nan")},
        )
    with pytest.raises(EpisodeMemoryError, match="size limit"):
        store.record_forecast(
            episode_id="ep-bad",
            agent_id="researcher",
            symbol="EURUSD",
            context_hash=HASH,
            forecast={"text": "x" * 9000},
        )
    assert ledger.read_all() == []


def test_timezone_and_forecast_outcome_chronology_are_enforced(tmp_path):
    store, _ = memory(tmp_path)
    with pytest.raises(EpisodeMemoryError, match="timezone-aware"):
        forecast(store, created_at=datetime.now())
    forecast(store)
    with pytest.raises(EpisodeMemoryError, match="cannot precede"):
        store.record_outcome(
            episode_id="ep-001",
            net_pnl_after_costs="0",
            observed_at=NOW - timedelta(minutes=1),
        )


def test_concurrent_forecast_retries_create_one_event(tmp_path):
    store, ledger = memory(tmp_path)
    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(lambda _: forecast(store), range(8)))
    assert len(set(ids)) == 1
    assert len(ledger.read_all()) == 1
    assert ledger.verify_integrity()



def test_context_digest_is_canonical_and_rejects_nonfinite_values():
    assert context_digest({"bid": 1.1, "ask": 1.2}) == context_digest(
        {"ask": 1.2, "bid": 1.1}
    )
    with pytest.raises(EpisodeMemoryError, match="finite JSON"):
        context_digest({"indicator": float("nan")})



def test_future_dated_outcome_is_rejected(tmp_path):
    store, ledger = memory(tmp_path)
    forecast(store)
    with pytest.raises(EpisodeMemoryError, match="future-dated"):
        store.record_outcome(
            episode_id="ep-001",
            net_pnl_after_costs="1",
            observed_at=datetime.now(timezone.utc) + timedelta(days=1),
        )
    assert len(ledger.read_all()) == 1



def test_forecast_without_explicit_timestamp_is_retry_safe(tmp_path):
    store, ledger = memory(tmp_path)
    kwargs = dict(
        episode_id="ep-default-time",
        agent_id="researcher",
        symbol="EURUSD",
        context_hash=HASH,
        forecast={"side": "BUY"},
    )
    first = store.record_forecast(**kwargs)
    second = store.record_forecast(**kwargs)
    assert first == second
    assert len(ledger.read_all()) == 1


def test_outcome_retry_compares_decimal_value_but_preserves_json_types(tmp_path):
    store, ledger = memory(tmp_path)
    forecast(store)
    first = store.record_outcome(
        episode_id="ep-001",
        net_pnl_after_costs="1.0",
        metrics={"flag": True},
    )
    # Numerically equivalent PnL is a safe retry even with different formatting.
    second = store.record_outcome(
        episode_id="ep-001",
        net_pnl_after_costs="1.00",
        metrics={"flag": True},
    )
    assert first == second
    # JSON true and JSON 1 must not be treated as identical metrics.
    with pytest.raises(EpisodeMemoryError):
        store.record_outcome(
            episode_id="ep-001",
            net_pnl_after_costs="1.00",
            metrics={"flag": 1},
        )
    assert len(ledger.read_all()) == 2


def test_append_once_rejects_colon_in_event_type(tmp_path):
    ledger = EventLedger(str(tmp_path / "events.sqlite3"))
    with pytest.raises(ValueError, match="cannot contain"):
        ledger.append_once("agent:forecast", {"x": 1}, idempotency_key="k")
    assert ledger.read_all() == []


def test_outcome_record_has_a_total_size_bound(tmp_path):
    store, ledger = memory(tmp_path)
    forecast(store)
    with pytest.raises(EpisodeMemoryError, match="complete outcome record"):
        store.record_outcome(
            episode_id="ep-001",
            net_pnl_after_costs="1" * 25000,
        )
    assert len(ledger.read_all()) == 1

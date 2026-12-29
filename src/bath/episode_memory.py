"""Append-only, outcome-linked memory for agent research episodes."""
from datetime import datetime, timezone
import hashlib
from decimal import Decimal, InvalidOperation
import json
import re
from typing import Any

from .ledger import EventLedger


_MAX_FORECAST_BYTES = 8 * 1024
_MAX_METRICS_BYTES = 8 * 1024
_MAX_OUTCOME_RECORD_BYTES = 20 * 1024
_EPISODE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SYMBOL = re.compile(r"^[A-Z]{6,12}$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")


class EpisodeMemoryError(ValueError):
    """Invalid, missing or conflicting episode memory data."""


def _aware_timestamp(value: datetime | None, field: str) -> datetime:
    result = value or datetime.now(timezone.utc)
    if not isinstance(result, datetime) or result.tzinfo is None:
        raise EpisodeMemoryError(f"{field} must be timezone-aware")
    return result.astimezone(timezone.utc)


def _bounded_object(value: dict[str, Any], *, field: str, limit: int) -> str:
    if not isinstance(value, dict):
        raise EpisodeMemoryError(f"{field} must be an object")
    try:
        encoded = json.dumps(
            value, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise EpisodeMemoryError(f"{field} must contain finite JSON values") from exc
    if len(encoded.encode("utf-8")) > limit:
        raise EpisodeMemoryError(f"{field} exceeds the size limit")
    return encoded


def context_digest(context: dict[str, Any]) -> str:
    """Return a stable SHA-256 digest for a bounded, JSON-safe research context."""
    encoded = _bounded_object(context, field="context", limit=32 * 1024)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class EpisodeMemory:
    """Persists forecasts before outcomes; never edits a prior forecast."""

    FORECAST_EVENT = "agent.episode_forecasted"
    OUTCOME_EVENT = "agent.episode_outcome_recorded"

    def __init__(self, ledger: EventLedger):
        self.ledger = ledger

    @staticmethod
    def _episode_id(value: str) -> str:
        if not isinstance(value, str) or not _EPISODE_ID.fullmatch(value):
            raise EpisodeMemoryError("episode_id is invalid")
        return value

    def record_forecast(
        self,
        *,
        episode_id: str,
        agent_id: str,
        symbol: str,
        context_hash: str,
        forecast: dict[str, Any],
        created_at: datetime | None = None,
    ) -> str:
        episode_id = self._episode_id(episode_id)
        if not isinstance(agent_id, str) or not agent_id.strip() or len(agent_id) > 80:
            raise EpisodeMemoryError("agent_id is invalid")
        normalized_symbol = str(symbol).strip().upper()
        if not _SYMBOL.fullmatch(normalized_symbol):
            raise EpisodeMemoryError("symbol must be a normalized Forex-style symbol")
        if not isinstance(context_hash, str) or not _SHA256.fullmatch(context_hash):
            raise EpisodeMemoryError("context_hash must be a lowercase SHA-256 digest")
        forecast_json = _bounded_object(
            forecast, field="forecast", limit=_MAX_FORECAST_BYTES
        )
        timestamp = _aware_timestamp(created_at, "created_at")
        if (timestamp - datetime.now(timezone.utc)).total_seconds() > 2:
            raise EpisodeMemoryError("created_at cannot be future-dated")
        payload = {
            "episode_id": episode_id,
            "agent_id": agent_id.strip(),
            "symbol": normalized_symbol,
            "context_hash": context_hash,
            "forecast": json.loads(forecast_json),
            "created_at": timestamp.isoformat(),
        }
        # A caller that omits created_at may safely retry, including after a
        # concurrent writer won the race. Explicit timestamps remain exact.
        if created_at is None:
            if not self.ledger.verify_integrity():
                raise EpisodeMemoryError("event ledger integrity failure")
            existing = [
                event for event in self.ledger.read_all()
                if event["event_type"] == self.FORECAST_EVENT
                and event["payload"].get("episode_id") == episode_id
            ]
            if existing:
                prior = existing[0]
                stable_keys = ("episode_id", "agent_id", "symbol", "context_hash", "forecast")
                if len(existing) == 1 and all(
                    prior["payload"].get(key) == payload.get(key) for key in stable_keys
                ):
                    return prior["event_id"]
                raise EpisodeMemoryError("episode forecast already exists with different content")
        try:
            return self.ledger.append_once(
                self.FORECAST_EVENT, payload,
                idempotency_key=f"episode:{episode_id}:forecast",
            )
        except (RuntimeError, ValueError) as exc:
            if created_at is None and self.ledger.verify_integrity():
                existing = [
                    event for event in self.ledger.read_all()
                    if event["event_type"] == self.FORECAST_EVENT
                    and event["payload"].get("episode_id") == episode_id
                ]
                if len(existing) == 1:
                    prior = existing[0]
                    stable_keys = ("episode_id", "agent_id", "symbol", "context_hash", "forecast")
                    if all(prior["payload"].get(key) == payload.get(key) for key in stable_keys):
                        return prior["event_id"]
            raise EpisodeMemoryError(str(exc)) from exc

    def record_outcome(
        self,
        *,
        episode_id: str,
        net_pnl_after_costs: str | Decimal | int | float,
        metrics: dict[str, Any] | None = None,
        observed_at: datetime | None = None,
    ) -> str:
        episode_id = self._episode_id(episode_id)
        try:
            pnl = Decimal(str(net_pnl_after_costs))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise EpisodeMemoryError("net_pnl_after_costs must be a decimal") from exc
        if not pnl.is_finite():
            raise EpisodeMemoryError("net_pnl_after_costs must be finite")
        timestamp = _aware_timestamp(observed_at, "observed_at")
        if (timestamp - datetime.now(timezone.utc)).total_seconds() > 2:
            raise EpisodeMemoryError("observed_at cannot be future-dated")
        metrics_json = _bounded_object(
            {} if metrics is None else metrics, field="metrics", limit=_MAX_METRICS_BYTES
        )

        if not self.ledger.verify_integrity():
            raise EpisodeMemoryError("event ledger integrity failure")
        events = self.ledger.read_all()
        forecasts = [
            event for event in events
            if event["event_type"] == self.FORECAST_EVENT
            and event["payload"].get("episode_id") == episode_id
        ]
        if len(forecasts) != 1:
            raise EpisodeMemoryError("exactly one recorded forecast is required before outcome")
        forecast_event = forecasts[0]
        created = datetime.fromisoformat(forecast_event["payload"]["created_at"])
        if timestamp < created:
            raise EpisodeMemoryError("outcome cannot precede its forecast")

        result = "WIN" if pnl > 0 else "LOSS" if pnl < 0 else "FLAT"
        payload = {
            "episode_id": episode_id,
            "forecast_event_id": forecast_event["event_id"],
            "net_pnl_after_costs": str(pnl),
            "result": result,
            "metrics": json.loads(metrics_json),
            "observed_at": timestamp.isoformat(),
        }
        if len(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False).encode("utf-8")) > _MAX_OUTCOME_RECORD_BYTES:
            raise EpisodeMemoryError("complete outcome record exceeds the size limit")
        try:
            return self.ledger.append_once(
                self.OUTCOME_EVENT, payload,
                idempotency_key=f"episode:{episode_id}:outcome",
            )
        except (RuntimeError, ValueError) as exc:
            # Concurrent retries may race with different default timestamps.
            # Accept only an already-recorded semantically identical outcome.
            if not self.ledger.verify_integrity():
                raise EpisodeMemoryError("event ledger integrity failure") from exc
            existing = [
                event for event in self.ledger.read_all()
                if event["event_type"] == self.OUTCOME_EVENT
                and event["payload"].get("episode_id") == episode_id
            ]
            if len(existing) == 1:
                prior = existing[0]["payload"]
                try:
                    prior_metrics_json = _bounded_object(
                        prior.get("metrics"), field="metrics", limit=_MAX_METRICS_BYTES
                    )
                except EpisodeMemoryError:
                    prior_metrics_json = None
                same_result = (
                    prior.get("forecast_event_id") == payload["forecast_event_id"]
                    and Decimal(str(prior.get("net_pnl_after_costs"))) == pnl
                    and prior.get("result") == result
                    and prior_metrics_json == metrics_json
                )
                if same_result:
                    return existing[0]["event_id"]
            raise EpisodeMemoryError(str(exc)) from exc

    def episodes(self) -> list[dict[str, Any]]:
        if not self.ledger.verify_integrity():
            raise EpisodeMemoryError("event ledger integrity failure")
        forecasts: dict[str, dict[str, Any]] = {}
        outcomes: dict[str, dict[str, Any]] = {}
        for event in self.ledger.read_all():
            payload = event["payload"]
            episode_id = payload.get("episode_id")
            if event["event_type"] == self.FORECAST_EVENT:
                if episode_id in forecasts:
                    raise EpisodeMemoryError("duplicate forecast episode detected")
                forecasts[episode_id] = {"event_id": event["event_id"], **payload}
            elif event["event_type"] == self.OUTCOME_EVENT:
                if episode_id in outcomes:
                    raise EpisodeMemoryError("duplicate outcome episode detected")
                outcomes[episode_id] = {"event_id": event["event_id"], **payload}
        result = []
        for episode_id, forecast in forecasts.items():
            outcome = outcomes.get(episode_id)
            if outcome and outcome.get("forecast_event_id") != forecast["event_id"]:
                raise EpisodeMemoryError("outcome does not reference its forecast")
            result.append({"forecast": forecast, "outcome": outcome})
        if set(outcomes) - set(forecasts):
            raise EpisodeMemoryError("orphan outcome event detected")
        return sorted(result, key=lambda item: item["forecast"]["created_at"])

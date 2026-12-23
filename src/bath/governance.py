"""Persistent supervisor agent governance and quarantine state machine."""
from collections import deque
from enum import Enum
from threading import RLock
from functools import wraps

from .ledger import EventLedger


def _governance_locked(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return wrapped


class AgentState(str, Enum):
    ACTIVE = "ACTIVE"
    LIMITED = "LIMITED"
    PROBATION = "PROBATION"
    QUARANTINED = "QUARANTINED"
    DISABLED = "DISABLED"


class SupervisorGovernance:
    """Rebuilds agent state from an append-only, tamper-evident event ledger."""

    def __init__(self, ledger: EventLedger, *, max_consecutive_failures: int = 2,
                 rolling_window: int = 10, max_window_failures: int = 3,
                 probation_successes: int = 10):
        if max_consecutive_failures < 1 or rolling_window < 1:
            raise ValueError("failure thresholds must be positive")
        if not 1 <= max_window_failures <= rolling_window:
            raise ValueError("window failure threshold is invalid")
        if probation_successes < 1:
            raise ValueError("probation_successes must be positive")
        self._lock = RLock()
        self.ledger = ledger
        self.max_consecutive_failures = max_consecutive_failures
        self.rolling_window = rolling_window
        self.max_window_failures = max_window_failures
        self.probation_successes = probation_successes
        self._states: dict[str, AgentState] = {}
        self._outcomes: dict[str, deque[bool]] = {}
        self._consecutive_failures: dict[str, int] = {}
        self._probation_successes: dict[str, int] = {}
        self._reported_ids: dict[str, str] = {}
        self._rebuild()

    def _rebuild(self) -> None:
        if not self.ledger.verify_integrity():
            raise RuntimeError("supervisor governance ledger integrity failure")
        for event in self.ledger.read_all():
            data = event["payload"]
            kind = event["event_type"]
            agent_id = data.get("agent_id")
            if not agent_id:
                continue
            if kind == "supervisor.agent_registered":
                self._states.setdefault(agent_id, AgentState.ACTIVE)
                self._outcomes.setdefault(agent_id, deque(maxlen=self.rolling_window))
                self._consecutive_failures.setdefault(agent_id, 0)
                self._probation_successes.setdefault(agent_id, 0)
            elif kind == "supervisor.agent_state_changed":
                self._states[agent_id] = AgentState(data["to_state"])
                self._outcomes.setdefault(agent_id, deque(maxlen=self.rolling_window))
                self._consecutive_failures.setdefault(agent_id, 0)
                self._probation_successes.setdefault(agent_id, 0)
                if data["to_state"] == AgentState.PROBATION.value:
                    self._probation_successes[agent_id] = 0
                    if data.get("reason") == "reviewed_recovery":
                        self._outcomes[agent_id].clear()
                        self._consecutive_failures[agent_id] = 0
            elif kind == "supervisor.agent_outcome":
                report_id = data.get("report_id")
                if report_id and report_id in self._reported_ids:
                    if self._reported_ids[report_id] != agent_id:
                        raise RuntimeError("supervisor report ID is bound to another agent")
                    continue
                if report_id:
                    self._reported_ids[report_id] = agent_id
                self._apply_outcome(
                    agent_id, bool(data["success"]), bool(data.get("critical", False)),
                    persist=False,
                )

    @_governance_locked
    def register_agent(self, agent_id: str) -> None:
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ValueError("agent_id is required")
        agent_id = agent_id.strip()
        if agent_id in self._states:
            return
        self.ledger.append("supervisor.agent_registered", {
            "agent_id": agent_id,
            "initial_state": AgentState.ACTIVE.value,
        })
        self._states[agent_id] = AgentState.ACTIVE
        self._outcomes[agent_id] = deque(maxlen=self.rolling_window)
        self._consecutive_failures[agent_id] = 0
        self._probation_successes[agent_id] = 0

    def state(self, agent_id: str) -> AgentState:
        return self._states.get(agent_id, AgentState.DISABLED)

    def history(self, agent_id: str) -> tuple[bool, ...]:
        return tuple(self._outcomes.get(agent_id, ()))

    @_governance_locked
    def record_outcome(self, agent_id: str, *, success: bool,
                       critical: bool = False, reason: str = "",
                       report_id: str | None = None) -> AgentState:
        if agent_id not in self._states:
            raise ValueError("unregistered agent")
        if not isinstance(success, bool) or not isinstance(critical, bool):
            raise ValueError("outcome flags must be booleans")
        if report_id is not None:
            if not isinstance(report_id, str) or not report_id.strip():
                raise ValueError("report_id must be non-empty text")
            if report_id in self._reported_ids:
                if self._reported_ids[report_id] != agent_id:
                    raise ValueError("report_id belongs to another agent")
                return self.state(agent_id)
        self.ledger.append("supervisor.agent_outcome", {
            "agent_id": agent_id,
            "success": success,
            "critical": critical,
            "reason": str(reason)[:500],
            "report_id": report_id,
        })
        if report_id is not None:
            self._reported_ids[report_id] = agent_id
        try:
            return self._apply_outcome(agent_id, success, critical, persist=True)
        except Exception:
            # The outcome event may already be durable while the following
            # state-change append failed. Rebuild from the ledger so a retry
            # cannot silently suppress the committed outcome.
            self._states.clear()
            self._outcomes.clear()
            self._consecutive_failures.clear()
            self._probation_successes.clear()
            self._reported_ids.clear()
            self._rebuild()
            raise

    def _apply_outcome(self, agent_id: str, success: bool,
                       critical: bool, *, persist: bool) -> AgentState:
        state = self._states.get(agent_id, AgentState.DISABLED)
        outcomes = self._outcomes.setdefault(agent_id, deque(maxlen=self.rolling_window))
        outcomes.append(success)
        if success:
            self._consecutive_failures[agent_id] = 0
            if state == AgentState.PROBATION:
                count = self._probation_successes.get(agent_id, 0) + 1
                self._probation_successes[agent_id] = count
                if count >= self.probation_successes:
                    self._change_state(agent_id, AgentState.ACTIVE,
                                       "probation_success_threshold", persist)
        else:
            self._consecutive_failures[agent_id] = self._consecutive_failures.get(agent_id, 0) + 1
            if state == AgentState.PROBATION:
                self._probation_successes[agent_id] = 0
            if state == AgentState.ACTIVE:
                self._change_state(agent_id, AgentState.PROBATION,
                                   "first_qualifying_failure", persist)
        failures = sum(not item for item in outcomes)
        if critical or (
            self._consecutive_failures.get(agent_id, 0) >= self.max_consecutive_failures
            or failures >= self.max_window_failures
        ):
            if state not in {AgentState.DISABLED, AgentState.QUARANTINED}:
                self._change_state(
                    agent_id, AgentState.QUARANTINED,
                    "critical_violation" if critical else "failure_threshold", persist
                )
        return self.state(agent_id)

    def _change_state(self, agent_id: str, target: AgentState,
                      reason: str, persist: bool) -> None:
        current = self.state(agent_id)
        if current == target:
            return
        if persist:
            self.ledger.append("supervisor.agent_state_changed", {
                "agent_id": agent_id,
                "from_state": current.value,
                "to_state": target.value,
                "reason": reason,
            })
        self._states[agent_id] = target
        if target == AgentState.PROBATION:
            self._probation_successes[agent_id] = 0

    @_governance_locked
    def restore_to_probation(self, agent_id: str, *, reviewer_id: str,
                             evidence: str) -> None:
        if self.state(agent_id) != AgentState.QUARANTINED:
            raise ValueError("only quarantined agents can be restored")
        if not reviewer_id.strip() or not evidence.strip():
            raise ValueError("reviewer and recovery evidence are required")
        self.ledger.append("supervisor.agent_state_changed", {
            "agent_id": agent_id,
            "from_state": AgentState.QUARANTINED.value,
            "to_state": AgentState.PROBATION.value,
            "reason": "reviewed_recovery",
            "reviewer_id": reviewer_id.strip(),
            "evidence": evidence.strip()[:1000],
        })
        self._states[agent_id] = AgentState.PROBATION
        self._probation_successes[agent_id] = 0
        self._consecutive_failures[agent_id] = 0
        self._outcomes[agent_id] = deque(maxlen=self.rolling_window)

    @_governance_locked
    def disable(self, agent_id: str, *, reviewer_id: str, reason: str) -> None:
        if agent_id not in self._states:
            raise ValueError("unregistered agent")
        if not reviewer_id.strip() or not reason.strip():
            raise ValueError("reviewer and reason are required")
        self.ledger.append("supervisor.agent_state_changed", {
            "agent_id": agent_id,
            "from_state": self.state(agent_id).value,
            "to_state": AgentState.DISABLED.value,
            "reason": reason.strip()[:500],
            "reviewer_id": reviewer_id.strip(),
        })
        self._states[agent_id] = AgentState.DISABLED

from datetime import datetime, timezone

import pytest

from bath.governance import AgentState, SupervisorGovernance
from bath.ledger import EventLedger


def governance(tmp_path, **kwargs):
    return SupervisorGovernance(
        EventLedger(str(tmp_path / "supervisor.sqlite3")), **kwargs
    )


def test_agent_enters_probation_then_quarantine_after_consecutive_failures(tmp_path):
    g = governance(tmp_path)
    g.register_agent("trader-a")
    assert g.state("trader-a") == AgentState.ACTIVE
    assert g.record_outcome("trader-a", success=False, reason="invalid proposal") == AgentState.PROBATION
    assert g.record_outcome("trader-a", success=False, reason="repeat violation") == AgentState.QUARANTINED


def test_critical_violation_quarantines_immediately(tmp_path):
    g = governance(tmp_path)
    g.register_agent("trader-a")
    assert g.record_outcome(
        "trader-a", success=False, critical=True, reason="policy bypass attempt"
    ) == AgentState.QUARANTINED


def test_quarantine_requires_reviewed_recovery_and_probation_successes(tmp_path):
    g = governance(tmp_path, probation_successes=3)
    g.register_agent("trader-a")
    g.record_outcome("trader-a", success=False, critical=True, reason="critical")
    with pytest.raises(ValueError, match="evidence"):
        g.restore_to_probation("trader-a", reviewer_id="reviewer", evidence="")
    g.restore_to_probation(
        "trader-a", reviewer_id="reviewer", evidence="independent audit passed"
    )
    assert g.state("trader-a") == AgentState.PROBATION
    restored = SupervisorGovernance(EventLedger(str(tmp_path / "supervisor.sqlite3")),
                                    probation_successes=3)
    assert restored.state("trader-a") == AgentState.PROBATION
    assert restored.history("trader-a") == ()
    g.record_outcome("trader-a", success=True)
    g.record_outcome("trader-a", success=True)
    assert g.state("trader-a") == AgentState.PROBATION
    g.record_outcome("trader-a", success=True)
    assert g.state("trader-a") == AgentState.ACTIVE


def test_agent_state_and_outcomes_replay_after_restart(tmp_path):
    path = str(tmp_path / "supervisor.sqlite3")
    ledger = EventLedger(path)
    g = SupervisorGovernance(ledger)
    g.register_agent("trader-a")
    g.record_outcome("trader-a", success=False)
    g.record_outcome("trader-a", success=False)
    assert g.state("trader-a") == AgentState.QUARANTINED

    restored = SupervisorGovernance(EventLedger(path))
    assert restored.state("trader-a") == AgentState.QUARANTINED
    assert restored.history("trader-a") == (False, False)
    assert restored.ledger.verify_integrity()


def test_disabled_agent_cannot_be_restored_by_probation_path(tmp_path):
    g = governance(tmp_path)
    g.register_agent("trader-a")
    g.disable("trader-a", reviewer_id="admin", reason="retired agent")
    assert g.state("trader-a") == AgentState.DISABLED
    with pytest.raises(ValueError, match="only quarantined"):
        g.restore_to_probation(
            "trader-a", reviewer_id="admin", evidence="review"
        )


def test_unregistered_agent_is_disabled_and_cannot_report_outcomes(tmp_path):
    g = governance(tmp_path)
    assert g.state("unknown") == AgentState.DISABLED
    with pytest.raises(ValueError, match="unregistered"):
        g.record_outcome("unknown", success=False)


def test_probation_success_counter_resets_after_failure(tmp_path):
    g = governance(tmp_path, probation_successes=2)
    g.register_agent("trader-a")
    g.record_outcome("trader-a", success=False)
    g.record_outcome("trader-a", success=True)
    g.record_outcome("trader-a", success=False)
    assert g.state("trader-a") == AgentState.PROBATION
    g.record_outcome("trader-a", success=True)
    assert g.state("trader-a") == AgentState.PROBATION
    g.record_outcome("trader-a", success=True)
    assert g.state("trader-a") == AgentState.ACTIVE


def test_outcome_report_id_is_idempotent_and_bound_to_agent(tmp_path):
    g = governance(tmp_path)
    g.register_agent("trader-a")
    g.register_agent("trader-b")
    first = g.record_outcome(
        "trader-a", success=False, report_id="stable-report-1"
    )
    duplicate = g.record_outcome(
        "trader-a", success=False, report_id="stable-report-1"
    )
    assert first == duplicate == AgentState.PROBATION
    assert g.history("trader-a") == (False,)
    with pytest.raises(ValueError, match="another agent"):
        g.record_outcome(
            "trader-b", success=False, report_id="stable-report-1"
        )


def test_concurrent_duplicate_report_id_is_applied_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    g = governance(tmp_path, max_consecutive_failures=2)
    g.register_agent("trader-a")
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(
            lambda _: g.record_outcome(
                "trader-a", success=False, report_id="stable-report-1"
            ),
            range(16),
        ))
    assert len(results) == 16
    assert g.history("trader-a") == (False,)
    assert g.state("trader-a") == AgentState.PROBATION


def test_committed_outcome_is_recovered_if_state_change_append_fails(tmp_path, monkeypatch):
    g = governance(tmp_path, max_consecutive_failures=2)
    g.register_agent("trader-a")
    original_append = g.ledger.append
    failed = {"once": False}

    def flaky_append(event_type, payload):
        if event_type == "supervisor.agent_state_changed" and not failed["once"]:
            failed["once"] = True
            raise OSError("simulated disk interruption after outcome commit")
        return original_append(event_type, payload)

    monkeypatch.setattr(g.ledger, "append", flaky_append)
    with pytest.raises(OSError, match="simulated disk interruption"):
        g.record_outcome(
            "trader-a", success=False, critical=True, report_id="durable-report"
        )
    monkeypatch.setattr(g.ledger, "append", original_append)
    assert g.state("trader-a") == AgentState.QUARANTINED
    assert g.record_outcome(
        "trader-a", success=False, critical=True, report_id="durable-report"
    ) == AgentState.QUARANTINED
    assert sum(
        1 for event in g.ledger.read_all()
        if event["event_type"] == "supervisor.agent_outcome"
        and event["payload"].get("report_id") == "durable-report"
    ) == 1

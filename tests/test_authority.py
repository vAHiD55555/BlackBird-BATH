from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from bath.authority import (
    SupervisorApprovalError, SupervisorAuthority, SupervisorUnavailableError,
)
from bath.models import Side, TradeProposal

NOW = datetime.now(timezone.utc)
SECRET = "test-supervisor-secret-at-least-32-bytes-long"


def proposal(quantity=0.1):
    return TradeProposal(
        "approval-1", "trader-a", "EURUSD", Side.BUY,
        1.1001, 1.0990, quantity, NOW,
    )


def test_valid_supervisor_approval_verifies_and_returns_risk_scale():
    authority = SupervisorAuthority(SECRET)
    item = proposal()
    approval = authority.issue(
        item, reviewer_id="supervisor-b", risk_scale="0.5", now=NOW
    )
    assert authority.verify(approval, item, now=NOW) == Decimal("0.5")


def test_supervisor_cannot_approve_its_own_proposal():
    with pytest.raises(SupervisorApprovalError, match="own proposal"):
        SupervisorAuthority(SECRET).issue(
            proposal(), reviewer_id="trader-a", now=NOW
        )


def test_expired_approval_is_rejected():
    authority = SupervisorAuthority(SECRET)
    item = proposal()
    approval = authority.issue(
        item, reviewer_id="supervisor-b",
        now=NOW - timedelta(seconds=40), ttl_seconds=30,
    )
    with pytest.raises(SupervisorApprovalError, match="expired"):
        authority.verify(approval, item, now=NOW)


def test_modified_proposal_is_rejected():
    authority = SupervisorAuthority(SECRET)
    item = proposal()
    approval = authority.issue(item, reviewer_id="supervisor-b", now=NOW)
    modified = replace(item, quantity=0.2)
    with pytest.raises(SupervisorApprovalError, match="changed"):
        authority.verify(approval, modified, now=NOW)


def test_tampered_signature_is_rejected():
    authority = SupervisorAuthority(SECRET)
    item = proposal()
    approval = authority.issue(item, reviewer_id="supervisor-b", now=NOW)
    tampered = replace(approval, signature="0" * 64)
    with pytest.raises(SupervisorApprovalError, match="signature"):
        authority.verify(tampered, item, now=NOW)


def test_rejected_supervisor_decision_cannot_be_used():
    authority = SupervisorAuthority(SECRET)
    item = proposal()
    approval = authority.issue(
        item, reviewer_id="supervisor-b", approved=False, now=NOW
    )
    with pytest.raises(SupervisorApprovalError, match="rejected"):
        authority.verify(approval, item, now=NOW)


@pytest.mark.parametrize("scale", ["0", "-1", "1.01", "NaN", "Infinity"])
def test_invalid_risk_scale_is_rejected(scale):
    with pytest.raises(SupervisorApprovalError, match="risk scale"):
        SupervisorAuthority(SECRET).issue(
            proposal(), reviewer_id="supervisor-b", risk_scale=scale, now=NOW
        )


def test_short_secret_is_rejected():
    with pytest.raises(ValueError, match="32 bytes"):
        SupervisorAuthority("too-short")


def test_supervisor_key_must_be_configured(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("BATH_SUPERVISOR_HMAC_KEY", raising=False)
    with pytest.raises(SupervisorApprovalError, match="not configured|missing"):
        SupervisorAuthority.from_env()


def test_remote_supervisor_verifier_accepts_valid_approval():
    import threading
    from bath.authority import SupervisorApprovalClient
    from bath.supervisor import SupervisorReviewPolicy, make_server

    authority = SupervisorAuthority(SECRET)
    item = proposal()
    approval = authority.issue(item, reviewer_id="supervisor-b", now=NOW)
    server = make_server(authority, port=0, review_policy=SupervisorReviewPolicy(agent_tokens={"trader-a": "agent-token-at-least-32-bytes-long"}))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = SupervisorApprovalClient(
            f"http://127.0.0.1:{server.server_address[1]}"
        )
        assert client.verify(approval, item) == Decimal("1")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_remote_supervisor_verifier_rejects_tampered_approval():
    import threading
    from bath.authority import SupervisorApprovalClient
    from bath.supervisor import SupervisorReviewPolicy, make_server

    authority = SupervisorAuthority(SECRET)
    item = proposal()
    approval = authority.issue(item, reviewer_id="supervisor-b", now=NOW)
    approval = replace(approval, signature="f" * 64)
    policy = SupervisorReviewPolicy(agent_tokens={"trader-a": "agent-token-at-least-32-bytes-long"})
    server = make_server(authority, port=0, review_policy=policy)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = SupervisorApprovalClient(
            f"http://127.0.0.1:{server.server_address[1]}"
        )
        with pytest.raises(SupervisorApprovalError, match="signature"):
            client.verify(approval, item)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_supervisor_verifier_requires_loopback_bind():
    from bath.supervisor import make_server
    with pytest.raises(ValueError, match="loopback"):
        make_server(SupervisorAuthority(SECRET), host="0.0.0.0")


def test_supervisor_verifier_unavailable_fails_closed():
    from bath.authority import SupervisorApprovalClient
    authority = SupervisorAuthority(SECRET)
    item = proposal()
    approval = authority.issue(item, reviewer_id="supervisor-b", now=NOW)
    client = SupervisorApprovalClient("http://127.0.0.1:1", timeout_seconds=0.2)
    with pytest.raises(SupervisorUnavailableError, match="unavailable"):
        client.verify(approval, item)


def test_remote_supervisor_reviews_authenticated_proposal_and_issues_signed_approval():
    import threading
    from bath.authority import SupervisorApprovalClient
    from bath.supervisor import SupervisorReviewPolicy, make_server

    authority = SupervisorAuthority(SECRET)
    token = "agent-token-at-least-32-bytes-long"
    policy = SupervisorReviewPolicy(
        agent_tokens={"trader-a": token},
        allowed_symbols={"EURUSD"},
        risk_scale="0.5",
    )
    server = make_server(authority, port=0, review_policy=policy)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = SupervisorApprovalClient(
            f"http://127.0.0.1:{server.server_address[1]}"
        )
        item = replace(proposal(), created_at=datetime.now(timezone.utc))
        approval = client.request_approval(item, agent_token=token)
        assert approval.reviewer_id == "supervisor-local"
        assert authority.verify(approval, item) == Decimal("0.5")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_remote_supervisor_rejects_unknown_agent_token():
    import threading
    from bath.authority import SupervisorApprovalClient
    from bath.supervisor import SupervisorReviewPolicy, make_server

    policy = SupervisorReviewPolicy(
        agent_tokens={"trader-a": "agent-token-at-least-32-bytes-long"}
    )
    server = make_server(SupervisorAuthority(SECRET), port=0, review_policy=policy)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = SupervisorApprovalClient(
            f"http://127.0.0.1:{server.server_address[1]}"
        )
        with pytest.raises(SupervisorApprovalError, match="authentication failed"):
            client.request_approval(proposal(), agent_token="wrong-token-at-least-32-bytes-long")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_supervisor_policy_rejects_stale_and_unlisted_proposals():
    from bath.supervisor import SupervisorReviewPolicy
    policy = SupervisorReviewPolicy(
        agent_tokens={"trader-a": "agent-token-at-least-32-bytes-long"},
        allowed_symbols={"EURUSD"},
        max_proposal_age_seconds=5,
    )
    with pytest.raises(SupervisorApprovalError, match="stale"):
        policy.review(
            replace(proposal(), created_at=NOW - timedelta(seconds=10)), now=NOW
        )
    with pytest.raises(SupervisorApprovalError, match="allowlist"):
        policy.review(replace(proposal(), symbol="USDJPY"), now=NOW)


def test_supervisor_policy_rejects_missing_or_short_agent_credentials():
    from bath.supervisor import SupervisorReviewPolicy
    with pytest.raises(ValueError, match="at least one"):
        SupervisorReviewPolicy(agent_tokens={})
    with pytest.raises(ValueError, match="32 bytes"):
        SupervisorReviewPolicy(agent_tokens={"trader-a": "short"})


def test_remote_supervisor_url_requires_https():
    from bath.authority import SupervisorApprovalClient
    with pytest.raises(ValueError, match="require HTTPS"):
        SupervisorApprovalClient("http://supervisor.example:8765")
    assert SupervisorApprovalClient("https://supervisor.example:8765")


def test_supervisor_policy_scales_probation_and_blocks_quarantined_agent(tmp_path):
    from bath.governance import AgentState, SupervisorGovernance
    from bath.ledger import EventLedger
    from bath.supervisor import SupervisorReviewPolicy

    governance = SupervisorGovernance(
        EventLedger(str(tmp_path / "governance.sqlite3"))
    )
    policy = SupervisorReviewPolicy(
        agent_tokens={"trader-a": "agent-token-at-least-32-bytes-long"},
        allowed_symbols={"EURUSD"},
        risk_scale="0.5",
        governance=governance,
    )
    item = proposal()
    assert governance.state("trader-a") == AgentState.ACTIVE
    assert policy.review(item, now=NOW) == "0.5"
    governance.record_outcome("trader-a", success=False, reason="bad proposal")
    assert policy.review(item, now=NOW) == "0.1"
    governance.record_outcome(
        "trader-a", success=False, critical=True, reason="critical violation"
    )
    with pytest.raises(SupervisorApprovalError, match="quarantined"):
        policy.review(item, now=NOW)


def test_broker_outcome_report_updates_persistent_agent_governance(tmp_path):
    import threading
    from bath.authority import SupervisorApprovalClient
    from bath.governance import AgentState, SupervisorGovernance
    from bath.ledger import EventLedger
    from bath.supervisor import SupervisorReviewPolicy, make_server

    broker_token = "broker-report-token-at-least-32-bytes-long"
    governance = SupervisorGovernance(
        EventLedger(str(tmp_path / "governance.sqlite3"))
    )
    policy = SupervisorReviewPolicy(
        agent_tokens={"trader-a": "agent-token-at-least-32-bytes-long"},
        governance=governance,
    )
    server = make_server(
        SupervisorAuthority(SECRET), port=0, review_policy=policy,
        broker_token=broker_token,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = SupervisorApprovalClient(
            f"http://127.0.0.1:{server.server_address[1]}",
            broker_token=broker_token,
        )
        assert client.report_outcome(
            "trader-a", success=False, reason="invalid policy proposal"
        ) == AgentState.PROBATION.value
        assert client.report_outcome(
            "trader-a", success=False, critical=True, reason="critical violation"
        ) == AgentState.QUARANTINED.value
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_outcome_report_requires_broker_token():
    from bath.authority import SupervisorApprovalClient
    client = SupervisorApprovalClient("http://127.0.0.1:8765")
    with pytest.raises(SupervisorApprovalError, match="token is not configured"):
        client.report_outcome("trader-a", success=True)


def test_authenticated_stale_proposals_feed_quarantine_state(tmp_path):
    import threading
    from bath.authority import SupervisorApprovalClient
    from bath.governance import AgentState, SupervisorGovernance
    from bath.ledger import EventLedger
    from bath.supervisor import SupervisorReviewPolicy, make_server

    token = "agent-token-at-least-32-bytes-long"
    governance = SupervisorGovernance(
        EventLedger(str(tmp_path / "governance.sqlite3"))
    )
    policy = SupervisorReviewPolicy(
        agent_tokens={"trader-a": token}, governance=governance,
        max_proposal_age_seconds=5,
    )
    server = make_server(SupervisorAuthority(SECRET), port=0, review_policy=policy)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = SupervisorApprovalClient(
            f"http://127.0.0.1:{server.server_address[1]}"
        )
        stale = replace(proposal(), created_at=NOW - timedelta(seconds=20))
        with pytest.raises(SupervisorApprovalError, match="stale"):
            client.request_approval(stale, agent_token=token)
        assert governance.state("trader-a") == AgentState.PROBATION
        with pytest.raises(SupervisorApprovalError, match="stale"):
            client.request_approval(stale, agent_token=token)
        assert governance.state("trader-a") == AgentState.QUARANTINED
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

from datetime import datetime, timedelta, timezone

import pytest

from bath.account_guard import PaperAccountRiskGuard
from bath.authority import SupervisorApprovalError
from bath.ledger import EventLedger
from bath.models import Side, TradeProposal

NOW = datetime.now(timezone.utc)


def proposal(quantity=0.1):
    return TradeProposal(
        "guard-1", "trader-a", "EURUSD", Side.BUY,
        1.1001, 1.0990, quantity, NOW,
    )


def initialized_ledger(tmp_path, *, equity="10000", mark_age=0,
                       open_position=False, open_risk="0", mark_ids=None):
    ledger = EventLedger(str(tmp_path / "paper.sqlite3"))
    ledger.append("paper.account_initialized", {
        "account_currency": "USD",
        "initial_equity": equity,
        "day_key": NOW.date().isoformat(),
        "created_at": NOW.isoformat(),
    })
    marks = []
    if open_position:
        position_id = "position-1"
        ledger.append("paper.position_opened", {
            "position_id": position_id,
            "proposal_id": "old-proposal",
            "agent_id": "trader-a",
            "risk_amount": open_risk,
            "balance_after": equity,
        })
        marks = [{"position_id": value} for value in (mark_ids or [position_id])]
    ledger.append("paper.account_marked", {
        "balance": equity,
        "equity": equity,
        "unrealized_pnl": "0",
        "open_risk_amount": open_risk if open_position else "0",
        "open_risk_fraction": "0",
        "daily_loss_fraction": "0",
        "drawdown_fraction": "0",
        "high_watermark": equity,
        "day_start_equity": equity,
        "day_key": NOW.date().isoformat(),
        "timestamp": (NOW - timedelta(seconds=mark_age)).isoformat(),
        "marks": marks,
    })
    return ledger


def guard(ledger, **kwargs):
    return PaperAccountRiskGuard(ledger, **kwargs)


def test_supervisor_account_guard_accepts_within_limits(tmp_path):
    g = guard(initialized_ledger(tmp_path))
    view = g.review(proposal(), risk_scale="0.5", now=NOW)
    assert view.equity == 10000
    assert view.open_positions == 0


def test_supervisor_account_guard_rejects_excessive_per_trade_risk(tmp_path):
    g = guard(initialized_ledger(tmp_path))
    with pytest.raises(SupervisorApprovalError, match="per-trade risk"):
        g.review(proposal(quantity=1.0), risk_scale="1", now=NOW)


def test_supervisor_account_guard_rejects_excessive_aggregate_open_risk(tmp_path):
    ledger = initialized_ledger(
        tmp_path, open_position=True, open_risk="90"
    )
    g = guard(ledger)
    with pytest.raises(SupervisorApprovalError, match="aggregate open-risk"):
        g.review(proposal(quantity=0.2), risk_scale="0.5", now=NOW)


def test_supervisor_account_guard_requires_fresh_complete_open_position_mark(tmp_path):
    stale = guard(initialized_ledger(
        tmp_path, open_position=True, open_risk="90", mark_age=60
    ))
    with pytest.raises(SupervisorApprovalError, match="stale"):
        stale.snapshot(now=NOW)


def test_supervisor_account_guard_rejects_incomplete_position_mark(tmp_path):
    ledger = initialized_ledger(
        tmp_path, open_position=True, open_risk="90", mark_ids=["different-position"]
    )
    with pytest.raises(SupervisorApprovalError, match="does not cover"):
        guard(ledger).snapshot(now=NOW)


def test_supervisor_account_guard_blocks_latched_circuit_breaker(tmp_path):
    ledger = initialized_ledger(tmp_path)
    ledger.append("paper.trading_halted", {"reason": "max_drawdown"})
    with pytest.raises(SupervisorApprovalError, match="circuit breaker"):
        guard(ledger).snapshot(now=NOW)


def test_supervisor_account_guard_requires_initialized_ledger(tmp_path):
    ledger = EventLedger(str(tmp_path / "empty.sqlite3"))
    with pytest.raises(SupervisorApprovalError, match="not initialized"):
        guard(ledger).snapshot(now=NOW)


def test_supervisor_account_guard_uses_realized_daily_loss_after_close(tmp_path):
    ledger = EventLedger(str(tmp_path / "loss.sqlite3"))
    ledger.append("paper.account_initialized", {
        "account_currency": "USD",
        "initial_equity": "10000",
        "day_key": NOW.date().isoformat(),
        "created_at": NOW.isoformat(),
    })
    ledger.append("paper.position_closed", {
        "position_id": "position-1",
        "proposal_id": "proposal-1",
        "balance_after": "9890",
    })
    with pytest.raises(SupervisorApprovalError, match="daily-loss"):
        guard(ledger, daily_loss_limit="0.01").snapshot(now=NOW)


def test_supervisor_policy_uses_independent_account_risk_guard(tmp_path):
    from bath.supervisor import SupervisorReviewPolicy
    account_guard = guard(initialized_ledger(tmp_path))
    policy = SupervisorReviewPolicy(
        agent_tokens={"trader-a": "agent-token-at-least-32-bytes-long"},
        allowed_symbols={"EURUSD"},
        risk_scale="0.5",
        account_guard=account_guard,
    )
    assert policy.review(proposal(), now=NOW) == "0.5"


def test_supervisor_guard_includes_spread_slippage_and_commission_buffer(tmp_path):
    g = guard(initialized_ledger(tmp_path))
    # Raw stop distance is below 0.25% risk; conservative execution-cost buffers push it above.
    with pytest.raises(SupervisorApprovalError, match="per-trade risk"):
        g.review(proposal(quantity=0.18), risk_scale="1", now=NOW)


def test_global_account_state_block_does_not_penalize_agent(tmp_path):
    import threading
    from dataclasses import replace
    from bath.authority import SupervisorAuthority, SupervisorApprovalClient
    from bath.governance import AgentState, SupervisorGovernance
    from bath.supervisor import SupervisorReviewPolicy, make_server

    current = datetime.now(timezone.utc)
    ledger = initialized_ledger(tmp_path)
    ledger.append("paper.trading_halted", {"reason": "max_drawdown"})
    governance = SupervisorGovernance(
        EventLedger(str(tmp_path / "governance.sqlite3"))
    )
    token = "agent-token-at-least-32-bytes-long"
    policy = SupervisorReviewPolicy(
        agent_tokens={"trader-a": token},
        governance=governance,
        account_guard=guard(ledger),
        max_proposal_age_seconds=60,
    )
    server = make_server(SupervisorAuthority("test-supervisor-secret-at-least-32-bytes-long"),
                         port=0, review_policy=policy)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = SupervisorApprovalClient(
            f"http://127.0.0.1:{server.server_address[1]}"
        )
        with pytest.raises(SupervisorApprovalError, match="circuit breaker"):
            client.request_approval(replace(proposal(), created_at=current), agent_token=token)
        assert governance.state("trader-a") == AgentState.ACTIVE
        assert governance.history("trader-a") == ()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_supervisor_account_guard_rejects_malformed_drawdown_baselines(tmp_path):
    ledger = EventLedger(str(tmp_path / "bad-baseline.sqlite3"))
    ledger.append("paper.account_initialized", {
        "account_currency": "USD",
        "initial_equity": "10000",
        "day_key": NOW.date().isoformat(),
        "created_at": NOW.isoformat(),
    })
    ledger.append("paper.account_marked", {
        "balance": "10000",
        "equity": "10000",
        "high_watermark": "NaN",
        "day_start_equity": "0",
        "day_key": NOW.date().isoformat(),
        "timestamp": NOW.isoformat(),
        "marks": [],
    })
    with pytest.raises(SupervisorApprovalError, match="baseline metrics"):
        guard(ledger).snapshot(now=NOW)


def test_supervisor_account_guard_rejects_non_usd_until_conversion_is_supported(tmp_path):
    with pytest.raises(ValueError, match="USD accounts only"):
        PaperAccountRiskGuard(
            initialized_ledger(tmp_path), account_currency="SGD"
        )

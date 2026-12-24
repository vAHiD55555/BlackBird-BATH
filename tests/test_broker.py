from datetime import datetime, timezone
from decimal import Decimal

import pytest

from bath.authority import SupervisorAuthority
from bath.broker import PaperBroker, PaperExecutionRejected
from bath.config import Settings
from bath.forex import AccountSpec
from bath.ledger import EventLedger
from bath.marketdata import MarketMidSnapshot
from bath.models import MarketSnapshot, Side, TradeProposal

NOW = datetime.now(timezone.utc)
SECRET = "test-supervisor-secret-at-least-32-bytes-long"


def quote(bid=1.0999, ask=1.1001, timestamp=NOW):
    return MarketSnapshot("EURUSD", bid, ask, timestamp, "biquote:feed")


def mid(value="1.1000", timestamp=NOW):
    return MarketMidSnapshot("EURUSD", Decimal(value), timestamp, "twelvedata:mid_1min")


def proposal(proposal_id="p1", quantity=0.10):
    return TradeProposal(
        proposal_id, "trader-a", "EURUSD", Side.BUY,
        1.1001, 1.0990, quantity, NOW,
    )


def instrument():
    from bath.forex import InstrumentSpec
    return InstrumentSpec(
        "EURUSD", "EUR", "USD", Decimal("100000"), Decimal("0.0001"),
        Decimal("0.00001"), Decimal("0.01"), Decimal("0.01"),
    )


class FakePrimaryProvider:
    def __init__(self, current=None):
        self.current = current or quote()

    def get_snapshot(self, symbol, *, now=None):
        assert symbol == "EURUSD"
        return self.current

    def get_conversion(self, from_currency, to_currency, *, now=None):
        raise AssertionError("EURUSD in USD account needs no conversion")


class FakeSecondaryProvider:
    def __init__(self, current=None):
        self.current = current or mid()

    def get_mid(self, symbol, *, now=None):
        assert symbol == "EURUSD"
        return self.current


def broker(tmp_path, initial_equity=10000, ledger=None,
           primary=None, secondary=None, settings=None, authority=None):
    event_ledger = ledger or EventLedger(str(tmp_path / "paper.sqlite3"))
    settings = settings or Settings(initial_equity=float(initial_equity))
    primary_provider = primary or FakePrimaryProvider()
    secondary_provider = secondary or FakeSecondaryProvider()
    supervisor = authority or SupervisorAuthority(SECRET)
    return PaperBroker(
        ledger=event_ledger, settings=settings, account=AccountSpec("USD"),
        commission_per_lot_round_turn_account="7",
        slippage_pips_per_side="0.5",
        primary_provider=primary_provider,
        secondary_provider=secondary_provider,
        supervisor_authority=supervisor,
    )


def approve(instance, item, risk_scale="1"):
    return instance.supervisor_authority.issue(
        item, reviewer_id="supervisor-b", risk_scale=risk_scale, now=NOW,
    )


def open_one(instance, item=None, risk_scale="1"):
    item = item or proposal()
    return instance.open_position(
        proposal=item, instrument=instrument(),
        approval=approve(instance, item, risk_scale), now=NOW,
    )


def test_open_position_uses_signed_policy_approval_and_persists_fill(tmp_path):
    instance = broker(tmp_path)
    position = open_one(instance)
    assert position.entry_price == Decimal("1.10015")
    assert position.entry_commission == Decimal("0.35")
    assert position.risk_amount > 0
    assert instance.balance == Decimal("9999.65")
    assert position.position_id in instance.positions
    assert instance.ledger.verify_integrity()
    events = instance.ledger.read_all()
    assert any(e["event_type"] == "paper.position_opened" for e in events)
    assert any(e["event_type"] == "paper.supervisor_approval_consumed" for e in events)


def test_missing_supervisor_approval_is_audited_and_blocks_entry(tmp_path):
    instance = broker(tmp_path)
    with pytest.raises(PaperExecutionRejected, match="supervisor approval is required"):
        instance.open_position(
            proposal=proposal(), instrument=instrument(), now=NOW,
        )
    assert not instance.positions
    assert instance.ledger.read_all()[-1]["event_type"] == "paper.proposal_rejected"


def test_invalid_supervisor_signature_blocks_entry(tmp_path):
    instance = broker(tmp_path)
    item = proposal()
    invalid = SupervisorAuthority("different-secret-which-is-also-long-enough").issue(
        item, reviewer_id="supervisor-b", now=NOW,
    )
    with pytest.raises(PaperExecutionRejected, match="approval invalid"):
        instance.open_position(
            proposal=item, instrument=instrument(), approval=invalid, now=NOW,
        )
    assert not instance.positions


def test_supervisor_risk_scale_reduces_actual_position_size(tmp_path):
    instance = broker(tmp_path)
    position = open_one(instance, proposal(), risk_scale="0.5")
    assert position.lots == Decimal("0.05")
    assert position.entry_commission == Decimal("0.175")
    opened = [e for e in instance.ledger.read_all()
              if e["event_type"] == "paper.position_opened"][-1]
    assert opened["payload"]["approval_risk_scale"] == "0.5"
    assert opened["payload"]["approved_quantity"] == "0.05"


def test_duplicate_proposal_id_is_rejected(tmp_path):
    instance = broker(tmp_path)
    open_one(instance)
    item = proposal()
    with pytest.raises(PaperExecutionRejected, match="already consumed"):
        instance.open_position(
            proposal=item, instrument=instrument(),
            approval=approve(instance, item), now=NOW,
        )


def test_mark_to_market_calculates_equity_and_open_risk(tmp_path):
    instance = broker(tmp_path)
    position = open_one(instance)
    instance.primary_provider.current = quote(1.0998, 1.1000)
    metrics = instance.mark_to_market(now=NOW)
    assert metrics.balance == Decimal("9999.65")
    assert metrics.unrealized_pnl == Decimal("-4.35")
    assert metrics.equity == Decimal("9995.30")
    assert metrics.open_risk_amount == position.risk_amount
    assert metrics.open_risk_fraction > 0


def test_close_position_records_net_pnl_and_replays_balance(tmp_path):
    instance = broker(tmp_path)
    position = open_one(instance)
    instance.primary_provider.current = quote(1.1010, 1.1012)
    result = instance.close_position(position_id=position.position_id, now=NOW)
    assert result.pnl_quote == Decimal("8.00000")
    assert result.entry_commission == Decimal("0.35")
    assert result.exit_commission == Decimal("0.35")
    assert result.net_trade_pnl == Decimal("7.30000")
    assert result.balance_after == Decimal("10007.30000")
    assert not instance.positions

    restored = broker(
        tmp_path, ledger=instance.ledger,
        primary=instance.primary_provider, secondary=instance.secondary_provider,
        authority=instance.supervisor_authority,
    )
    assert restored.balance == result.balance_after
    assert not restored.positions
    assert "p1" in restored.used_proposal_ids


def test_stop_monitor_closes_gap_through_position(tmp_path):
    instance = broker(tmp_path)
    position = open_one(instance)
    instance.primary_provider.current = quote(1.0980, 1.0982)
    results = instance.check_stops(now=NOW)
    assert len(results) == 1
    assert results[0].fill.price == Decimal("1.09795")
    assert results[0].fill.reason == "stop_loss"
    assert position.position_id not in instance.positions


def test_restart_automatically_marks_positions_before_second_entry(tmp_path):
    instance = broker(tmp_path)
    open_one(instance, proposal("p1"))
    restored = broker(
        tmp_path, ledger=instance.ledger,
        primary=instance.primary_provider, secondary=instance.secondary_provider,
        authority=instance.supervisor_authority,
    )
    second = open_one(restored, proposal("p2"))
    assert second.position_id in restored.positions
    assert len(restored.positions) == 2


def test_ledger_account_currency_mismatch_fails_closed(tmp_path):
    instance = broker(tmp_path)
    with pytest.raises(PaperExecutionRejected, match="currency mismatch"):
        PaperBroker(
            ledger=instance.ledger, settings=instance.settings,
            account=AccountSpec("EUR"),
            primary_provider=instance.primary_provider,
            secondary_provider=instance.secondary_provider,
            supervisor_authority=instance.supervisor_authority,
        )


def test_non_positive_equity_is_rejected_by_metrics(tmp_path):
    instance = broker(tmp_path)
    instance._balance = Decimal("-1")
    with pytest.raises(PaperExecutionRejected, match="non-positive"):
        instance.mark_to_market(now=NOW)


def test_broker_public_state_views_are_read_only(tmp_path):
    instance = broker(tmp_path)
    position = open_one(instance)
    exposed = instance.positions
    exposed.clear()
    assert position.position_id in instance.positions
    with pytest.raises(AttributeError):
        instance.balance = Decimal("1")


def test_missing_secondary_source_is_audited_and_blocks_entry(tmp_path, monkeypatch):
    instance = broker(tmp_path)
    instance.secondary_provider = None
    monkeypatch.delenv("BATH_TWELVE_DATA_API_KEY", raising=False)
    item = proposal()
    with pytest.raises(PaperExecutionRejected, match="independent market data unavailable"):
        instance.open_position(
            proposal=item, instrument=instrument(),
            approval=approve(instance, item), now=NOW,
        )
    rejected = instance.ledger.read_all()[-1]
    assert rejected["event_type"] == "paper.proposal_rejected"
    assert not instance.positions


def test_consumed_supervisor_approval_cannot_be_replayed(tmp_path, monkeypatch):
    instance = broker(tmp_path)
    instance.secondary_provider = None
    monkeypatch.delenv("BATH_TWELVE_DATA_API_KEY", raising=False)
    item = proposal()
    token = approve(instance, item)
    with pytest.raises(PaperExecutionRejected, match="independent market data unavailable"):
        instance.open_position(
            proposal=item, instrument=instrument(), approval=token, now=NOW,
        )
    restored = broker(
        tmp_path, ledger=instance.ledger, primary=instance.primary_provider,
        secondary=FakeSecondaryProvider(), authority=instance.supervisor_authority,
    )
    with pytest.raises(PaperExecutionRejected, match="approval replay"):
        restored.open_position(
            proposal=item, instrument=instrument(), approval=token, now=NOW,
        )


def test_daily_loss_circuit_breaker_is_latched_and_persisted(tmp_path):
    settings = Settings(initial_equity=10000, daily_loss_limit=0.0001)
    instance = broker(tmp_path, settings=settings)
    position = open_one(instance, proposal("p1"))
    instance.primary_provider.current = quote(1.0990, 1.0992)
    instance.close_position(position_id=position.position_id, now=NOW)
    assert instance.trading_halted
    metrics = instance.mark_to_market(now=NOW)
    assert metrics.daily_loss_fraction >= Decimal("0.0001")
    assert instance.trading_halted

    with pytest.raises(PaperExecutionRejected, match="circuit breaker"):
        instance.open_position(
            proposal=proposal("p2"), instrument=instrument(), now=NOW,
        )
    restored = broker(
        tmp_path, ledger=instance.ledger, primary=instance.primary_provider,
        secondary=instance.secondary_provider, settings=settings,
        authority=instance.supervisor_authority,
    )
    assert restored.trading_halted


def test_broker_default_verifier_does_not_load_signing_secret(tmp_path, monkeypatch):
    from bath.authority import SupervisorApprovalClient
    monkeypatch.setenv("BATH_SUPERVISOR_URL", "http://127.0.0.1:8765")
    monkeypatch.delenv("BATH_SUPERVISOR_HMAC_KEY", raising=False)
    instance = PaperBroker(
        ledger=EventLedger(str(tmp_path / "remote.sqlite3")),
        settings=Settings(),
        account=AccountSpec("USD"),
        primary_provider=FakePrimaryProvider(),
        secondary_provider=FakeSecondaryProvider(),
    )
    assert isinstance(instance._authority(), SupervisorApprovalClient)


def test_broker_entry_uses_separate_supervisor_process_end_to_end(tmp_path):
    import threading
    from dataclasses import replace
    from bath.authority import SupervisorApprovalClient
    from bath.supervisor import SupervisorReviewPolicy, make_server

    token = "agent-token-at-least-32-bytes-long"
    server = make_server(
        SupervisorAuthority(SECRET),
        port=0,
        review_policy=SupervisorReviewPolicy(
            agent_tokens={"trader-a": token},
            allowed_symbols={"EURUSD"},
            risk_scale="0.5",
            max_proposal_age_seconds=60,
        ),
    )
    current = datetime.now(timezone.utc)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = SupervisorApprovalClient(
            f"http://127.0.0.1:{server.server_address[1]}"
        )
        instance = PaperBroker(
            ledger=EventLedger(str(tmp_path / "remote-supervisor.sqlite3")),
            settings=Settings(),
            account=AccountSpec("USD"),
            commission_per_lot_round_turn_account="7",
            slippage_pips_per_side="0.5",
            primary_provider=FakePrimaryProvider(quote(timestamp=current)),
            secondary_provider=FakeSecondaryProvider(mid(timestamp=current)),
            supervisor_authority=client,
        )
        item = replace(proposal("remote-approval"), created_at=current)
        approval = client.request_approval(item, agent_token=token)
        position = instance.open_position(
            proposal=item, instrument=instrument(), approval=approval, now=current,
        )
        assert position.lots == Decimal("0.05")
        assert instance.ledger.verify_integrity()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_broker_reports_closed_trade_to_persistent_supervisor_governance(tmp_path):
    import threading
    from dataclasses import replace
    from bath.authority import SupervisorApprovalClient
    from bath.governance import AgentState, SupervisorGovernance
    from bath.supervisor import SupervisorReviewPolicy, make_server

    current = datetime.now(timezone.utc)
    agent_token = "agent-token-at-least-32-bytes-long"
    broker_token = "broker-report-token-at-least-32-bytes-long"
    governance = SupervisorGovernance(
        EventLedger(str(tmp_path / "governance.sqlite3"))
    )
    policy = SupervisorReviewPolicy(
        agent_tokens={"trader-a": agent_token},
        allowed_symbols={"EURUSD"},
        governance=governance,
        max_proposal_age_seconds=60,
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
        instance = PaperBroker(
            ledger=EventLedger(str(tmp_path / "paper.sqlite3")),
            settings=Settings(),
            account=AccountSpec("USD"),
            commission_per_lot_round_turn_account="7",
            slippage_pips_per_side="0.5",
            primary_provider=FakePrimaryProvider(quote(timestamp=current)),
            secondary_provider=FakeSecondaryProvider(mid(timestamp=current)),
            supervisor_authority=client,
        )
        item = replace(proposal("governance-close"), created_at=current)
        approval = client.request_approval(item, agent_token=agent_token)
        position = instance.open_position(
            proposal=item, instrument=instrument(), approval=approval, now=current,
        )
        instance.primary_provider.current = quote(1.1010, 1.1012, timestamp=current)
        instance.close_position(position_id=position.position_id, now=current)
        assert governance.history("trader-a") == (True,)
        assert governance.state("trader-a") == AgentState.ACTIVE
        assert any(
            event["event_type"] == "paper.supervisor_outcome_reported"
            for event in instance.ledger.read_all()
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_paper_broker_uses_configured_cost_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("BATH_PAPER_COMMISSION_PER_LOT_ROUND_TURN", "8")
    monkeypatch.setenv("BATH_PAPER_SLIPPAGE_PIPS_PER_SIDE", "0.7")
    instance = PaperBroker(
        ledger=EventLedger(str(tmp_path / "cost-defaults.sqlite3")),
        settings=Settings(),
        account=AccountSpec("USD"),
        primary_provider=FakePrimaryProvider(),
        secondary_provider=FakeSecondaryProvider(),
        supervisor_authority=SupervisorAuthority(SECRET),
    )
    assert instance.commission == Decimal("8")
    assert instance.slippage == Decimal("0.7")


def test_broker_retries_pending_supervisor_outcome_without_duplicate(tmp_path):
    import threading
    from bath.authority import SupervisorApprovalClient
    from bath.governance import AgentState, SupervisorGovernance
    from bath.supervisor import SupervisorReviewPolicy, make_server

    agent_token = "agent-token-at-least-32-bytes-long"
    broker_token = "broker-report-token-at-least-32-bytes-long"
    governance = SupervisorGovernance(
        EventLedger(str(tmp_path / "governance.sqlite3"))
    )
    policy = SupervisorReviewPolicy(
        agent_tokens={"trader-a": agent_token}, governance=governance,
    )
    client = SupervisorApprovalClient(
        "http://127.0.0.1:1", timeout_seconds=0.1, broker_token=broker_token,
    )
    instance = PaperBroker(
        ledger=EventLedger(str(tmp_path / "paper.sqlite3")),
        settings=Settings(),
        account=AccountSpec("USD"),
        primary_provider=FakePrimaryProvider(),
        secondary_provider=FakeSecondaryProvider(),
        supervisor_authority=client,
    )
    instance._report_supervisor_outcome(
        "trader-a", success=False, reason="policy rejection"
    )
    pending = [
        e for e in instance.ledger.read_all()
        if e["event_type"] == "paper.supervisor_outcome_pending"
    ]
    assert len(pending) == 1

    server = make_server(
        SupervisorAuthority(SECRET), port=0, review_policy=policy,
        broker_token=broker_token,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client.base_url = f"http://127.0.0.1:{server.server_address[1]}"
        assert instance.sync_pending_supervisor_outcomes() == 1
        assert governance.history("trader-a") == (False,)
        assert governance.state("trader-a") == AgentState.PROBATION
        assert instance.sync_pending_supervisor_outcomes() == 0
        assert governance.history("trader-a") == (False,)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_supervisor_scaled_quantity_rounds_down_to_lot_step(tmp_path):
    instance = broker(tmp_path)
    position = open_one(instance, proposal(quantity=0.03), risk_scale="0.5")
    assert position.lots == Decimal("0.01")


def test_supervisor_scaled_quantity_below_minimum_is_rejected_without_agent_penalty(tmp_path):
    instance = broker(tmp_path)
    item = proposal(quantity=0.01)
    with pytest.raises(PaperExecutionRejected, match="below instrument minimum"):
        open_one(instance, item, risk_scale="0.5")
    assert instance.positions == {}
    assert instance.ledger.read_all()[-1]["payload"]["reason"] == (
        "supervisor_scaled_quantity_below_minimum_lot"
    )


def test_concurrent_entries_cannot_exceed_aggregate_open_risk(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    instance = broker(tmp_path)
    items = [proposal(f"parallel-{index}", quantity=0.20) for index in range(12)]

    def attempt(item):
        try:
            return open_one(instance, item)
        except PaperExecutionRejected:
            return None

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(attempt, items))
    opened = [item for item in results if item is not None]
    assert len(opened) <= 4
    assert len(instance.positions) == len(opened)
    assert instance.open_risk_amount <= Decimal("10000") * Decimal("0.01")


def test_supervisor_verifier_outage_does_not_report_agent_misconduct(tmp_path):
    from bath.authority import SupervisorApprovalClient

    signer = SupervisorAuthority(SECRET)
    item = proposal("supervisor-outage")
    approval = signer.issue(item, reviewer_id="supervisor-b", now=NOW)
    unavailable = SupervisorApprovalClient(
        "http://127.0.0.1:1", timeout_seconds=0.1
    )
    instance = broker(tmp_path, authority=unavailable)
    with pytest.raises(PaperExecutionRejected, match="supervisor unavailable"):
        instance.open_position(
            proposal=item, instrument=instrument(), approval=approval, now=NOW
        )
    events = instance.ledger.read_all()
    assert any(
        event["event_type"] == "paper.proposal_rejected"
        and event["payload"]["reason"] == "supervisor_unavailable"
        for event in events
    )
    assert not any(
        event["event_type"] == "paper.supervisor_outcome_pending"
        for event in events
    )


def test_supervisor_sync_recovers_outbox_gap_from_durable_source_event(tmp_path):
    from bath.broker import sync_pending_supervisor_outcomes

    ledger = EventLedger(str(tmp_path / "outbox-recovery.sqlite3"))
    source_id = ledger.append("paper.proposal_rejected", {
        "proposal_id": "recovery-proposal",
        "agent_id": "trader-a",
        "reason": "per_trade_risk_exceeded",
        "supervisor_outcome": {
            "success": False,
            "critical": False,
            "reason": "per_trade_risk_exceeded",
        },
    })

    class Reporter:
        def __init__(self):
            self.calls = []

        def report_outcome(self, agent_id, *, success, critical=False,
                           reason="", report_id=None):
            self.calls.append((agent_id, success, critical, reason, report_id))
            return "PROBATION"

    reporter = Reporter()
    assert sync_pending_supervisor_outcomes(ledger, reporter) == 1
    assert reporter.calls == [(
        "trader-a", False, False, "per_trade_risk_exceeded", source_id
    )]
    assert sync_pending_supervisor_outcomes(ledger, reporter) == 0
    assert len(reporter.calls) == 1

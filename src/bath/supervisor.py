"""Isolated local supervisor service for deterministic proposal review and verification.

The signing key and agent-token registry live only in this process. The paper
broker receives signed, short-lived approvals but never receives the signing key.
"""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import os

from .authority import (
    SupervisorApproval, SupervisorApprovalError, SupervisorAuthority,
)
from .config import load_dotenv
from .models import Side, TradeProposal
from .governance import AgentState, SupervisorGovernance
from .ledger import EventLedger
from .account_guard import PaperAccountRiskGuard, SupervisorAccountStateError


MAX_REQUEST_BYTES = 16 * 1024


def _proposal_from_payload(data: dict) -> TradeProposal:
    proposal = TradeProposal(
        proposal_id=data["proposal_id"],
        agent_id=data["agent_id"],
        symbol=data["symbol"],
        side=Side(data["side"]),
        entry=float(data["entry"]),
        stop_loss=float(data["stop_loss"]),
        quantity=float(data["quantity"]),
        created_at=datetime.fromisoformat(data["created_at"]),
        rationale=str(data.get("rationale", "")),
    )
    proposal.validate()
    return proposal


def _approval_from_payload(data: dict) -> SupervisorApproval:
    return SupervisorApproval(**data)


class SupervisorReviewPolicy:
    """Small deterministic first gate; not a strategy-performance evaluator."""

    def __init__(self, *, agent_tokens: dict[str, str],
                 allowed_symbols: set[str] | None = None,
                 max_proposal_age_seconds: int = 5,
                 risk_scale: str = "0.5",
                 reviewer_id: str = "supervisor-local",
                 governance: SupervisorGovernance | None = None,
                 account_guard: PaperAccountRiskGuard | None = None):
        from decimal import Decimal, InvalidOperation

        if not isinstance(agent_tokens, dict):
            raise ValueError("supervisor agent tokens must be a mapping")
        self.agent_tokens = dict(agent_tokens)
        if not self.agent_tokens:
            raise ValueError("at least one supervisor agent token is required")
        if any(
            not isinstance(key, str) or not key.strip()
            or not isinstance(value, str) or len(value.encode("utf-8")) < 32
            for key, value in self.agent_tokens.items()
        ):
            raise ValueError("agent IDs and tokens must be valid; tokens need 32 bytes")
        self.allowed_symbols = {
            s.strip().upper() for s in (allowed_symbols or {"EURUSD", "GBPUSD"})
            if s.strip()
        }
        if not self.allowed_symbols:
            raise ValueError("supervisor symbol allowlist cannot be empty")
        if not 1 <= max_proposal_age_seconds <= 60:
            raise ValueError("proposal age limit must be between 1 and 60 seconds")
        try:
            scale = Decimal(str(risk_scale))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValueError("invalid supervisor risk scale") from exc
        if not scale.is_finite() or not 0 < scale <= 1:
            raise ValueError("supervisor risk scale must be greater than 0 and at most 1")
        if not isinstance(reviewer_id, str) or not reviewer_id.strip():
            raise ValueError("supervisor reviewer ID is required")
        self.max_proposal_age_seconds = max_proposal_age_seconds
        self.risk_scale = str(scale)
        self.reviewer_id = reviewer_id.strip()
        self.governance = governance
        self.account_guard = account_guard
        if self.governance is not None:
            for agent_id in self.agent_tokens:
                self.governance.register_agent(agent_id)

    def authenticate(self, agent_id: str, supplied_token: str) -> bool:
        expected = self.agent_tokens.get(agent_id)
        return bool(
            expected
            and isinstance(supplied_token, str)
            and hmac.compare_digest(expected.encode(), supplied_token.encode())
        )

    def review(self, proposal: TradeProposal, *, now: datetime | None = None) -> str:
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise SupervisorApprovalError("supervisor clock must be timezone-aware")
        proposal.validate()
        if proposal.symbol.upper() not in self.allowed_symbols:
            raise SupervisorApprovalError("symbol is not in supervisor allowlist")
        scale = self.risk_scale
        if self.governance is not None:
            state = self.governance.state(proposal.agent_id)
            if state in {AgentState.QUARANTINED, AgentState.DISABLED}:
                raise SupervisorApprovalError(f"agent is {state.value.lower()}")
            if state == AgentState.PROBATION:
                from decimal import Decimal
                scale = str(min(Decimal(scale), Decimal("0.1")))
            elif state == AgentState.LIMITED:
                from decimal import Decimal
                scale = str(min(Decimal(scale), Decimal("0.25")))
        age = (current - proposal.created_at).total_seconds()
        if age < -2 or age > self.max_proposal_age_seconds:
            raise SupervisorApprovalError("proposal is future-dated or stale")
        if self.account_guard is not None:
            self.account_guard.review(proposal, risk_scale=scale, now=current)
        return scale


def policy_from_env(governance: SupervisorGovernance | None = None,
                    account_guard: PaperAccountRiskGuard | None = None) -> SupervisorReviewPolicy:
    load_dotenv(".env.supervisor")
    try:
        agent_tokens = json.loads(os.getenv("BATH_SUPERVISOR_AGENT_TOKENS", "{}"))
    except json.JSONDecodeError as exc:
        raise ValueError("BATH_SUPERVISOR_AGENT_TOKENS must be a JSON object") from exc
    if not isinstance(agent_tokens, dict):
        raise ValueError("BATH_SUPERVISOR_AGENT_TOKENS must be a JSON object")
    symbols = set(os.getenv("BATH_SUPERVISOR_ALLOWED_SYMBOLS", "EURUSD,GBPUSD").split(","))
    return SupervisorReviewPolicy(
        agent_tokens=agent_tokens,
        allowed_symbols=symbols,
        max_proposal_age_seconds=int(os.getenv("BATH_SUPERVISOR_MAX_PROPOSAL_AGE_SECONDS", "5")),
        risk_scale=os.getenv("BATH_SUPERVISOR_APPROVAL_RISK_SCALE", "0.5"),
        reviewer_id=os.getenv("BATH_SUPERVISOR_REVIEWER_ID", "supervisor-local"),
        governance=governance,
        account_guard=account_guard,
    )


def make_server(authority: SupervisorAuthority, host: str = "127.0.0.1",
                port: int = 8765,
                review_policy: SupervisorReviewPolicy | None = None,
                broker_token: str | None = None) -> ThreadingHTTPServer:
    if host not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError("supervisor service must bind to loopback only")
    if review_policy is None:
        raise ValueError("independent supervisor review policy is required")
    if broker_token is not None and len(broker_token.encode("utf-8")) < 32:
        raise ValueError("broker report token must be at least 32 bytes")

    class Handler(BaseHTTPRequestHandler):
        server_version = "BATH-Supervisor/0.2"
        sys_version = ""

        def _reply(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                raise ValueError("application/json required")
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise ValueError("invalid content length") from exc
            if length <= 0 or length > MAX_REQUEST_BYTES:
                raise ValueError("request size rejected")
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON object required")
            return data

        def do_POST(self):
            if self.path not in {"/v1/approve", "/v1/verify", "/v1/outcome"}:
                self._reply(404, {"ok": False, "error": "not found"})
                return
            try:
                data = self._read_json()
                if self.path == "/v1/outcome":
                    auth = self.headers.get("Authorization", "")
                    supplied = auth[7:] if auth.startswith("Bearer ") else ""
                    if not broker_token or not hmac.compare_digest(
                        broker_token.encode(), supplied.encode()
                    ):
                        self._reply(403, {"ok": False, "error": "broker authentication failed"})
                        return
                    if review_policy.governance is None:
                        self._reply(503, {"ok": False, "error": "governance store unavailable"})
                        return
                    state = review_policy.governance.record_outcome(
                        str(data["agent_id"]),
                        success=data["success"],
                        critical=data.get("critical", False),
                        reason=str(data.get("reason", "")),
                        report_id=data.get("report_id"),
                    )
                    self._reply(200, {"ok": True, "state": state.value})
                    return
                proposal = _proposal_from_payload(data["proposal"])
                if self.path == "/v1/approve":
                    agent_id = proposal.agent_id
                    auth = self.headers.get("Authorization", "")
                    supplied = auth[7:] if auth.startswith("Bearer ") else ""
                    if not review_policy.authenticate(agent_id, supplied):
                        self._reply(403, {"ok": False, "error": "agent authentication failed"})
                        return
                    try:
                        scale = review_policy.review(proposal)
                    except SupervisorApprovalError as exc:
                        if (review_policy.governance is not None
                                and not isinstance(exc, SupervisorAccountStateError)):
                            current_state = review_policy.governance.state(agent_id)
                            if current_state not in {AgentState.QUARANTINED, AgentState.DISABLED}:
                                review_policy.governance.record_outcome(
                                    agent_id, success=False,
                                    reason=f"supervisor review rejected: {exc}",
                                )
                        raise
                    approval = authority.issue(
                        proposal,
                        reviewer_id=review_policy.reviewer_id,
                        risk_scale=scale,
                        ttl_seconds=30,
                    )
                    self._reply(200, {
                        "ok": True,
                        "approval": {
                            "proposal_id": approval.proposal_id,
                            "agent_id": approval.agent_id,
                            "reviewer_id": approval.reviewer_id,
                            "approved": approval.approved,
                            "risk_scale": approval.risk_scale,
                            "issued_at": approval.issued_at,
                            "expires_at": approval.expires_at,
                            "nonce": approval.nonce,
                            "proposal_fingerprint": approval.proposal_fingerprint,
                            "signature": approval.signature,
                        },
                    })
                    return
                approval = _approval_from_payload(data["approval"])
                scale = authority.verify(approval, proposal)
            except (SupervisorApprovalError, ValueError, TypeError, KeyError,
                    UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._reply(403, {"ok": False, "error": str(exc)})
                return
            self._reply(200, {"ok": True, "risk_scale": str(scale)})

        def do_GET(self):
            if self.path == "/healthz":
                self._reply(200, {"status": "ok", "component": "bath-supervisor"})
                return
            self._reply(404, {"ok": False, "error": "not found"})

        def log_message(self, fmt, *args):
            return

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def serve(host: str | None = None, port: int | None = None) -> None:
    load_dotenv(".env.supervisor")
    load_dotenv(".env")
    authority = SupervisorAuthority.from_env()
    governance = SupervisorGovernance(
        EventLedger(os.getenv("BATH_SUPERVISOR_DB_PATH", "data/supervisor.sqlite3"))
    )
    account_guard = PaperAccountRiskGuard(
        EventLedger(os.getenv("BATH_PAPER_LEDGER_PATH", "data/bath.sqlite3")),
        account_currency=os.getenv("BATH_SUPERVISOR_ACCOUNT_CURRENCY", "USD"),
        contract_size=os.getenv("BATH_SUPERVISOR_CONTRACT_SIZE", "100000"),
        pip_size=os.getenv("BATH_SUPERVISOR_PIP_SIZE", "0.0001"),
        slippage_pips_per_side=os.getenv("BATH_PAPER_SLIPPAGE_PIPS_PER_SIDE", "0.5"),
        max_spread_pips=os.getenv("BATH_SUPERVISOR_MAX_SPREAD_PIPS", "2"),
        commission_per_lot_round_turn=os.getenv("BATH_PAPER_COMMISSION_PER_LOT_ROUND_TURN", "7"),
        risk_per_trade=os.getenv("BATH_SUPERVISOR_RISK_PER_TRADE", "0.0025"),
        max_open_risk=os.getenv("BATH_SUPERVISOR_MAX_OPEN_RISK", "0.01"),
        daily_loss_limit=os.getenv("BATH_SUPERVISOR_DAILY_LOSS_LIMIT", "0.01"),
        max_drawdown=os.getenv("BATH_SUPERVISOR_MAX_DRAWDOWN", "0.05"),
        max_mark_age_seconds=int(os.getenv("BATH_SUPERVISOR_MAX_MARK_AGE_SECONDS", "20")),
    )
    policy = policy_from_env(governance, account_guard)
    bind_host = host or os.getenv("BATH_SUPERVISOR_HOST", "127.0.0.1")
    bind_port = port or int(os.getenv("BATH_SUPERVISOR_PORT", "8765"))
    broker_token = os.getenv("BATH_SUPERVISOR_BROKER_TOKEN", "")
    server = make_server(authority, bind_host, bind_port, policy, broker_token or None)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

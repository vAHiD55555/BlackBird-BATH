"""Signed, expiring supervisor approvals for paper-order proposals."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import json
import os
import secrets

from .config import load_dotenv
from .models import TradeProposal


class SupervisorApprovalError(RuntimeError):
    pass


@dataclass(frozen=True)
class SupervisorApproval:
    proposal_id: str
    agent_id: str
    reviewer_id: str
    approved: bool
    risk_scale: str
    issued_at: str
    expires_at: str
    nonce: str
    proposal_fingerprint: str
    signature: str


def proposal_fingerprint(proposal: TradeProposal) -> str:
    payload = {
        "proposal_id": proposal.proposal_id,
        "agent_id": proposal.agent_id,
        "symbol": proposal.symbol.upper(),
        "side": proposal.side.value,
        "entry": str(Decimal(str(proposal.entry))),
        "stop_loss": str(Decimal(str(proposal.stop_loss))),
        "quantity": str(Decimal(str(proposal.quantity))),
        "created_at": proposal.created_at.isoformat(),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


class SupervisorAuthority:
    """HMAC verifier/issuer. Keep the key only in the supervisor/broker runtime."""

    def __init__(self, secret: str | bytes):
        self._secret = secret.encode("utf-8") if isinstance(secret, str) else bytes(secret)
        if len(self._secret) < 32:
            raise ValueError("supervisor HMAC key must be at least 32 bytes")

    @classmethod
    def from_env(cls):
        load_dotenv()
        secret = os.getenv("BATH_SUPERVISOR_HMAC_KEY", "")
        if len(secret.encode("utf-8")) < 32:
            raise SupervisorApprovalError(
                "BATH_SUPERVISOR_HMAC_KEY is missing or shorter than 32 bytes"
            )
        return cls(secret)

    @staticmethod
    def generate_secret() -> str:
        return secrets.token_urlsafe(48)

    @staticmethod
    def _canonical(fields: dict) -> bytes:
        return json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("utf-8")

    def _signature(self, fields: dict) -> str:
        return hmac.new(self._secret, self._canonical(fields), hashlib.sha256).hexdigest()

    def issue(self, proposal: TradeProposal, *, reviewer_id: str,
              approved: bool = True, risk_scale: str = "1",
              ttl_seconds: int = 30,
              now: datetime | None = None) -> SupervisorApproval:
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise SupervisorApprovalError("supervisor clock must be timezone-aware")
        try:
            proposal.validate()
        except (ValueError, TypeError) as exc:
            raise SupervisorApprovalError("proposal is invalid") from exc
        if not isinstance(approved, bool):
            raise SupervisorApprovalError("approved must be a boolean")
        reviewer = reviewer_id.strip()
        if not reviewer or reviewer == proposal.agent_id:
            raise SupervisorApprovalError("supervisor cannot approve its own proposal")
        try:
            scale = Decimal(str(risk_scale))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise SupervisorApprovalError("invalid risk scale") from exc
        if not scale.is_finite() or not 0 < scale <= 1:
            raise SupervisorApprovalError("risk scale must be greater than 0 and at most 1")
        if not 1 <= ttl_seconds <= 120:
            raise SupervisorApprovalError("approval TTL must be between 1 and 120 seconds")
        expires = current + timedelta(seconds=ttl_seconds)
        fields = {
            "proposal_id": proposal.proposal_id,
            "agent_id": proposal.agent_id,
            "reviewer_id": reviewer,
            "approved": bool(approved),
            "risk_scale": str(scale),
            "issued_at": current.isoformat(),
            "expires_at": expires.isoformat(),
            "nonce": secrets.token_urlsafe(18),
            "proposal_fingerprint": proposal_fingerprint(proposal),
        }
        return SupervisorApproval(**fields, signature=self._signature(fields))

    def verify(self, approval: SupervisorApproval, proposal: TradeProposal,
               *, now: datetime | None = None) -> Decimal:
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            raise SupervisorApprovalError("broker clock must be timezone-aware")
        try:
            proposal.validate()
            if not isinstance(approval, SupervisorApproval):
                raise TypeError("approval must be SupervisorApproval")
            if not isinstance(approval.reviewer_id, str) or not approval.reviewer_id.strip():
                raise TypeError("reviewer_id must be non-empty text")
            if not isinstance(approval.signature, str) or not isinstance(approval.nonce, str):
                raise TypeError("signature and nonce must be text")
        except (ValueError, TypeError) as exc:
            raise SupervisorApprovalError("approval or proposal is malformed") from exc
        fields = {
            "proposal_id": approval.proposal_id,
            "agent_id": approval.agent_id,
            "reviewer_id": approval.reviewer_id,
            "approved": approval.approved,
            "risk_scale": approval.risk_scale,
            "issued_at": approval.issued_at,
            "expires_at": approval.expires_at,
            "nonce": approval.nonce,
            "proposal_fingerprint": approval.proposal_fingerprint,
        }
        expected = self._signature(fields)
        if not hmac.compare_digest(expected, approval.signature):
            raise SupervisorApprovalError("invalid supervisor approval signature")
        if not approval.approved:
            raise SupervisorApprovalError("supervisor rejected proposal")
        if approval.proposal_id != proposal.proposal_id or approval.agent_id != proposal.agent_id:
            raise SupervisorApprovalError("approval identity does not match proposal")
        if approval.reviewer_id.strip() == proposal.agent_id:
            raise SupervisorApprovalError("self-approval is forbidden")
        if approval.proposal_fingerprint != proposal_fingerprint(proposal):
            raise SupervisorApprovalError("proposal changed after supervisor approval")
        try:
            issued = datetime.fromisoformat(approval.issued_at)
            expires = datetime.fromisoformat(approval.expires_at)
            scale = Decimal(approval.risk_scale)
        except (ValueError, InvalidOperation) as exc:
            raise SupervisorApprovalError("approval fields are malformed") from exc
        if issued.tzinfo is None or expires.tzinfo is None:
            raise SupervisorApprovalError("approval timestamps must be timezone-aware")
        if issued > current + timedelta(seconds=5) or expires <= current:
            raise SupervisorApprovalError("supervisor approval is expired or future-dated")
        if expires <= issued or (expires - issued).total_seconds() > 120:
            raise SupervisorApprovalError("approval validity window is invalid")
        if not scale.is_finite() or not 0 < scale <= 1:
            raise SupervisorApprovalError("approval risk scale is invalid")
        if not approval.nonce:
            raise SupervisorApprovalError("approval nonce is missing")
        return scale

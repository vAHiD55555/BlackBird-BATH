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


class SupervisorUnavailableError(SupervisorApprovalError):
    """Transport/server outage; not evidence of agent misconduct."""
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
    """HMAC signer/verifier. Load the key only in the isolated supervisor process."""

    def __init__(self, secret: str | bytes):
        self._secret = secret.encode("utf-8") if isinstance(secret, str) else bytes(secret)
        if len(self._secret) < 32:
            raise ValueError("supervisor HMAC key must be at least 32 bytes")

    @classmethod
    def from_env(cls):
        load_dotenv(".env.supervisor")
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


class SupervisorApprovalClient:
    """Broker-side verifier client. It never loads or stores the HMAC signing key."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 2.0,
                 broker_token: str | None = None):
        from urllib.parse import urlparse
        parsed = urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("supervisor URL must be an absolute HTTP(S) URL")
        if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "::1", "localhost"}:
            raise ValueError("non-loopback supervisor URLs require HTTPS")
        if not 0.1 <= timeout_seconds <= 10:
            raise ValueError("supervisor timeout must be between 0.1 and 10 seconds")
        if broker_token is not None and len(broker_token.encode("utf-8")) < 32:
            raise ValueError("broker token must be at least 32 bytes")
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.broker_token = broker_token

    @classmethod
    def from_env(cls):
        load_dotenv()
        url = os.getenv("BATH_SUPERVISOR_URL", "http://127.0.0.1:8765")
        timeout = float(os.getenv("BATH_SUPERVISOR_TIMEOUT_SECONDS", "2"))
        return cls(
            url, timeout_seconds=timeout,
            broker_token=os.getenv("BATH_SUPERVISOR_BROKER_TOKEN") or None,
        )

    def verify(self, approval: SupervisorApproval, proposal: TradeProposal,
               *, now: datetime | None = None) -> Decimal:
        from urllib.error import HTTPError, URLError
        from urllib.request import Request, urlopen

        if now is not None and now.tzinfo is None:
            raise SupervisorApprovalError("broker clock must be timezone-aware")
        payload = {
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
            "proposal": {
                "proposal_id": proposal.proposal_id,
                "agent_id": proposal.agent_id,
                "symbol": proposal.symbol,
                "side": proposal.side.value,
                "entry": proposal.entry,
                "stop_loss": proposal.stop_loss,
                "quantity": proposal.quantity,
                "created_at": proposal.created_at.isoformat(),
                "rationale": proposal.rationale,
            },
        }
        request = Request(
            self.base_url + "/v1/verify",
            data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                result = json.loads(response.read(8193).decode("utf-8"))
        except HTTPError as exc:
            if exc.code >= 500 or exc.code == 429:
                raise SupervisorUnavailableError(
                    f"independent supervisor unavailable: HTTP {exc.code}"
                ) from exc
            try:
                result = json.loads(exc.read(8193).decode("utf-8"))
                reason = result.get("error", "approval rejected")
            except Exception:
                reason = "supervisor rejected approval"
            raise SupervisorApprovalError(str(reason)) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise SupervisorUnavailableError(
                f"independent supervisor unavailable: {exc}"
            ) from exc
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise SupervisorApprovalError("supervisor returned an invalid response")
        try:
            scale = Decimal(str(result["risk_scale"]))
        except (KeyError, InvalidOperation, ValueError, TypeError) as exc:
            raise SupervisorApprovalError("supervisor response has invalid risk scale") from exc
        if not scale.is_finite() or not 0 < scale <= 1:
            raise SupervisorApprovalError("supervisor response risk scale is out of range")
        return scale


    def request_approval(self, proposal: TradeProposal, *, agent_token: str) -> SupervisorApproval:
        """Ask the isolated supervisor to review and sign a proposal."""
        from urllib.error import HTTPError, URLError
        from urllib.request import Request, urlopen

        proposal.validate()
        if not isinstance(agent_token, str) or len(agent_token.encode("utf-8")) < 32:
            raise SupervisorApprovalError("agent token must be at least 32 bytes")
        payload = {
            "proposal": {
                "proposal_id": proposal.proposal_id,
                "agent_id": proposal.agent_id,
                "symbol": proposal.symbol,
                "side": proposal.side.value,
                "entry": proposal.entry,
                "stop_loss": proposal.stop_loss,
                "quantity": proposal.quantity,
                "created_at": proposal.created_at.isoformat(),
                "rationale": proposal.rationale,
            }
        }
        request = Request(
            self.base_url + "/v1/approve",
            data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": "Bearer " + agent_token,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                result = json.loads(response.read(8193).decode("utf-8"))
        except HTTPError as exc:
            try:
                result = json.loads(exc.read(8193).decode("utf-8"))
                reason = result.get("error", "supervisor rejected proposal")
            except Exception:
                reason = "supervisor rejected proposal"
            raise SupervisorApprovalError(str(reason)) from exc
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            raise SupervisorApprovalError(
                f"independent supervisor unavailable: {exc}"
            ) from exc
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise SupervisorApprovalError("supervisor returned an invalid approval response")
        try:
            return SupervisorApproval(**result["approval"])
        except (KeyError, TypeError) as exc:
            raise SupervisorApprovalError("supervisor returned a malformed approval") from exc


    def report_outcome(self, agent_id: str, *, success: bool,
                       critical: bool = False, reason: str = "",
                       report_id: str | None = None) -> str:
        """Report a broker-observed execution/policy outcome to governance."""
        from urllib.error import HTTPError, URLError
        from urllib.request import Request, urlopen

        if not self.broker_token:
            raise SupervisorApprovalError("broker outcome-report token is not configured")
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise SupervisorApprovalError("agent_id is required")
        if not isinstance(success, bool) or not isinstance(critical, bool):
            raise SupervisorApprovalError("outcome flags must be booleans")
        stable_report_id = report_id or secrets.token_urlsafe(18)
        if not isinstance(stable_report_id, str) or not stable_report_id.strip():
            raise SupervisorApprovalError("report_id must be non-empty text")
        payload = {
            "report_id": stable_report_id,
            "agent_id": agent_id.strip(),
            "success": success,
            "critical": critical,
            "reason": str(reason)[:500],
        }
        request = Request(
            self.base_url + "/v1/outcome",
            data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": "Bearer " + self.broker_token,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                result = json.loads(response.read(8193).decode("utf-8"))
        except HTTPError as exc:
            try:
                result = json.loads(exc.read(8193).decode("utf-8"))
                reason = result.get("error", "outcome report rejected")
            except Exception:
                reason = "outcome report rejected"
            raise SupervisorApprovalError(str(reason)) from exc
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            raise SupervisorApprovalError(
                f"independent supervisor unavailable: {exc}"
            ) from exc
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise SupervisorApprovalError("supervisor returned an invalid outcome response")
        return str(result.get("state", "unknown"))

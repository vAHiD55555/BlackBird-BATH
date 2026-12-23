"""Isolated local supervisor approval verification service.

The signing key is loaded only in this process. The paper broker talks to this
service over loopback and never receives the HMAC key.
"""
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json

from .authority import (
    SupervisorApproval, SupervisorApprovalError, SupervisorAuthority,
)
from .models import Side, TradeProposal


MAX_REQUEST_BYTES = 16 * 1024


def _decode_request(raw: bytes) -> tuple[SupervisorApproval, TradeProposal]:
    data = json.loads(raw.decode("utf-8"))
    approval_data = data["approval"]
    proposal_data = data["proposal"]
    approval = SupervisorApproval(**approval_data)
    proposal = TradeProposal(
        proposal_id=proposal_data["proposal_id"],
        agent_id=proposal_data["agent_id"],
        symbol=proposal_data["symbol"],
        side=Side(proposal_data["side"]),
        entry=float(proposal_data["entry"]),
        stop_loss=float(proposal_data["stop_loss"]),
        quantity=float(proposal_data["quantity"]),
        created_at=datetime.fromisoformat(proposal_data["created_at"]),
        rationale=str(proposal_data.get("rationale", "")),
    )
    return approval, proposal


def make_server(authority: SupervisorAuthority, host: str = "127.0.0.1",
                port: int = 8765) -> ThreadingHTTPServer:
    if host not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError("supervisor verification service must bind to loopback only")

    class Handler(BaseHTTPRequestHandler):
        server_version = "BATH-Supervisor/0.1"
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

        def do_POST(self):
            if self.path != "/v1/verify":
                self._reply(404, {"ok": False, "error": "not found"})
                return
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                self._reply(415, {"ok": False, "error": "application/json required"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._reply(400, {"ok": False, "error": "invalid content length"})
                return
            if length <= 0 or length > MAX_REQUEST_BYTES:
                self._reply(413, {"ok": False, "error": "request size rejected"})
                return
            try:
                approval, proposal = _decode_request(self.rfile.read(length))
                scale = authority.verify(approval, proposal)
            except (SupervisorApprovalError, ValueError, TypeError, KeyError,
                    UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._reply(403, {"ok": False, "error": str(exc)})
                return
            self._reply(200, {"ok": True, "risk_scale": str(scale)})

        def do_GET(self):
            if self.path == "/healthz":
                self._reply(200, {"status": "ok", "component": "bath-supervisor-verifier"})
                return
            self._reply(404, {"ok": False, "error": "not found"})

        def log_message(self, fmt, *args):
            return

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    authority = SupervisorAuthority.from_env()
    server = make_server(authority, host, port)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

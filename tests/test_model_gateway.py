import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from bath.model_gateway import (
    ModelGatewayConfig,
    ModelGatewayError,
    OpenAICompatibleGateway,
)
from bath.models import MarketSnapshot, Side


NOW = datetime.now(timezone.utc)


def snapshot():
    return MarketSnapshot("EURUSD", 1.1000, 1.1002, NOW, "unit-test")


def serve_content(content, status=200):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            self.rfile.read(length)
            body = json.dumps({
                "choices": [{"message": {"content": json.dumps(content)}}]
            }).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def gateway(url):
    return OpenAICompatibleGateway(ModelGatewayConfig(
        base_url=url,
        api_key="test-secret-not-real",
        model="test-model",
        timeout_seconds=2,
        max_tokens=128,
        allowed_symbols=("EURUSD", "GBPUSD"),
    ))


def test_gateway_returns_only_a_validated_signal():
    server, thread = serve_content({
        "symbol": "EURUSD",
        "side": "BUY",
        "stop_loss": "1.0990",
        "rationale": "Synthetic test signal",
    })
    try:
        signal = gateway(f"http://127.0.0.1:{server.server_port}").propose(
            snapshot(), agent_id="researcher"
        )
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()
    assert signal.symbol == "EURUSD"
    assert signal.side is Side.BUY
    assert str(signal.stop_loss) == "1.0990"


def test_gateway_rejects_abstention_as_non_actionable():
    server, thread = serve_content({"abstain": True})
    try:
        with pytest.raises(ModelGatewayError, match="abstained"):
            gateway(f"http://127.0.0.1:{server.server_port}").propose(
                snapshot(), agent_id="researcher"
            )
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()


@pytest.mark.parametrize("content", [
    {"symbol": "EURUSD", "side": "BUY", "stop_loss": "1.0990"},
    {"symbol": "EURUSD", "side": "BUY", "stop_loss": "1.1005", "rationale": "bad stop"},
    {"symbol": "GBPUSD", "side": "BUY", "stop_loss": "1.0990", "rationale": "wrong symbol"},
    {"symbol": "EURUSD", "side": "BUY", "stop_loss": "NaN", "rationale": "not finite"},
    {"symbol": "EURUSD", "side": "BUY", "stop_loss": "1.0990", "rationale": "ok", "quantity": 1},
])
def test_gateway_rejects_invalid_or_overprivileged_output(content):
    server, thread = serve_content(content)
    try:
        with pytest.raises(ModelGatewayError):
            gateway(f"http://127.0.0.1:{server.server_port}").propose(
                snapshot(), agent_id="researcher"
            )
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()


def test_gateway_requires_https_except_loopback():
    config = ModelGatewayConfig(
        base_url="http://example.com/v1",
        api_key="test",
        model="test-model",
    )
    with pytest.raises(ValueError, match="HTTPS"):
        OpenAICompatibleGateway(config)


def test_gateway_rejects_symbols_outside_allowlist_before_network_call():
    server, thread = serve_content({
        "symbol": "EURUSD", "side": "BUY",
        "stop_loss": "1.0990", "rationale": "should not be called",
    })
    try:
        with pytest.raises(ModelGatewayError, match="allowlist"):
            gateway(f"http://127.0.0.1:{server.server_port}").propose(
                MarketSnapshot("USDJPY", 150.0, 150.02, NOW, "unit-test"),
                agent_id="researcher",
            )
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()



def test_gateway_rejects_stale_snapshot_before_provider_call():
    stale = MarketSnapshot(
        "EURUSD", 1.1000, 1.1002,
        datetime.now(timezone.utc) - timedelta(minutes=10),
        "unit-test",
    )
    gateway_instance = gateway("http://127.0.0.1:1")
    with pytest.raises(ModelGatewayError, match="stale"):
        gateway_instance.propose(stale, agent_id="researcher")


def test_gateway_rejects_invalid_snapshot_age_limit():
    config = ModelGatewayConfig(
        base_url="http://127.0.0.1:8000",
        api_key="test",
        model="test-model",
        max_snapshot_age_seconds=0,
    )
    with pytest.raises(ValueError, match="snapshot age"):
        OpenAICompatibleGateway(config)

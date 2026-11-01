"""T3: optional IP allowlist for the call stream server."""

import base64
from unittest.mock import MagicMock

from agent.call_stream.server import CallStreamServer


def _req(user: str = "", pwd: str = "", remote: str = "203.0.113.5", xff: str = "") -> MagicMock:
    headers = {}
    if user or pwd:
        headers["Authorization"] = "Basic " + base64.b64encode(f"{user}:{pwd}".encode()).decode()
    if xff:
        headers["X-Forwarded-For"] = xff
    req = MagicMock()
    req.headers = headers
    req.remote = remote
    return req


def test_ip_allowlist(monkeypatch):
    monkeypatch.delenv("STREAM_ALLOWED_CIDRS", raising=False)
    assert CallStreamServer.client_ip_allowed(_req(remote="198.51.100.7")) is True  # off by default

    monkeypatch.setenv("STREAM_ALLOWED_CIDRS", "203.0.113.0/24, 192.0.2.10/32")
    monkeypatch.delenv("STREAM_TRUST_PROXY", raising=False)
    assert CallStreamServer.client_ip_allowed(_req(remote="203.0.113.5")) is True
    assert CallStreamServer.client_ip_allowed(_req(remote="198.51.100.7")) is False
    # X-Forwarded-For is ignored unless the proxy is trusted
    assert CallStreamServer.client_ip_allowed(_req(remote="127.0.0.1", xff="203.0.113.9")) is False
    monkeypatch.setenv("STREAM_TRUST_PROXY", "1")
    assert CallStreamServer.client_ip_allowed(_req(remote="127.0.0.1", xff="203.0.113.9, 10.0.0.1")) is True
    assert CallStreamServer.client_ip_allowed(_req(remote="127.0.0.1", xff="198.51.100.7")) is False

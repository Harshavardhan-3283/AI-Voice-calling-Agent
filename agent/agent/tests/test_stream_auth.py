"""T3: Voicebot stream credentials separate from the Exotel API key, and optional IP allowlist."""

import base64
from unittest.mock import MagicMock

from agent.exotel_stream.server import ExotelStreamServer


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


def test_dedicated_stream_credentials_replace_the_api_key(monkeypatch):
    monkeypatch.setenv("EXOTEL_API_KEY", "api-key")
    monkeypatch.setenv("EXOTEL_API_TOKEN", "api-token")
    monkeypatch.setenv("EXOTEL_STREAM_USERNAME", "stream-user")
    monkeypatch.setenv("EXOTEL_STREAM_PASSWORD", "stream-pass")
    server = ExotelStreamServer(port=0, fake_providers=True)
    assert server.authenticate_request(_req("stream-user", "stream-pass")) is True
    assert server.authenticate_request(_req("api-key", "api-token")) is False  # account keys no longer open the stream
    assert server.authenticate_request(_req()) is False
    assert ExotelStreamServer.stream_credentials()[2] is False


def test_legacy_api_key_pair_still_works_until_switched(monkeypatch):
    monkeypatch.delenv("EXOTEL_STREAM_USERNAME", raising=False)
    monkeypatch.delenv("EXOTEL_STREAM_PASSWORD", raising=False)
    monkeypatch.setenv("EXOTEL_API_KEY", "api-key")
    monkeypatch.setenv("EXOTEL_API_TOKEN", "api-token")
    server = ExotelStreamServer(port=0, fake_providers=True)
    assert server.authenticate_request(_req("api-key", "api-token")) is True
    assert ExotelStreamServer.stream_credentials()[2] is True


def test_ip_allowlist(monkeypatch):
    monkeypatch.delenv("EXOTEL_STREAM_ALLOWED_CIDRS", raising=False)
    assert ExotelStreamServer.client_ip_allowed(_req(remote="198.51.100.7")) is True  # off by default

    monkeypatch.setenv("EXOTEL_STREAM_ALLOWED_CIDRS", "203.0.113.0/24, 192.0.2.10/32")
    monkeypatch.delenv("EXOTEL_STREAM_TRUST_PROXY", raising=False)
    assert ExotelStreamServer.client_ip_allowed(_req(remote="203.0.113.5")) is True
    assert ExotelStreamServer.client_ip_allowed(_req(remote="198.51.100.7")) is False
    # X-Forwarded-For is ignored unless the proxy is trusted
    assert ExotelStreamServer.client_ip_allowed(_req(remote="127.0.0.1", xff="203.0.113.9")) is False
    monkeypatch.setenv("EXOTEL_STREAM_TRUST_PROXY", "1")
    assert ExotelStreamServer.client_ip_allowed(_req(remote="127.0.0.1", xff="203.0.113.9, 10.0.0.1")) is True
    assert ExotelStreamServer.client_ip_allowed(_req(remote="127.0.0.1", xff="198.51.100.7")) is False

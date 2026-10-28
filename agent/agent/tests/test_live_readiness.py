"""scripts/live_readiness.py checks (Prompt 21 R10.2, edge case 9.8)."""

import importlib.util
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "live_readiness.py")
_spec = importlib.util.spec_from_file_location("live_readiness", _PATH)
live_readiness = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(live_readiness)


def test_healthz_url_from_public_stream_url():
    assert live_readiness.healthz_url("wss://abc.ngrok.app/exotel/stream?direction=outbound") == "https://abc.ngrok.app/healthz"
    assert live_readiness.healthz_url("wss://u:p@abc.ngrok.app:8443/exotel/stream") == "https://abc.ngrok.app:8443/healthz"
    assert live_readiness.healthz_url("ws://127.0.0.1:8765/exotel/stream") == "http://127.0.0.1:8765/healthz"


def test_9_8_changed_tunnel_url_fails_public_url_item(monkeypatch, capsys):
    """9.8: the old tunnel no longer answers -> FAIL, with the hint to update the flow URL."""
    monkeypatch.setenv("PUBLIC_STREAM_URL", "wss://old-tunnel.ngrok.app/exotel/stream")
    r = live_readiness.Report()
    live_readiness.check_public_stream(r, getter=lambda url, *a, **k: (0, "URLError"))
    out = capsys.readouterr().out
    assert r.failed == 1
    assert out.startswith("FAIL  PUBLIC_STREAM_URL answers /healthz through the tunnel")
    assert "Voicebot applet URL in the Exotel flow" in out
    assert "old-tunnel" not in out  # values are never printed

    r2 = live_readiness.Report()
    live_readiness.check_public_stream(r2, getter=lambda url, *a, **k: (200, '{"service": "exotel_stream"}'))
    assert r2.failed == 0


@pytest.mark.parametrize("allowlist,ok", [("+919876543210", True), ("+919876543210,+919876543211", False), ("", False)])
def test_allowlist_exactly_one(monkeypatch, allowlist, ok):
    monkeypatch.setenv("DIAL_ALLOWLIST", allowlist)
    r = live_readiness.Report()
    live_readiness.check_allowlist(r)
    assert (r.failed == 0) is ok


def test_required_vars_prints_names_only(monkeypatch, capsys):
    for v in live_readiness.REQUIRED_VARS:
        monkeypatch.setenv(v, "secret-value-123")
    monkeypatch.setenv("EXOTEL_FLOW_URL", "")
    r = live_readiness.Report()
    live_readiness.check_required_vars(r)
    out = capsys.readouterr().out
    assert "FAIL" in out and "EXOTEL_FLOW_URL" in out
    assert "secret-value-123" not in out


def test_calling_window(monkeypatch):
    monkeypatch.setenv("CALL_WINDOW_START", "09:00")
    monkeypatch.setenv("CALL_WINDOW_END", "21:00")
    tz = ZoneInfo("Asia/Kolkata")
    assert live_readiness.inside_window(datetime(2026, 10, 19, 12, 0, tzinfo=tz))
    assert not live_readiness.inside_window(datetime(2026, 10, 19, 21, 0, tzinfo=tz))
    assert not live_readiness.inside_window(datetime(2026, 10, 19, 8, 59, tzinfo=tz))


def test_twilio_required_vars_prints_names_only(monkeypatch, capsys):
    for v in live_readiness.REQUIRED_VARS_TWILIO:
        monkeypatch.setenv(v, "secret-token-xyz")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "")
    r = live_readiness.Report()
    live_readiness.check_twilio_required_vars(r)
    out = capsys.readouterr().out
    assert "FAIL" in out and "TWILIO_AUTH_TOKEN" in out
    assert "secret-token-xyz" not in out


def test_twilio_provider_check(monkeypatch):
    monkeypatch.setenv("TELEPHONY_PROVIDER", "twilio_stream")
    r = live_readiness.Report()
    live_readiness.check_twilio_provider(r)
    assert r.failed == 0

    monkeypatch.setenv("TELEPHONY_PROVIDER", "exotel_stream")
    r2 = live_readiness.Report()
    live_readiness.check_twilio_provider(r2)
    assert r2.failed == 1

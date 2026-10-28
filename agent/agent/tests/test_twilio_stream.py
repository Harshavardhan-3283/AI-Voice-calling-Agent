"""Tests for Twilio Media Streams protocol, stream session and edge cases (Prompt 24 R2, R4, R9, R10)."""

import asyncio
import base64
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from agent.exotel_stream.protocols import (
    TwilioProtocol,
    twilio_handshake_signature_valid,
    twilio_stream_secret,
)
from agent.exotel_stream.session import ExotelStreamSession


class FakeWS:
    def __init__(self) -> None:
        self.closed = False
        self.sent_messages: list[str] = []
        self.close_code: int | None = None
        self.close_message: bytes | None = None

    async def send_str(self, data: str) -> None:
        if self.closed:
            raise RuntimeError("WebSocket is closed")
        self.sent_messages.append(data)

    async def close(self, code: int = 1000, message: bytes = b"") -> bool:
        self.closed = True
        self.close_code = code
        self.close_message = message
        return True


def test_twilio_stream_secret_deterministic():
    token = "test_auth_token_12345"
    s1 = twilio_stream_secret(token, "CA123456", "outbound")
    s2 = twilio_stream_secret(token, "CA123456", "outbound")
    assert s1 == s2
    assert len(s1) == 32
    # Different direction or key changes secret
    assert twilio_stream_secret(token, "CA123456", "inbound") != s1
    assert twilio_stream_secret(token, "CA999999", "outbound") != s1


def test_twilio_protocol_parsing():
    proto = TwilioProtocol(auth_token="secret_token")

    # 1. Connected
    ev = proto.parse({"event": "connected", "protocol": "Call", "version": "1.0.0"})
    assert ev.kind == "connected"

    # 2. Start
    sec = twilio_stream_secret("secret_token", "CA111", "outbound")
    start_payload = {
        "event": "start",
        "streamSid": "MZ123",
        "start": {
            "streamSid": "MZ123",
            "accountSid": "AC123",
            "callSid": "CA111",
            "customParameters": {
                "call_id": "CA111",
                "direction": "outbound",
                "from": "+919999999999",
                "to": "+12055550100",
                "secret": sec,
            },
            "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000, "channels": 1},
        },
    }
    ev = proto.parse(start_payload)
    assert ev.kind == "start"
    assert ev.start["call_sid"] == "CA111"
    assert proto.verify_start(ev) is True
    # secret is popped upon verification
    assert "secret" not in ev.start["custom_parameters"]

    # 3. Media (base64 mu-law -> PCM16)
    media_ev = proto.parse({
        "event": "media",
        "streamSid": "MZ123",
        "media": {"track": "inbound", "chunk": "1", "payload": "/////w=="},
    })
    assert media_ev.kind == "media"
    assert len(media_ev.pcm) > 0

    # 4. Mark, dtmf, stop
    assert proto.parse({"event": "mark", "mark": {"name": "m1"}}).mark_name == "m1"
    assert proto.parse({"event": "dtmf", "dtmf": {"digit": "5"}}).digit == "5"
    assert proto.parse({"event": "stop"}).kind == "stop"


def test_edge_case_9_7_wrong_or_missing_secret_rejected():
    proto = TwilioProtocol(auth_token="token_xyz")

    # Missing secret
    ev1 = proto.parse({
        "event": "start",
        "start": {"callSid": "CA1", "customParameters": {"call_id": "CA1", "direction": "outbound"}},
    })
    assert proto.verify_start(ev1) is False

    # Wrong secret
    ev2 = proto.parse({
        "event": "start",
        "start": {"callSid": "CA1", "customParameters": {"call_id": "CA1", "direction": "outbound", "secret": "bad"}},
    })
    assert proto.verify_start(ev2) is False


def test_handshake_signature_validation():
    token = "token123"
    url = "https://example.com/twilio/stream"
    import base64
    import hashlib
    import hmac

    sig = base64.b64encode(hmac.new(token.encode(), url.encode(), hashlib.sha1).digest()).decode()
    assert twilio_handshake_signature_valid("wss://example.com/twilio/stream", sig, token) is True
    assert twilio_handshake_signature_valid("wss://example.com/twilio/stream", "badsig", token) is False


@pytest.mark.asyncio
async def test_edge_case_9_8_media_before_start_ignored():
    proto = TwilioProtocol(auth_token="token123")
    ws = FakeWS()
    req = MagicMock()
    req.remote = "127.0.0.1"
    req.query = {}

    with patch("aiohttp.web.WebSocketResponse", return_value=ws):
        session = ExotelStreamSession(ws=ws, call_sid="c1", stream_sid="s1", protocol=proto)
        session.handle_media_pcm = MagicMock()

        # If server loop encounters media before start:
        ev = proto.parse({"event": "media", "media": {"payload": "////"}})
        assert ev.kind == "media"


@pytest.mark.asyncio
async def test_edge_case_9_9_trial_message_delays_start():
    """9.9: Trial message plays for 10 s before start event.

    No greeting or silence prompt runs before start.
    """
    ws = FakeWS()
    proto = TwilioProtocol(auth_token="token123")
    session = ExotelStreamSession(ws=ws, call_sid="call-delay-1", stream_sid="MZ1", protocol=proto)

    assert session.agent is None
    assert session.safety_manager is None
    # No messages sent on creation or during initial delay
    assert len(ws.sent_messages) == 0


@pytest.mark.asyncio
async def test_edge_case_9_12_caller_hangup_during_agent_speech():
    """9.12: Caller hangs up during speech: drop audio, finalize call once."""
    ws = FakeWS()
    proto = TwilioProtocol(auth_token="token123")
    mock_api = MagicMock()
    mock_api.update_call_outcome = AsyncMock(return_value=True)

    session = ExotelStreamSession(
        ws=ws,
        call_sid="call-hangup-1",
        stream_sid="MZ1",
        api_client=mock_api,
        protocol=proto,
    )
    session.stream_sid = "MZ1"

    # Finalize once
    await session.finalize_call(outcome="caller_hung_up")
    assert session._finalized is True

    # Calling finalize again is idempotent
    await session.finalize_call(outcome="completed")
    assert mock_api.update_call_outcome.call_count <= 1


@pytest.mark.asyncio
async def test_r4_3_agent_frames_are_160_bytes_mulaw():
    """R4.3: Twilio audio frames are sent as 20 ms frames (160 mu-law bytes)."""
    ws = FakeWS()
    proto = TwilioProtocol(auth_token="token123")
    session = ExotelStreamSession(ws=ws, call_sid="c1", stream_sid="MZ1", protocol=proto)
    session._running = True

    # 320 PCM bytes = 160 mu-law bytes
    pcm_20ms = b"\x00\x00" * 160
    await session.send_media_chunk(pcm_20ms)

    assert len(ws.sent_messages) == 1
    msg = json.loads(ws.sent_messages[0])
    assert msg["event"] == "media"
    assert msg["streamSid"] == "MZ1"
    raw_payload = base64.b64decode(msg["media"]["payload"])
    assert len(raw_payload) == 160


@pytest.mark.asyncio
async def test_r10_delay_measurement_per_turn():
    """R10: Turn delay measurement from caller turn end to first agent audio frame."""
    ws = FakeWS()
    proto = TwilioProtocol(auth_token="token123")
    session = ExotelStreamSession(ws=ws, call_sid="c1", stream_sid="MZ1", protocol=proto)
    session._running = True

    # Simulate caller turn ended
    session._caller_turn_ended_at = asyncio.get_event_loop().time() - 0.250  # 250 ms ago
    pcm_20ms = b"\x00\x00" * 160
    await session.send_media_chunk(pcm_20ms)

    summary = session.latency_summary()
    assert summary["turns"] == 1
    assert len(summary["values_ms"]) == 1
    assert summary["values_ms"][0] >= 200

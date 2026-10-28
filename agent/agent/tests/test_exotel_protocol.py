"""Prompt 21 R1: one test per Exotel Voicebot stream event, using the JSON messages copied from
https://developer.exotel.com/docs/agentstream/websocket-protocol (opened 2026-10-19).

Events from Exotel: connected, start, media, dtmf, mark, stop.
Events to Exotel: media, mark, clear.
Each inbound test runs the message through a real ExotelStreamServer over a WebSocket.
"""

import asyncio
import base64
import json
from typing import Any

import aiohttp
import pytest
from agent.exotel_stream.fakes import FakeApiClient
from agent.exotel_stream.server import ExotelStreamServer
from agent.exotel_stream.session import ExotelStreamSession

# --- Messages copied from the websocket-protocol page ------------------------------------
DOC_CONNECTED = '{ "event": "connected" }'
DOC_START = """{
  "event": "start",
  "sequence_number": "1",
  "stream_sid": "MZxxxxxxxxxxxxxxxxxxxxxxxx",
  "start": {
    "stream_sid": "MZxxxxxxxxxxxxxxxxxxxxxxxx",
    "call_sid": "CAxxxxxxxxxxxxxxxxxxxxxxxx",
    "account_sid": "ACxxxxxxxxxxxxxxxxxxxxxxxx",
    "from": "+919876543210",
    "to": "+918047491899",
    "custom_parameters": { "key1": "value1" },
    "media_format": {
      "encoding": "audio/x-raw",
      "sample_rate": "8000",
      "bit_rate": "16"
    }
  }
}"""
DOC_MEDIA = """{
  "event": "media",
  "sequence_number": "3",
  "stream_sid": "MZxxxxxxxxxxxxxxxxxxxxxxxx",
  "media": {
    "chunk": "2",
    "timestamp": "200",
    "payload": "<base64-encoded PCM>"
  }
}"""
DOC_DTMF = """{
  "event": "dtmf",
  "sequence_number": "7",
  "stream_sid": "MZxxxxxxxxxxxxxxxxxxxxxxxx",
  "dtmf": { "digit": "5", "duration": "100" }
}"""
DOC_MARK = """{
  "event": "mark",
  "sequence_number": "15",
  "stream_sid": "MZxxxxxxxxxxxxxxxxxxxxxxxx",
  "mark": { "name": "my-label" }
}"""
DOC_STOP = """{
  "event": "stop",
  "sequence_number": "20",
  "stream_sid": "MZxxxxxxxxxxxxxxxxxxxxxxxx",
  "stop": {
    "call_sid": "CAxxxxxxxxxxxxxxxxxxxxxxxx",
    "account_sid": "ACxxxxxxxxxxxxxxxxxxxxxxxx",
    "reason": "callended"
  }
}"""
# To Exotel
DOC_OUT_MEDIA = '{ "event": "media", "stream_sid": "MZxxxxxxxxxxxxxxxxxxxxxxxx", "media": { "payload": "<base64-encoded PCM>" } }'
DOC_OUT_MARK = '{ "event": "mark", "stream_sid": "MZxxxxxxxxxxxxxxxxxxxxxxxx", "mark": { "name": "turn-3-end" } }'
DOC_OUT_CLEAR = '{ "event": "clear", "stream_sid": "MZxxxxxxxxxxxxxxxxxxxxxxxx" }'

PCM_320 = base64.b64encode(b"\x00\x00" * 160).decode("ascii")


def _with_payload(doc: str) -> str:
    return doc.replace("<base64-encoded PCM>", PCM_320)


class RecordingApiClient(FakeApiClient):
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    async def stream_start(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("stream_start", kwargs))
        return await super().stream_start(**kwargs)

    async def log_call_event(self, *args: Any, **kwargs: Any) -> None:
        self.calls.append(("log_call_event", args))

    async def update_call_outcome(self, *args: Any, **kwargs: Any) -> None:
        self.calls.append(("update_call_outcome", args))


class Harness:
    def __init__(self) -> None:
        self.api = RecordingApiClient()
        self.server = ExotelStreamServer(host="127.0.0.1", port=0, api_client=self.api, fake_providers=True)
        self.server.authenticate_request = lambda request: True  # type: ignore[method-assign]
        self.http: aiohttp.ClientSession | None = None
        self.ws: aiohttp.ClientWebSocketResponse | None = None

    async def __aenter__(self) -> "Harness":
        await self.server.start()
        port = self.server._site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
        self.http = aiohttp.ClientSession()
        self.ws = await self.http.ws_connect(f"http://127.0.0.1:{port}/exotel/stream")
        return self

    async def __aexit__(self, *exc: Any) -> None:
        if self.ws is not None and not self.ws.closed:
            await self.ws.close()
        if self.http is not None:
            await self.http.close()
        await asyncio.sleep(0.05)
        await self.server.stop()

    def session(self) -> ExotelStreamSession:
        return self.server.active_sessions["CAxxxxxxxxxxxxxxxxxxxxxxxx"]

    async def send(self, raw: str) -> None:
        assert self.ws is not None
        await self.ws.send_str(raw)

    async def started(self) -> ExotelStreamSession:
        await self.send(DOC_CONNECTED)
        await self.send(DOC_START)
        for _ in range(100):
            sess = self.server.active_sessions.get("CAxxxxxxxxxxxxxxxxxxxxxxxx")
            if sess is not None and sess.agent_session is not None:
                return sess
            await asyncio.sleep(0.05)
        raise AssertionError("session did not start")


@pytest.mark.asyncio
async def test_protocol_connected_event_is_accepted():
    async with Harness() as h:
        await h.send(DOC_CONNECTED)
        await asyncio.sleep(0.1)
        assert h.ws is not None and not h.ws.closed
        assert h.api.calls == []


@pytest.mark.asyncio
async def test_protocol_start_event_fields():
    async with Harness() as h:
        sess = await h.started()
        assert sess.stream_sid == "MZxxxxxxxxxxxxxxxxxxxxxxxx"
        assert sess.call_sid == "CAxxxxxxxxxxxxxxxxxxxxxxxx"
        assert sess.custom_parameters == {"key1": "value1"}
        name, kwargs = h.api.calls[0]
        assert name == "stream_start"
        assert kwargs["call_sid"] == "CAxxxxxxxxxxxxxxxxxxxxxxxx"
        assert kwargs["stream_sid"] == "MZxxxxxxxxxxxxxxxxxxxxxxxx"
        assert kwargs["from_phone"] == "+919876543210"
        assert kwargs["to_phone"] == "+918047491899"
        assert kwargs["custom_parameters"] == {"key1": "value1"}


@pytest.mark.asyncio
async def test_protocol_media_event_payload_reaches_audio_input():
    async with Harness() as h:
        sess = await h.started()
        assert sess.audio_input is not None
        pushed: list[bytes] = []
        original = sess.audio_input.push_chunk

        def _record(pcm: bytes) -> bool:
            pushed.append(pcm)
            return original(pcm)

        sess.audio_input.push_chunk = _record  # type: ignore[method-assign]
        await h.send(_with_payload(DOC_MEDIA))
        await asyncio.sleep(0.1)
        assert pushed == [b"\x00\x00" * 160]


@pytest.mark.asyncio
async def test_protocol_dtmf_event_digit_logged():
    async with Harness() as h:
        sess = await h.started()
        await h.send(DOC_DTMF)
        await asyncio.sleep(0.1)
        assert ("log_call_event", (sess.call_id, "dtmf", {"digit": "5"})) in h.api.calls


@pytest.mark.asyncio
async def test_protocol_mark_event_resolves_pending_mark():
    async with Harness() as h:
        sess = await h.started()
        assert sess.audio_output is not None
        ev = asyncio.Event()
        sess.audio_output._pending_marks["my-label"] = ev
        await h.send(DOC_MARK)
        await asyncio.wait_for(ev.wait(), timeout=2.0)


@pytest.mark.asyncio
async def test_protocol_stop_event_finalizes_and_closes():
    async with Harness() as h:
        await h.started()
        await h.send(DOC_STOP)
        assert h.ws is not None
        msg = await asyncio.wait_for(h.ws.receive(), timeout=5.0)
        while msg.type == aiohttp.WSMsgType.TEXT:
            msg = await asyncio.wait_for(h.ws.receive(), timeout=5.0)
        assert h.ws.close_code == 1000
        outcomes = [c for c in h.api.calls if c[0] == "update_call_outcome"]
        assert len(outcomes) >= 1
        assert outcomes[-1][1][1]["outcome"] == "caller_hung_up"


def _keys(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _keys(v) for k, v in obj.items()}
    return type(obj).__name__


class _CaptureWS:
    closed = False

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_str(self, data: str) -> None:
        self.sent.append(json.loads(data))


@pytest.mark.asyncio
async def test_protocol_outgoing_media_matches_doc_shape():
    ws = _CaptureWS()
    sess = ExotelStreamSession(ws=ws, stream_sid="MZxxxxxxxxxxxxxxxxxxxxxxxx")  # type: ignore[arg-type]
    await sess.send_media_chunk(b"\x00" * 3200)
    assert _keys(ws.sent[0]) == _keys(json.loads(_with_payload(DOC_OUT_MEDIA)))


@pytest.mark.asyncio
async def test_protocol_outgoing_mark_matches_doc_shape():
    ws = _CaptureWS()
    sess = ExotelStreamSession(ws=ws, stream_sid="MZxxxxxxxxxxxxxxxxxxxxxxxx")  # type: ignore[arg-type]
    await sess.send_mark("turn-3-end")
    assert ws.sent[0] == json.loads(DOC_OUT_MARK)


@pytest.mark.asyncio
async def test_protocol_outgoing_clear_matches_doc_shape():
    ws = _CaptureWS()
    sess = ExotelStreamSession(ws=ws, stream_sid="MZxxxxxxxxxxxxxxxxxxxxxxxx")  # type: ignore[arg-type]
    await sess.send_clear()
    assert ws.sent[0] == json.loads(DOC_OUT_CLEAR)


def test_protocol_custom_parameters_string_form_is_parsed():
    """One Exotel blog sample sends custom_parameters as 'k=v&k2=v2'; both forms are accepted."""
    from agent.exotel_stream.session import parse_custom_parameters

    assert parse_custom_parameters({"key1": "value1"}) == {"key1": "value1"}
    assert parse_custom_parameters("lead=42&loc=blr") == {"lead": "42", "loc": "blr"}
    assert parse_custom_parameters(None) == {}

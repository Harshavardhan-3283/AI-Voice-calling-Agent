"""Vobiz stream protocol, server routes and edge cases (Prompt 25 R2-R6, R10, R11).

The DOC_* messages are copied from https://www.vobiz.ai/docs/xml/stream/stream-events (opened 2026-10-24).
Server tests run a real CallStreamServer with fake STT/LLM/TTS and the Vobiz client of scripts/fake_vobiz.py.
"""

import asyncio
import base64
import hashlib
import hmac
import importlib.util
import json
import logging
import os
import time
import uuid
from typing import Any
from unittest.mock import MagicMock
from urllib.parse import urlencode

import aiohttp
import pytest
import pytest_asyncio
from agent.call_stream import audio_io
from agent.call_stream.audio_io import StreamAudioOutput
from agent.call_stream.fakes import FakeApiClient
from agent.call_stream.protocols import (
    NonceCache,
    VobizProtocol,
    compact_to_uuid,
    parse_vobiz_extra_headers,
    vobiz_signature_check,
    vobiz_stream_token,
)
from agent.call_stream.server import MAX_MESSAGE_SIZE, CallStreamServer
from agent.call_stream.session import CallStreamSession
from agent.scripts.fake_vobiz import VobizStreamOptions, VobizStreamRun, sign_headers

TOKEN = "unit_vobiz_token"

DOC_START = """{
  "sequenceNumber": 0,
  "event": "start",
  "start": {
    "callId": "5401fd2e-6344-40df-a22c-c8ffea7a92e7",
    "streamId": "c4dfd815-a92a-4140-ab85-5ff28c004116",
    "accountId": "500025",
    "tracks": ["inbound"],
    "mediaFormat": {
      "encoding": "audio/x-l16",
      "sampleRate": 16000
    }
  },
  "extra_headers": "{}"
}"""
DOC_MEDIA = """{
  "sequenceNumber": 2,
  "streamId": "c4dfd815-a92a-4140-ab85-5ff28c004116",
  "event": "media",
  "media": {
    "track": "inbound",
    "timestamp": "1778597597091",
    "chunk": 2,
    "payload": "base64-user-audio..."
  },
  "extra_headers": "{}"
}"""
DOC_PLAYED = '{ "event": "playedStream", "name": "response-3" }'
DOC_CLEARED = '{ "event": "clearedAudio", "streamId": "c4dfd815-a92a-4140-ab85-5ff28c004116" }'
ULAW_160 = base64.b64encode(b"\xff" * 160).decode("ascii")  # mu-law silence


class FakeWS:
    def __init__(self) -> None:
        self.closed = False
        self.sent: list[str] = []
        self.close_code: int | None = None

    async def send_str(self, data: str) -> None:
        if self.closed:
            raise RuntimeError("closed")
        self.sent.append(data)

    async def close(self, code: int = 1000, message: bytes = b"") -> bool:
        self.closed = True
        self.close_code = code
        return True


def _start(extra: Any, query: dict[str, str] | None = None, call_id: str = "call-uuid-1") -> tuple[VobizProtocol, Any]:
    proto = VobizProtocol(query=query or {}, auth_token=TOKEN)
    data = json.loads(DOC_START)
    data["start"]["callId"] = call_id
    data["start"]["mediaFormat"] = {"encoding": "audio/x-mulaw", "sampleRate": 8000}
    data["extra_headers"] = extra
    return proto, proto.parse(data)


# --- R1 / R2: protocol layer -------------------------------------------------------------------------


def test_token_matches_the_api_vector():
    # Same vectors as api/src/__tests__/vobiz_stream.test.ts (cross-language check)
    assert vobiz_stream_token("vector_token", "11111111-2222-3333-4444-555555555555", "outbound") == "1a2e4fd72356474745e031faefd4b6a3"
    assert vobiz_stream_token("vector_token", "call-uuid-1", "inbound") == "251bee38245114a625892724035040d2"
    assert vobiz_stream_token(TOKEN, "k", "outbound") != vobiz_stream_token(TOKEN, "k", "inbound")
    assert vobiz_stream_token(TOKEN, "k", "outbound").isalnum()  # extraHeaders allows [A-Za-z0-9]


def test_doc_start_parses_nested_ids_and_media_format():
    proto = VobizProtocol(auth_token=TOKEN)
    ev = proto.parse(json.loads(DOC_START))
    assert ev.kind == "start"
    assert ev.start["call_sid"] == "5401fd2e-6344-40df-a22c-c8ffea7a92e7"
    assert ev.start["stream_sid"] == "c4dfd815-a92a-4140-ab85-5ff28c004116"
    assert ev.start["account_sid"] == "500025"
    assert ev.start["media_format"] == {"encoding": "audio/x-l16", "sample_rate": "16000"}
    # The official example reads callId/streamId at the top level: also accepted
    ev2 = VobizProtocol().parse({"event": "start", "callId": "c-top", "streamId": "s-top", "start": {}})
    assert (ev2.start["call_sid"], ev2.start["stream_sid"]) == ("c-top", "s-top")


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("{}", {}),
        ('{"dir":"inbound","token":"abc"}', {"dir": "inbound", "token": "abc"}),
        ({"dir": "inbound"}, {"dir": "inbound"}),
        ("dir=outbound,token=abc", {"dir": "outbound", "token": "abc"}),
        (None, {}),
    ],
)
def test_extra_headers_formats(raw, expected):
    assert parse_vobiz_extra_headers(raw) == expected


def test_outbound_start_restores_call_id_and_verifies_token():
    call_id = str(uuid.uuid4())
    extra = json.dumps({"dir": "outbound", "callid": call_id.replace("-", ""), "token": vobiz_stream_token(TOKEN, call_id, "outbound"), "from": "919876543210", "to": "918071387423"})
    proto, ev = _start(extra)
    params = ev.start["custom_parameters"]
    assert params["call_id"] == call_id and params["direction"] == "outbound"
    assert (ev.start["from"], ev.start["to"]) == ("+919876543210", "+918071387423")
    assert proto.verify_start(ev) is True
    assert "token" not in ev.start["custom_parameters"]  # removed before it reaches the API


def test_inbound_token_from_the_url_query_is_keyed_on_call_uuid():
    q = {"dir": "inbound", "token": vobiz_stream_token(TOKEN, "call-uuid-1", "inbound")}
    proto, ev = _start("{}", query=q, call_id="call-uuid-1")
    assert proto.verify_start(ev) is True
    proto2, ev2 = _start("{}", query=q, call_id="another-call")
    assert proto2.verify_start(ev2) is False


@pytest.mark.parametrize("extra", ['{"dir":"inbound"}', '{"dir":"inbound","token":"wrong"}', '{"dir":"sideways","token":"x"}', "{}"])
def test_r6_missing_or_wrong_token_is_rejected(extra):
    proto, ev = _start(extra)
    assert proto.verify_start(ev) is False


def test_media_played_and_cleared_events():
    proto, _ = _start("{}")
    media = json.loads(DOC_MEDIA)
    media["media"]["payload"] = ULAW_160
    ev = proto.parse(media)
    assert ev.kind == "media" and len(ev.pcm) == 320  # 160 mu-law bytes -> 20 ms PCM16
    ev = proto.parse(json.loads(DOC_PLAYED))
    assert (ev.kind, ev.mark_name) == ("mark", "response-3")
    assert proto.parse(json.loads(DOC_CLEARED)).kind == "cleared"
    assert proto.parse({"event": "stop"}).kind == "unknown"  # Vobiz never sends an inbound stop


def test_r3_outgoing_messages_have_the_documented_shape():
    proto = VobizProtocol(auth_token=TOKEN)
    play = json.loads(proto.media_message("S1", b"\x00\x00" * 160))
    assert play["event"] == "playAudio" and play["streamId"] == "S1"
    assert play["media"]["contentType"] == "audio/x-mulaw" and play["media"]["sampleRate"] == 8000
    assert len(base64.b64decode(play["media"]["payload"])) == 160
    assert json.loads(proto.mark_message("S1", "utt-1")) == {"event": "checkpoint", "streamId": "S1", "name": "utt-1"}
    assert json.loads(proto.clear_message("S1")) == {"event": "clearAudio", "streamId": "S1"}
    assert json.loads(proto.stop_message("S1") or "") == {"event": "stop", "streamId": "S1"}
    assert proto.chunk_bytes == 960 and proto.mark_timeout_after_playback is True  # 60 ms chunks by default


@pytest.mark.parametrize("value, expected", [("20", 320), ("40", 640), ("60", 960), ("200", 960), ("5", 320), ("x", 960)])
def test_vobiz_chunk_size_setting_stays_within_20_to_60_ms(monkeypatch, value, expected):
    monkeypatch.setenv("STREAM_CHUNK_MS", value)
    assert VobizProtocol().chunk_bytes == expected


def test_signature_check_v3_v2_invalid_and_absent():
    url = "https://example.ngrok.app/vobiz/stream-status?dir=inbound&token=abc"
    headers = sign_headers(TOKEN, url)
    assert vobiz_signature_check("https://example.ngrok.app/vobiz/stream-status", headers, TOKEN) is True
    v2_only = {k: v for k, v in headers.items() if "V2" in k}
    assert vobiz_signature_check(url, v2_only, TOKEN) is True
    assert vobiz_signature_check(url, sign_headers(TOKEN, url, broken=True), TOKEN) is False
    assert vobiz_signature_check(url, headers, "other_token") is False
    assert vobiz_signature_check(url, {}, TOKEN) is None
    # The documented V3 formula, computed by hand
    nonce = "12345678901234567890"
    sig = base64.b64encode(hmac.new(TOKEN.encode(), b"https://h/p." + nonce.encode(), hashlib.sha256).digest()).decode()
    assert vobiz_signature_check("https://h/p?x=1", {"X-Vobiz-Signature-V3": sig, "X-Vobiz-Signature-V3-Nonce": nonce}, TOKEN) is True


def test_nonce_cache_and_compact_uuid():
    c = NonceCache(ttl_seconds=60)
    assert c.seen_before("n1") is False and c.seen_before("n1") is True and c.seen_before("") is False
    assert compact_to_uuid("11111111222233334444555555555555") == "11111111-2222-3333-4444-555555555555"
    assert compact_to_uuid("not-hex") == "not-hex"


# --- R4 / R5: session and audio output -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r5_agent_end_sends_stop_before_closing():
    ws = FakeWS()
    session = CallStreamSession(ws=ws, call_sid="c1", stream_sid="S1", protocol=VobizProtocol(auth_token=TOKEN), api_client=FakeApiClient())
    await session._close_stream(code=1000)
    assert [json.loads(m)["event"] for m in ws.sent] == ["stop"] and ws.closed


@pytest.mark.asyncio
async def test_r4_3_missing_played_stream_times_out_after_expected_end(monkeypatch, caplog):
    """9.6: no playedStream -> playback treated as finished MARK_TIMEOUT_SECONDS after the expected end."""
    monkeypatch.setattr(audio_io, "MARK_TIMEOUT_SECONDS", 0.3)
    sent: list[tuple[str, Any]] = []

    async def media(b: bytes) -> None:
        sent.append(("media", len(b)))

    async def mark(n: str) -> None:
        sent.append(("mark", n))

    async def clear() -> None:
        sent.append(("clear", None))

    out = StreamAudioOutput(media, mark, clear, chunk_bytes=320, min_chunk_bytes=320, lead_ms=200, pad_fn=lambda c: c, mark_timeout_after_playback=True)
    finished = asyncio.Event()
    out.on_playback_finished = lambda **kw: finished.set()  # type: ignore[method-assign]
    t0 = time.monotonic()
    for _ in range(25):  # 0.5 s of audio
        out._out_queue.put_nowait(("chunk", b"\x00" * 320))
    out._out_queue.put_nowait(("mark", "utt-x"))
    with caplog.at_level(logging.WARNING, logger="voice_agent.call_stream.audio_io"):
        await asyncio.wait_for(finished.wait(), timeout=3.0)
    elapsed = time.monotonic() - t0
    assert 0.75 <= elapsed < 1.5  # ~0.5 s playback + 0.3 s timeout (not 0.3 s from the mark send)
    assert any("playback treated as finished" in r.message for r in caplog.records)
    await out.aclose()


@pytest.mark.asyncio
async def test_r4_1_played_stream_finishes_playback_before_timeout(monkeypatch):
    monkeypatch.setattr(audio_io, "MARK_TIMEOUT_SECONDS", 5.0)
    marks: list[str] = []

    async def media(b: bytes) -> None:
        pass

    async def mark(n: str) -> None:
        marks.append(n)

    async def clear() -> None:
        pass

    out = StreamAudioOutput(media, mark, clear, chunk_bytes=320, min_chunk_bytes=320, pad_fn=lambda c: c, mark_timeout_after_playback=True)
    finished = asyncio.Event()
    out.on_playback_finished = lambda **kw: finished.set()  # type: ignore[method-assign]
    out._out_queue.put_nowait(("chunk", b"\x00" * 320))
    out._out_queue.put_nowait(("mark", "utt-y"))
    while not marks:
        await asyncio.sleep(0.01)
    out.handle_mark("utt-y")  # playedStream
    await asyncio.wait_for(finished.wait(), timeout=1.0)
    await out.aclose()


# --- Server: /vobiz/stream and /vobiz/stream-status --------------------------------------------------------


class RecordingApi(FakeApiClient):
    def __init__(self) -> None:
        self.outcomes: list[Any] = []
        self.starts: list[dict[str, Any]] = []

    async def stream_start(self, **kwargs: Any) -> dict[str, Any]:
        self.starts.append(kwargs)
        return await super().stream_start(**kwargs)

    async def update_call_outcome(self, *args: Any, **kwargs: Any) -> None:
        self.outcomes.append(args)


@pytest_asyncio.fixture
async def server(monkeypatch):
    monkeypatch.setenv("VOBIZ_AUTH_TOKEN", TOKEN)
    monkeypatch.delenv("VOBIZ_REQUIRE_SIGNATURE", raising=False)
    api = RecordingApi()
    srv = CallStreamServer(host="127.0.0.1", port=0, api_client=api, fake_providers=True)
    await srv.start()
    port = srv._site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
    base = f"http://127.0.0.1:{port}"
    monkeypatch.setenv("PUBLIC_STREAM_URL", base)
    srv.test_base = base  # type: ignore[attr-defined]
    srv.test_api = api  # type: ignore[attr-defined]
    yield srv
    await srv.stop()


def _run(base: str, call_uuid: str, **kw: Any) -> VobizStreamRun:
    params = {"dir": "inbound", "token": vobiz_stream_token(TOKEN, call_uuid, "inbound"), "from": "919876543210", "to": "918071387423"}
    params.update(kw.pop("params", {}))
    status_q = {k: v for k, v in params.items() if k in ("dir", "token")}
    opts = VobizStreamOptions(
        stream_url=f"{base.replace('http', 'ws')}/vobiz/stream?{urlencode(params)}",
        call_sid=call_uuid,
        from_="+919876543210",
        to="+918071387423",
        extra_headers="{}",
        status_url=f"{base}/vobiz/stream-status?{urlencode(status_q)}",
        **kw,
    )
    return VobizStreamRun(opts, auth_token=TOKEN)


@pytest.mark.asyncio
async def test_sim_greeting_frames_and_http_played_stream(server):
    r = await _run(server.test_base, str(uuid.uuid4()), played_via="http", max_seconds=20).run()
    assert r.greeting_bytes > 0 and r.agent_chunks > 0
    assert r.chunk_size_errors == [] and r.protocol_errors == []
    assert r.checkpoints >= 1 and r.played_http_matched >= 1 and set(r.played_http_status) == {200}
    assert server.test_api.starts[0]["custom_parameters"]["direction"] == "inbound"
    assert "token" not in server.test_api.starts[0]["custom_parameters"]


@pytest.mark.asyncio
async def test_9_7_close_during_agent_speech_finalizes_once(server):
    r = await _run(server.test_base, str(uuid.uuid4()), hangup="during_greeting", max_seconds=10).run()
    assert r.stop_sent and r.greeting_bytes >= 3200
    await asyncio.sleep(0.5)
    # finalize_call ran once: one session outcome (the metrics tracker posts the transcript separately)
    session_outcomes = [o for o in server.test_api.outcomes if "transcript" not in o[1]]
    assert len(session_outcomes) == 1 and session_outcomes[0][1]["outcome"] == "caller_hung_up"
    assert server.active_sessions == {}


@pytest.mark.asyncio
async def test_9_3_at_capacity_the_caller_hears_an_apology_and_the_stream_closes_1000(server):
    """MAX_CONCURRENT_CALLS reached: a short apology, then close 1000 (not 1013, which asks the carrier to retry)."""
    server.max_concurrent_calls = 1
    server.active_sessions["call_existing"] = MagicMock()
    call_uuid = str(uuid.uuid4())
    try:
        r = await _run(server.test_base, call_uuid, max_seconds=15).run()
        assert r.agent_bytes > 0 and r.close_code == 1000
        assert call_uuid not in server.active_sessions
    finally:
        server.active_sessions.pop("call_existing", None)


@pytest.mark.asyncio
async def test_9_4_message_larger_than_256_kb_closes_1009(server):
    assert MAX_MESSAGE_SIZE == 256 * 1024
    async with aiohttp.ClientSession() as http:
        async with http.ws_connect(f"{server.test_base}/vobiz/stream") as ws:
            await ws.send_str('{"event": "media", "media": {"payload": "' + "A" * (MAX_MESSAGE_SIZE + 10) + '"}}')
            msg = await asyncio.wait_for(ws.receive(), timeout=5.0)
            assert msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING)
            assert ws.close_code == 1009


@pytest.mark.asyncio
async def test_9_4_and_r6_bad_stream_token_closes_1008(server):
    r = await _run(server.test_base, str(uuid.uuid4()), params={"token": "0" * 32}, max_seconds=5).run()
    assert r.close_code == 1008 and r.agent_bytes == 0
    assert server.test_api.starts == []  # no call was set up


@pytest.mark.asyncio
async def test_9_8_media_before_start_is_ignored_with_warn(server, caplog):
    call_uuid = str(uuid.uuid4())
    q = urlencode({"dir": "inbound", "token": vobiz_stream_token(TOKEN, call_uuid, "inbound")})
    media = json.loads(DOC_MEDIA)
    media["media"]["payload"] = ULAW_160
    start = json.loads(DOC_START)
    start["start"].update({"callId": call_uuid, "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000}})
    with caplog.at_level(logging.WARNING, logger="voice_agent.call_stream.server"):
        async with aiohttp.ClientSession() as http:
            ws = await http.ws_connect(f"{server.test_base}/vobiz/stream?{q}")
            await ws.send_json(media)
            await ws.send_json(media)
            await ws.send_json(start)
            msg = await asyncio.wait_for(ws.receive(), timeout=10)
            assert json.loads(msg.data)["event"] == "playAudio"  # the greeting after start
            await ws.close()
    warns = [r for r in caplog.records if "Media before start ignored" in r.message]
    assert len(warns) == 1  # one WARN, not one per frame


@pytest.mark.asyncio
async def test_9_12_second_stream_with_same_call_id_is_rejected(server):
    call_uuid = str(uuid.uuid4())
    first = asyncio.create_task(_run(server.test_base, call_uuid, hangup="never", max_seconds=4).run())
    await asyncio.sleep(1.0)
    second = await _run(server.test_base, call_uuid, max_seconds=4).run()
    assert second.close_code == 1008 and second.agent_bytes == 0
    r1 = await first
    assert r1.agent_bytes > 0


@pytest.mark.asyncio
async def test_status_route_auth_rules(server, monkeypatch):
    base = f"{server.test_base}/vobiz/stream-status"
    call_uuid = str(uuid.uuid4())
    good_q = urlencode({"dir": "inbound", "token": vobiz_stream_token(TOKEN, call_uuid, "inbound")})
    session = MagicMock()
    server.active_sessions[call_uuid] = session
    form = {"CallUUID": call_uuid, "Event": "PlayedStream", "Name": "utt-1", "StreamID": "s"}
    async with aiohttp.ClientSession() as http:

        async def post(q: str, headers: dict[str, str]) -> int:
            async with http.post(f"{base}?{q}", data=form, headers=headers) as resp:
                return resp.status

        assert await post(urlencode({"dir": "inbound", "token": "0" * 32}), sign_headers(TOKEN, base)) == 403
        assert await post(good_q, sign_headers(TOKEN, base, broken=True)) == 403
        monkeypatch.setenv("VOBIZ_REQUIRE_SIGNATURE", "1")
        assert await post(good_q, {}) == 403
        session.handle_mark.assert_not_called()  # 11.5: failed authentication never changes anything
        headers = sign_headers(TOKEN, base)
        assert await post(good_q, headers) == 200
        session.handle_mark.assert_called_once_with({"name": "utt-1"})
        assert await post(good_q, headers) == 200  # replayed nonce: acknowledged, ignored
        assert session.handle_mark.call_count == 1
        monkeypatch.setenv("VOBIZ_REQUIRE_SIGNATURE", "0")
        assert await post(good_q, {}) == 200  # unsigned but valid per-call token
    server.active_sessions.pop(call_uuid, None)


# --- R8 / R9: scripts ----------------------------------------------------------------------------------------


def _load(name: str, rel: str) -> Any:
    path = os.path.join(os.path.dirname(__file__), "..", "..", rel)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize(
    "environ,ok",
    [
        ({"VOBIZ_TEST_TO_NUMBER": "+919000000001", "DIAL_ALLOWLIST": "+919000000001", "TELEPHONY_PROVIDER": "vobiz_stream"}, True),
        ({"VOBIZ_TEST_TO_NUMBER": "+919000000001", "DIAL_ALLOWLIST": "+919000000002", "TELEPHONY_PROVIDER": "vobiz_stream"}, False),
        ({"VOBIZ_TEST_TO_NUMBER": "+919000000001", "DIAL_ALLOWLIST": "+919000000001,+919000000002", "TELEPHONY_PROVIDER": "vobiz_stream"}, False),
        ({"VOBIZ_TEST_TO_NUMBER": "", "DIAL_ALLOWLIST": "+919000000001", "TELEPHONY_PROVIDER": "vobiz_stream"}, False),
        ({"VOBIZ_TEST_TO_NUMBER": "+919000000001", "DIAL_ALLOWLIST": "+919000000001", "TELEPHONY_PROVIDER": "mock"}, False),
    ],
)
def test_9_1_test_call_script_refuses(environ, ok):
    script = _load("vobiz_test_call", "scripts/vobiz_test_call.py")
    refusal = script.preflight(environ)
    assert (refusal is None) is ok
    if refusal:
        assert "+9190000" not in refusal  # numbers are never printed


def test_r9_readiness_vobiz_items(monkeypatch, capsys):
    lr = _load("live_readiness", "scripts/live_readiness.py")
    for v in lr.REQUIRED_VARS_VOBIZ:
        monkeypatch.setenv(v, "secret-value-xyz")
    monkeypatch.setenv("VOBIZ_FROM_NUMBER", "+918071387423")
    calls: list[str] = []

    def getter(url: str, headers: dict[str, str] | None = None, *a: Any, **k: Any) -> tuple[int, str]:
        calls.append(url)
        if url.endswith("/auth/me"):
            return 200, "{}"
        if "/balance/INR" in url:
            return 200, '{"available_balance": 24.5}'
        return 200, '{"items": [{"e164": "+918071387423"}]}'

    r = lr.Report()
    lr.check_vobiz_required_vars(r)
    lr.check_vobiz_login(r, False, getter)
    lr.check_vobiz_balance(r, False, getter)
    lr.check_vobiz_number(r, False, getter)
    out = capsys.readouterr().out
    assert r.failed == 0 and "Rs 24.50 available" in out
    assert "secret-value-xyz" not in out and "8071387423" not in out
    assert all("api/v1" in u for u in calls)

    r2 = lr.Report()
    lr.check_vobiz_login(r2, False, lambda *a, **k: (401, ""))
    lr.check_vobiz_balance(r2, False, lambda *a, **k: (200, '{"available_balance": 1.0}'))
    lr.check_vobiz_number(r2, False, lambda *a, **k: (200, '{"items": []}'))
    assert r2.failed == 3

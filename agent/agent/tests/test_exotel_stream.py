"""Unit and edge case tests for Exotel Voicebot WebSocket stream server and session.

Covers:
- R4: Turn detection and VAD parity with browser calls
- R8: Voice agent parity: TeluguVoiceAgent, normalizer, closing question filter
- Edge cases 9.1 - 9.15 from Prompt 10 specification
"""

import asyncio
import base64
import os
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from agent.api_client import ApiClient
from agent.exotel_stream.audio_io import (
    CHUNK_MULTIPLE,
    ExotelAudioInput,
    ExotelAudioOutput,
)
from agent.exotel_stream.server import MAX_MESSAGE_SIZE, ExotelStreamServer
from agent.exotel_stream.session import (
    ExotelStreamSession,
    normalize_from_phone,
)
from agent.main import TeluguVoiceAgent, filter_closing_questions
from agent.normalizer import normalize_telugu_speech
from agent.safety import SILENCE_PROMPT_TEXT, CallSafetyManager
from aiohttp import web
from livekit import rtc
from livekit.agents import tts
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

# ---------------------------------------------------------------------------
# Test Helpers and Mocks
# ---------------------------------------------------------------------------

class FakeWS:
    """Mock aiohttp WebSocketResponse for testing stream sessions."""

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


class FakeChunkedStream(tts.ChunkedStream):
    def __init__(self, tts_instance: tts.TTS, input_text: str, conn_options: Any) -> None:
        super().__init__(tts=tts_instance, input_text=input_text, conn_options=conn_options)

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        output_emitter.initialize(
            request_id="req1",
            sample_rate=8000,
            num_channels=1,
            mime_type="audio/pcm",
        )
        for _ in range(3):
            frame = rtc.AudioFrame(
                data=b"\x00\x00" * 160,
                sample_rate=8000,
                num_channels=1,
                samples_per_channel=160,
            )
            output_emitter.push(frame)
            await asyncio.sleep(0.01)


class FakeTTS(tts.TTS):
    def __init__(self, sample_rate: int = 8000) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=sample_rate,
            num_channels=1,
        )

    def synthesize(self, text: str, *args: Any, **kwargs: Any) -> tts.ChunkedStream:
        return FakeChunkedStream(
            tts=self,
            input_text=text,
            conn_options=kwargs.get("conn_options") or DEFAULT_API_CONNECT_OPTIONS,
        )


# ---------------------------------------------------------------------------
# 9.15: Phone Number Normalization
# ---------------------------------------------------------------------------

def test_9_15_phone_number_normalization():
    # 11 digits with leading 0
    assert normalize_from_phone("09876543210") == "+919876543210"
    # 10 digits
    assert normalize_from_phone("9876543210") == "+919876543210"
    # 12 digits starting with 91
    assert normalize_from_phone("919876543210") == "+919876543210"
    # E.164 already
    assert normalize_from_phone("+919876543210") == "+919876543210"
    # Formatted with spaces and dashes
    assert normalize_from_phone("098-765 43210") == "+919876543210"
    # Invalid strings
    assert normalize_from_phone("12345") is None
    assert normalize_from_phone("abcdefghij") is None
    assert normalize_from_phone("") is None
    assert normalize_from_phone(None) is None  # type: ignore


# ---------------------------------------------------------------------------
# R4 & R8: Parity with Browser Calls (TeluguVoiceAgent, VAD, Text Pipeline)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_r4_and_r8_stream_session_parity():
    """Proves R4 and R8: ExotelStreamSession uses TeluguVoiceAgent, matching turn settings,

    normalizer, and closing question filter.
    """
    ws = FakeWS()
    api_client = MagicMock(spec=ApiClient)
    api_client.stream_start = AsyncMock(
        return_value={
            "action": "accept",
            "direction": "inbound",
            "call_id": "call_stream_test",
            "lead_id": "lead_stream_test",
            "is_dnc": False,
            "context": {
                "system_prompt": "You are Maya.",
                "lead_name": "సురేష్",
                "company_name": "ఆరుణ్య డెవలపర్స్",
                "agent_name": "మాయ",
                "project": "వెన్నెల హైట్స్",
                "direction": "inbound",
            },
        }
    )
    api_client.save_lead_profile = AsyncMock()
    api_client.update_call_outcome = AsyncMock()

    fake_tts = FakeTTS(sample_rate=8000)
    fake_stt = MagicMock()
    fake_llm = MagicMock()

    session = ExotelStreamSession(
        ws=ws,
        stream_sid="stream_123",
        call_sid="call_sid_123",
        from_phone="+919876543210",
        to_phone="+918000000000",
        direction="inbound",
        api_client=api_client,
        tts_provider=fake_tts,
        stt_provider=fake_stt,
        llm_provider=fake_llm,
    )

    # Initialize agent session via handle_start
    start_payload = {
        "stream_sid": "stream_123",
        "call_sid": "call_sid_123",
        "from": "09876543210",
        "to": "+918000000000",
        "direction": "inbound",
    }
    await asyncio.wait_for(session.handle_start(start_payload), timeout=10.0)

    # R8.2: Agent must be an instance of TeluguVoiceAgent
    assert isinstance(session.agent, TeluguVoiceAgent)
    assert session.agent_session is not None

    # R4.1: Turn handling options match browser calls
    turn_handling = session.turn_handling
    assert turn_handling is not None
    # LiveKit's default cloud turn detector has no Telugu support and would hold every turn for max_delay
    assert turn_handling["turn_detection"] == "vad"
    assert turn_handling["endpointing"]["min_delay"] == 0.7
    assert turn_handling["endpointing"]["max_delay"] == 1.5
    assert turn_handling["interruption"]["min_words"] == 2
    assert turn_handling["interruption"]["min_duration"] == 0.6
    assert session.safety_manager is not None
    assert session.safety_manager.silence_timeout == 8.0

    # R8.3: Normalizer converts English real estate numbers/terms into Telugu words
    raw_reply = "2BHK flat 95 lakhs at 4 PM"
    normalized = normalize_telugu_speech(raw_reply)
    assert ("టూ బీహెచ్కే" in normalized or "రెండు బీహెచ్" in normalized)
    assert "తొంభై ఐదు లక్షలు" in normalized
    assert "సాయంత్రం నాలుగు గంటల" in normalized

    # R8.4: Closing question filtering on TeluguVoiceAgent
    stripped, count = filter_closing_questions(
        "మా ప్రాజెక్ట్ వివరాలు ఇవి. ఇంకేమైనా వివరాలు కావాలా అండి?"
    )
    assert "ఇంకేమైనా వివరాలు కావాలా అండి?" not in stripped
    assert count == 1

    session.close()


# ---------------------------------------------------------------------------
# Audio Output Edge Cases: 9.6, 9.7, 9.8, 9.9, 9.10, 9.11, 9.12
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_9_6_odd_byte_length_dropped():
    """9.6: Audio frame with odd byte length is dropped, does not crash."""
    input_sink = ExotelAudioInput(sample_rate=8000)
    # Push 3 bytes (odd length)
    input_sink.push_chunk(b"\x00\x00\x01")
    # Queue should be empty because odd chunk was rejected
    assert input_sink._queue.empty()

    # Valid chunk (320 bytes = 20ms)
    input_sink.push_chunk(b"\x00" * 320)
    assert not input_sink._queue.empty()
    frame = await asyncio.wait_for(input_sink.__anext__(), timeout=1.0)
    assert frame is not None
    assert len(bytes(frame.data)) == 320
    input_sink.close()


@pytest.mark.asyncio
async def test_9_7_chunk_buffering_min_size():
    """9.7: AudioOutput buffers < 3200 bytes until >= 3200 bytes."""
    sent_chunks: list[bytes] = []

    async def fake_send_media(chunk: bytes):
        sent_chunks.append(chunk)

    output = ExotelAudioOutput(
        send_media_fn=fake_send_media,
        send_mark_fn=AsyncMock(),
        send_clear_fn=AsyncMock(),
        chunk_bytes=3200,
        lead_ms=500,
    )

    # 1. Feed 2000 bytes (less than MIN_CHUNK_BYTES 3200)
    f1 = rtc.AudioFrame(data=b"\x00" * 2000, sample_rate=8000, num_channels=1, samples_per_channel=1000)
    await output.capture_frame(f1)
    await asyncio.sleep(0.05)
    # Should not have sent yet
    assert len(sent_chunks) == 0

    # 2. Feed additional 1200 bytes (total 3200 bytes)
    f2 = rtc.AudioFrame(data=b"\x00" * 1200, sample_rate=8000, num_channels=1, samples_per_channel=600)
    await output.capture_frame(f2)
    await asyncio.sleep(0.05)
    assert len(sent_chunks) == 1
    assert len(sent_chunks[0]) == 3200
    output.close()


@pytest.mark.asyncio
async def test_9_8_chunk_padding_multiple_320():
    """9.8: AudioOutput pads partial flush chunks to a multiple of 320 bytes and the 3,200-byte minimum."""
    sent_chunks: list[bytes] = []

    async def fake_send_media(chunk: bytes):
        sent_chunks.append(chunk)

    output = ExotelAudioOutput(
        send_media_fn=fake_send_media,
        send_mark_fn=AsyncMock(),
        send_clear_fn=AsyncMock(),
        chunk_bytes=3200,
        lead_ms=0,
    )

    # Feed 1000 bytes (not a multiple of 320)
    f1 = rtc.AudioFrame(data=b"\x00" * 1000, sample_rate=8000, num_channels=1, samples_per_channel=500)
    await output.capture_frame(f1)
    output.flush()
    await asyncio.sleep(0.35)  # lead_ms=0: a 200 ms chunk is paced to real time

    assert len(sent_chunks) == 1
    # 1000 bytes are padded with silence to 3200 (Exotel minimum chunk; 3200 % 320 == 0)
    assert len(sent_chunks[0]) == 3200
    assert len(sent_chunks[0]) % CHUNK_MULTIPLE == 0
    assert sent_chunks[0][:1000] == b"\x00" * 1000
    output.close()


@pytest.mark.asyncio
async def test_9_9_audio_pacing_lead_time():
    """9.9: AudioOutput paces chunks according to lead_ms ahead of real time."""
    send_times: list[float] = []

    async def fake_send_media(chunk: bytes):
        send_times.append(asyncio.get_event_loop().time())

    output = ExotelAudioOutput(
        send_media_fn=fake_send_media,
        send_mark_fn=AsyncMock(),
        send_clear_fn=AsyncMock(),
        chunk_bytes=3200,  # 200ms audio per chunk
        lead_ms=100,        # 100ms lead time
    )

    # Capture 2 frames of 3200 bytes (total 400ms audio)
    f1 = rtc.AudioFrame(data=b"\x00" * 3200, sample_rate=8000, num_channels=1, samples_per_channel=1600)
    f2 = rtc.AudioFrame(data=b"\x00" * 3200, sample_rate=8000, num_channels=1, samples_per_channel=1600)

    await output.capture_frame(f1)
    await output.capture_frame(f2)

    await asyncio.sleep(0.35)

    assert len(send_times) == 2
    delta = send_times[1] - send_times[0]
    assert delta >= 0.08  # Chunk 2 was delayed due to pacing
    output.close()


@pytest.mark.asyncio
async def test_9_10_mark_sent_and_resolved():
    """9.10: Mark sent after utterance, resolved on echo from Exotel."""
    sent_marks: list[str] = []

    async def fake_send_mark(name: str):
        sent_marks.append(name)

    output = ExotelAudioOutput(
        send_media_fn=AsyncMock(),
        send_mark_fn=fake_send_mark,
        send_clear_fn=AsyncMock(),
        lead_ms=0,
    )

    output._out_queue.put_nowait(("mark", "test_mark_echo"))
    await asyncio.sleep(0.05)
    assert "test_mark_echo" in sent_marks
    assert "test_mark_echo" in output._pending_marks

    # Echo back from Exotel
    output.handle_mark("test_mark_echo")
    await asyncio.sleep(0.05)
    assert "test_mark_echo" not in output._pending_marks
    output.close()


@pytest.mark.asyncio
async def test_9_11_mark_timeout_warning():
    """9.11: Mark not echoed within 5s logs warning and does not hang."""
    sent_marks: list[str] = []

    async def fake_send_mark(name: str):
        sent_marks.append(name)

    output = ExotelAudioOutput(
        send_media_fn=AsyncMock(),
        send_mark_fn=fake_send_mark,
        send_clear_fn=AsyncMock(),
        lead_ms=0,
    )

    orig_wait_for = asyncio.wait_for

    async def fake_wait_for(fut, timeout):
        if timeout == 5.0:
            if asyncio.iscoroutine(fut):
                fut.close()
            raise asyncio.TimeoutError()
        return await orig_wait_for(fut, timeout)

    with patch("agent.exotel_stream.audio_io.asyncio.wait_for", side_effect=fake_wait_for):
        output._out_queue.put_nowait(("mark", "test_mark_timeout"))
        await asyncio.sleep(0.05)
        assert "test_mark_timeout" not in output._pending_marks

    output.close()


@pytest.mark.asyncio
async def test_9_12_caller_interruption_clear_event():
    """9.12: Caller interrupts -> clear event sent, pending buffer cleared, on_interruption fired."""
    clear_sent = False
    interruption_fired = False

    async def fake_clear():
        nonlocal clear_sent
        clear_sent = True

    def on_interruption():
        nonlocal interruption_fired
        interruption_fired = True

    output = ExotelAudioOutput(
        send_media_fn=AsyncMock(),
        send_mark_fn=AsyncMock(),
        send_clear_fn=fake_clear,
        on_interruption_fn=on_interruption,
        lead_ms=0,
    )

    # Push frames to buffer
    f = rtc.AudioFrame(data=b"\x00" * 2000, sample_rate=8000, num_channels=1, samples_per_channel=1000)
    await output.capture_frame(f)

    # Trigger clear buffer (barge-in)
    output.clear_buffer()
    await asyncio.sleep(0.05)

    assert clear_sent is True
    assert interruption_fired is True
    assert len(output._buffer) == 0
    output.close()


# ---------------------------------------------------------------------------
# Server Edge Cases: 9.2, 9.3, 9.4, 9.5
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_9_2_invalid_token_handshake():
    """9.2: Invalid token on handshake returns 401."""
    with patch.dict(os.environ, {"EXOTEL_API_KEY": "valid_key", "EXOTEL_API_TOKEN": "valid_token"}):
        server = ExotelStreamServer(host="127.0.0.1", port=9988)
        mock_request = MagicMock()
        mock_request.headers = {"Authorization": "Basic " + base64.b64encode(b"wrong:token").decode()}
        resp = await server.handle_stream(mock_request)
        assert isinstance(resp, web.Response)
        assert resp.status == 401


@pytest.mark.asyncio
async def test_9_3_server_concurrency_limit():
    """9.3 (updated by Prompt 21 R5/9.10): a stream arriving when the server is at
    MAX_CONCURRENT_CALLS hears a short apology and is closed with 1000 (not 1013, which
    tells Exotel to retry)."""
    import aiohttp

    server = ExotelStreamServer(host="127.0.0.1", port=0, max_concurrent_calls=1, fake_providers=True)
    server.authenticate_request = MagicMock(return_value=True)
    server.active_sessions["call_existing"] = MagicMock()
    await server.start()
    port = server._site._server.sockets[0].getsockname()[1]
    try:
        async with aiohttp.ClientSession() as http:
            async with http.ws_connect(f"http://127.0.0.1:{port}/exotel/stream") as ws:
                await ws.send_json({"event": "connected"})
                await ws.send_json(
                    {
                        "event": "start",
                        "sequence_number": "1",
                        "stream_sid": "MZcap",
                        "start": {"stream_sid": "MZcap", "call_sid": "CAcap", "from": "+919876543210", "to": "+918047491899"},
                    }
                )
                media_bytes = 0
                marks = 0
                async for msg in ws:
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        break
                    data = msg.json()
                    if data["event"] == "media":
                        media_bytes += len(base64.b64decode(data["media"]["payload"]))
                    elif data["event"] == "mark":
                        marks += 1
                        await ws.send_json({"event": "mark", "stream_sid": "MZcap", "mark": data["mark"]})
                assert media_bytes >= 3200
                assert marks == 1
                assert ws.close_code == 1000
        assert "CAcap" not in server.active_sessions
    finally:
        server.active_sessions.clear()
        await server.stop()


@pytest.mark.asyncio
async def test_9_4_max_message_size_configuration():
    """9.4: A message larger than 256 KB closes the stream with 1009."""
    import aiohttp

    assert MAX_MESSAGE_SIZE == 256 * 1024
    server = ExotelStreamServer(host="127.0.0.1", port=0, fake_providers=True)
    server.authenticate_request = MagicMock(return_value=True)
    await server.start()
    port = server._site._server.sockets[0].getsockname()[1]
    try:
        async with aiohttp.ClientSession() as http:
            async with http.ws_connect(f"http://127.0.0.1:{port}/exotel/stream") as ws:
                await ws.send_str('{"event": "media", "media": {"payload": "' + "A" * (MAX_MESSAGE_SIZE + 10) + '"}}')
                msg = await asyncio.wait_for(ws.receive(), timeout=5.0)
                assert msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING)
                assert ws.close_code == 1009
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_9_5_duplicate_call_sid():
    """9.5: Duplicate call_sid already active receives close 1008."""
    server = ExotelStreamServer(
        host="127.0.0.1",
        port=9988,
        max_concurrent_calls=10,
    )
    server.authenticate_request = MagicMock(return_value=True)

    server.active_sessions["call_dup_123"] = MagicMock()

    mock_request = MagicMock()
    mock_request.headers = {}
    mock_request.query = {"CallSid": "call_dup_123"}

    with patch("agent.exotel_stream.server.web.WebSocketResponse") as mock_ws_cls:
        mock_ws = AsyncMock()
        mock_ws.prepare = AsyncMock()
        mock_ws.close = AsyncMock()
        mock_ws_cls.return_value = mock_ws

        await server.handle_stream(mock_request)
        mock_ws.close.assert_called_with(code=1008, message=b"Duplicate call_sid")


# ---------------------------------------------------------------------------
# Session Edge Cases: 9.1, 9.13, 9.14
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_9_13_silence_prompt_after_8s():
    """9.13: Caller silent for 8 seconds triggers silence prompt."""
    spoken_messages = []

    async def mock_say(text: str):
        spoken_messages.append(text)

    fake_now = [1000.0]

    manager = CallSafetyManager(
        call_id="call_9_13_test",
        say_fnc=mock_say,
        end_call_fnc=AsyncMock(),
        silence_timeout=8.0,
        time_fn=lambda: fake_now[0],
        check_interval=0.01,
    )
    manager.start()

    # Advance time by 8.5s silence
    fake_now[0] += 8.5
    await asyncio.sleep(0.05)

    assert spoken_messages == [SILENCE_PROMPT_TEXT]
    manager.stop()


class EchoingFakeWS(FakeWS):
    """FakeWS that echoes mark events back to the session, as Exotel does after playback."""

    def __init__(self) -> None:
        super().__init__()
        self.session: Any = None

    async def send_str(self, data: str) -> None:
        await super().send_str(data)
        import json

        msg = json.loads(data)
        if msg.get("event") == "mark" and self.session is not None:
            asyncio.get_running_loop().call_soon(self.session.handle_mark, msg["mark"])


def _sent_media_sizes(ws: FakeWS) -> list[int]:
    import json

    sizes = []
    for raw in ws.sent_messages:
        msg = json.loads(raw)
        if msg.get("event") == "media":
            sizes.append(len(base64.b64decode(msg["media"]["payload"])))
    return sizes


@pytest.mark.asyncio
async def test_9_14_dnc_caller_apology_and_close():
    """9.14: Caller number on DNC list -> API answers reject_dnc (it records outcome 'dnc'),
    the session plays the apology (no greeting) and closes with 1000."""
    ws = EchoingFakeWS()
    api_client = MagicMock(spec=ApiClient)
    api_client.stream_start = AsyncMock(
        return_value={
            "action": "reject_dnc",
            "direction": "inbound",
            "call_id": "call_dnc_123",
            "lead_id": "lead_dnc_123",
            "is_dnc": True,
            "context": None,
        }
    )
    api_client.update_call_outcome = AsyncMock()

    session = ExotelStreamSession(ws=ws, api_client=api_client, tts_provider=FakeTTS())
    ws.session = session

    await asyncio.wait_for(
        session.handle_start(
            {
                "stream_sid": "stream_dnc",
                "call_sid": "call_dnc",
                "from": "+919876543210",
                "to": "+918000000000",
            }
        ),
        timeout=10.0,
    )
    assert session._reject_task is not None
    await asyncio.wait_for(session._reject_task, timeout=10.0)

    sizes = _sent_media_sizes(ws)
    assert sizes, "apology audio was sent"
    assert all(n >= 3200 and n % 320 == 0 for n in sizes)
    assert session.agent_session is None  # no greeting
    assert session.reject_reason == "dnc"
    assert session._finalized is True
    api_client.update_call_outcome.assert_not_called()  # outcome recorded by the API

    assert ws.closed is True
    assert ws.close_code == 1000
    assert b"dnc" in (ws.close_message or b"")


@pytest.mark.asyncio
async def test_9_1_valid_call_lifecycle_stop_event():
    """9.1: Valid call lifecycle: start -> handle_stop -> finalized with completed/caller_hung_up."""
    ws = FakeWS()
    api_client = MagicMock(spec=ApiClient)
    api_client.stream_start = AsyncMock(
        return_value={
            "action": "accept",
            "direction": "inbound",
            "call_id": "call_life_123",
            "lead_id": "lead_life_123",
            "is_dnc": False,
            "context": {"system_prompt": "Prompt"},
        }
    )
    api_client.save_lead_profile = AsyncMock()
    api_client.update_call_outcome = AsyncMock()

    session = ExotelStreamSession(
        ws=ws,
        api_client=api_client,
        tts_provider=FakeTTS(),
        stt_provider=MagicMock(),
        llm_provider=MagicMock(),
    )

    await session.handle_start({
        "stream_sid": "stream_life",
        "call_sid": "call_life",
        "from": "+919876543210",
        "to": "+918000000000",
        "direction": "inbound",
    })

    # Stop event from Exotel (hangup)
    await session.handle_stop({"reason": "callended"})

    assert ws.closed is True
    assert ws.close_code == 1000
    api_client.update_call_outcome.assert_called()
    called_outcome = api_client.update_call_outcome.call_args[0][1]["outcome"]
    assert called_outcome in ("caller_hung_up", "completed")


# ---------------------------------------------------------------------------
# R2: Contract Tests against Official Exotel Documentation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_exotel_contract_incoming_events():
    """R2: Verifies incoming JSON event parsing against official Exotel contract."""

    ws = FakeWS()
    api_client = MagicMock(spec=ApiClient)
    api_client.stream_start = AsyncMock(
        return_value={
            "action": "accept",
            "direction": "inbound",
            "call_id": "call_contract_1",
            "lead_id": "lead_contract_1",
            "is_dnc": False,
            "context": {"system_prompt": "Prompt"},
        }
    )
    api_client.log_call_event = AsyncMock()
    api_client.update_call_outcome = AsyncMock()
    api_client.save_lead_profile = AsyncMock()

    session = ExotelStreamSession(
        ws=ws,
        api_client=api_client,
        tts_provider=FakeTTS(),
        stt_provider=MagicMock(),
        llm_provider=MagicMock(),
    )

    # 1. Start event with nested custom_parameters according to Exotel docs
    start_payload = {
        "stream_sid": "stream_contract_123",
        "account_sid": "acc_123",
        "call_sid": "call_contract_123",
        "from": "09876543210",
        "to": "+918000000000",
        "direction": "inbound",
        "custom_parameters": {
            "CustomField": "test_contract_lead",
        },
        "media_format": {
            "encoding": "audio/x-mulaw",
            "sample_rate": 8000,
            "channels": 1,
        },
    }
    await session.handle_start(start_payload)
    assert session.custom_field == "test_contract_lead"
    assert session.call_sid == "call_contract_123"
    api_client.stream_start.assert_called_with(
        call_sid="call_contract_123",
        stream_sid="stream_contract_123",
        from_phone="09876543210",
        to_phone="+918000000000",
        custom_parameters={"CustomField": "test_contract_lead"},
        link_wait_seconds=5.0,
    )

    # 2. Media event: payload base64
    media_payload = {
        "chunk": "1",
        "timestamp": "1610000000",
        "payload": base64.b64encode(b"\x00" * 320).decode("ascii"),
    }
    await session.handle_media(media_payload)
    assert session.audio_input is not None
    assert not session.audio_input._queue.empty()

    # 3. Mark event: name
    mark_payload = {"name": "utterance_contract_mark"}
    session.handle_mark(mark_payload)

    # 4. DTMF event: digit, duration
    dtmf_payload = {"digit": "5", "duration": "100"}
    await session.handle_dtmf(dtmf_payload)
    api_client.log_call_event.assert_called_with("call_contract_1", "dtmf", {"digit": "5"})

    # 5. Stop event: callended
    stop_payload = {"account_sid": "acc_123", "call_sid": "call_contract_123", "reason": "callended"}
    await session.handle_stop(stop_payload)
    assert ws.closed is True
    assert ws.close_code == 1000
    api_client.update_call_outcome.assert_called_with(
        "call_contract_1",
        {"status": "completed", "outcome": "caller_hung_up", "duration_seconds": pytest.approx(1, abs=3)},
    )


@pytest.mark.asyncio
async def test_exotel_contract_outgoing_events():
    """R2: Verifies outgoing JSON schemas for media, mark, and clear events."""
    import json

    ws = FakeWS()
    session = ExotelStreamSession(
        ws=ws,
        stream_sid="stream_out_test",
        call_sid="call_out_test",
    )

    # 1. Outgoing media event
    raw_pcm = b"\x01\x02" * 160
    await session.send_media_chunk(raw_pcm)
    assert len(ws.sent_messages) == 1
    media_msg = json.loads(ws.sent_messages[-1])
    assert media_msg["event"] == "media"
    assert media_msg["stream_sid"] == "stream_out_test"
    assert "media" in media_msg
    assert "payload" in media_msg["media"]
    assert base64.b64decode(media_msg["media"]["payload"]) == raw_pcm

    # 2. Outgoing mark event
    await session.send_mark("utterance_out_mark")
    assert len(ws.sent_messages) == 2
    mark_msg = json.loads(ws.sent_messages[-1])
    assert mark_msg["event"] == "mark"
    assert mark_msg["stream_sid"] == "stream_out_test"
    assert mark_msg["mark"]["name"] == "utterance_out_mark"

    # 3. Outgoing clear event
    await session.send_clear()
    assert len(ws.sent_messages) == 3
    clear_msg = json.loads(ws.sent_messages[-1])
    assert clear_msg["event"] == "clear"
    assert clear_msg["stream_sid"] == "stream_out_test"


# ---------------------------------------------------------------------------
# R8: Unawaited Voice Task and Hangup Teardown Verification
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_r8_caller_hangup_during_agent_speech_cancels_all_tasks():
    """R8.5: A caller hangs up during agent speech (stop event 'callended').
    After the session closes, 0 voice tasks are still running and 0 voice requests are open.
    """
    class SlowChunkedStream(tts.ChunkedStream):
        def __init__(self, tts_instance: Any, input_text: str, conn_options: Any, counter: Any) -> None:
            super().__init__(tts=tts_instance, input_text=input_text, conn_options=conn_options)
            self._counter = counter

        async def _run(self, output_emitter: tts.AudioEmitter) -> None:
            self._counter["active_requests"] += 1
            try:
                output_emitter.initialize(
                    request_id="slow_req",
                    sample_rate=8000,
                    num_channels=1,
                    mime_type="audio/pcm",
                )
                for _ in range(25):
                    await asyncio.sleep(0.05)
                    frame = rtc.AudioFrame(
                        data=b"\x00\x00" * 160,
                        sample_rate=8000,
                        num_channels=1,
                        samples_per_channel=160,
                    )
                    output_emitter.push(frame)
            finally:
                self._counter["active_requests"] -= 1

    class SlowTTS(tts.TTS):
        def __init__(self) -> None:
            super().__init__(
                capabilities=tts.TTSCapabilities(streaming=False),
                sample_rate=8000,
                num_channels=1,
            )
            self.counter = {"active_requests": 0}

        def synthesize(self, text: str, *args: Any, **kwargs: Any) -> tts.ChunkedStream:
            return SlowChunkedStream(
                tts_instance=self,
                input_text=text,
                conn_options=kwargs.get("conn_options") or DEFAULT_API_CONNECT_OPTIONS,
                counter=self.counter,
            )

    slow_tts = SlowTTS()
    ws = FakeWS()
    api_client = MagicMock(spec=ApiClient)
    api_client.stream_start = AsyncMock(
        return_value={
            "action": "accept",
            "direction": "inbound",
            "call_id": "call_r8_hangup",
            "lead_id": "lead_r8_hangup",
            "is_dnc": False,
            "context": {"system_prompt": "Prompt for R8 test"},
        }
    )
    api_client.update_call_outcome = AsyncMock()
    api_client.save_lead_profile = AsyncMock()

    session = ExotelStreamSession(
        ws=ws,
        api_client=api_client,
        tts_provider=slow_tts,
        stt_provider=MagicMock(),
        llm_provider=MagicMock(),
    )

    # 1. Start session (begins speaking initial greeting)
    await session.handle_start({
        "stream_sid": "stream_r8_test",
        "call_sid": "call_r8_hangup",
        "from": "+919876543210",
        "to": "+918000000000",
        "direction": "inbound",
    })

    # 2. Allow speech to start playing
    await asyncio.sleep(0.15)
    assert session._greeting_task is not None
    assert not session._greeting_task.done()

    # 3. Caller hangs up while agent is speaking
    await session.handle_stop({"reason": "callended"})

    # 4. Verify clean shutdown
    assert ws.closed is True
    assert ws.close_code == 1000
    assert session._closed is True
    assert session._running is False

    # 5. Assert greeting task is done/cancelled
    assert session._greeting_task.done() is True

    # 6. Assert 0 speech tasks still running in agent session
    if session.agent_session and hasattr(session.agent_session, "_activity"):
        activity = session.agent_session._activity
        if activity:
            active_speech_tasks = [t for t in getattr(activity, "_speech_tasks", []) if not t.done()]
            assert len(active_speech_tasks) == 0

    # 7. Assert 0 active TTS requests remain open
    assert slow_tts.counter["active_requests"] == 0


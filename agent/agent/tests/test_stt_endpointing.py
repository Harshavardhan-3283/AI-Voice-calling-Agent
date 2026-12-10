"""Speech-to-text endpointing: with STT_ENDPOINTING=manual our Silero VAD ends the caller's turn and the flush
asks Sarvam for the final transcript at once (in "vad" mode a flush only empties the local audio buffer)."""

import asyncio
import json
from unittest.mock import MagicMock, patch

import pytest
from agent.providers.sarvam import SarvamSTTProvider
from livekit import rtc
from livekit.plugins import sarvam
from livekit.plugins.sarvam.stt_streaming import RealtimeSpeechStream


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("STT_ENGINE", "STT_ENDPOINTING", "STT_LANGUAGE"):
        monkeypatch.delenv(name, raising=False)


def test_default_is_saaras_v4():
    with patch("livekit.plugins.sarvam.STT") as mock_stt:
        SarvamSTTProvider(api_key="fake").create_stt(language="te-IN", sample_rate=8000)
    kwargs = mock_stt.call_args.kwargs
    assert kwargs["model"] == "saaras:v4"
    assert kwargs["language"] == "te-IN"
    assert kwargs["mode"] == "transcribe"
    assert kwargs["flush_signal"] is True
    assert kwargs["high_vad_sensitivity"] is True
    assert kwargs["sample_rate"] == 8000


def test_realtime_engine_keeps_vad_endpointing(monkeypatch):
    monkeypatch.setenv("STT_ENGINE", "realtime")
    with patch("livekit.plugins.sarvam.STTRealtime") as mock_stt:
        SarvamSTTProvider(api_key="fake").create_stt(language="te-IN", sample_rate=8000)
    kwargs = mock_stt.call_args.kwargs
    assert kwargs["endpointing"] == "vad"
    assert kwargs["sample_rate"] == 8000
    assert "vad_min_silence_ms" in kwargs


def test_manual_endpointing_drops_sarvam_vad_settings(monkeypatch):
    monkeypatch.setenv("STT_ENGINE", "realtime")
    monkeypatch.setenv("STT_ENDPOINTING", "manual")
    with patch("livekit.plugins.sarvam.STTRealtime") as mock_stt:
        SarvamSTTProvider(api_key="fake").create_stt(language="te-IN", sample_rate=8000)
    kwargs = mock_stt.call_args.kwargs
    assert kwargs["endpointing"] == "manual"
    assert "vad_min_silence_ms" not in kwargs and "vad_min_speech_ms" not in kwargs


def test_bad_endpointing_value_fails_at_startup(monkeypatch):
    monkeypatch.setenv("STT_ENGINE", "realtime")
    monkeypatch.setenv("STT_ENDPOINTING", "server")
    with pytest.raises(ValueError, match="STT_ENDPOINTING"):
        SarvamSTTProvider(api_key="fake").create_stt(language="te-IN", sample_rate=8000)


def test_v4_engine_uses_saaras_v4_with_flush(monkeypatch):
    monkeypatch.setenv("STT_ENGINE", "v4")
    with patch("livekit.plugins.sarvam.STT") as mock_stt:
        SarvamSTTProvider(api_key="fake").create_stt(language="te-IN", sample_rate=8000)
    kwargs = mock_stt.call_args.kwargs
    assert kwargs["model"] == "saaras:v4"
    assert kwargs["flush_signal"] is True
    assert kwargs["high_vad_sensitivity"] is True
    assert kwargs["mode"] == "transcribe"


class _FakeWS:
    def __init__(self) -> None:
        self.sent: list = []
        self.closed = False
        self._closed_event = asyncio.Event()

    async def send_str(self, data: str) -> None:
        self.sent.append(json.loads(data))

    async def send_bytes(self, data: bytes) -> None:
        self.sent.append(len(data))

    async def receive(self):
        await self._closed_event.wait()
        msg = MagicMock()
        msg.type = __import__("aiohttp").WSMsgType.CLOSED
        return msg

    async def close(self) -> None:
        self.closed = True
        self._closed_event.set()


@pytest.mark.asyncio
@pytest.mark.parametrize("endpointing, expect_speech_end", [("manual", True), ("vad", False)])
async def test_flush_sends_speech_end_only_in_manual_mode(endpointing, expect_speech_end):
    ws = _FakeWS()

    async def _connect(self):
        return ws

    with patch.object(RealtimeSpeechStream, "_connect_ws", _connect):
        stt_inst = sarvam.STTRealtime(
            language="te-IN", endpointing=endpointing, sample_rate=8000, api_key="fake", http_session=MagicMock()
        )
        stream = stt_inst.stream()
        frame = rtc.AudioFrame(data=b"\x01\x00" * 1600, sample_rate=8000, num_channels=1, samples_per_channel=1600)
        stream.push_frame(frame)
        stream.flush()
        for _ in range(50):
            await asyncio.sleep(0.01)
            if any(isinstance(m, dict) and m.get("event") == "speech_end" for m in ws.sent):
                break
        await stream.aclose()

    events = [m.get("event") for m in ws.sent if isinstance(m, dict)]
    assert any(isinstance(m, int) for m in ws.sent)  # the audio went out
    assert ("speech_end" in events) is expect_speech_end
    if expect_speech_end:
        assert events.index("speech_start") < events.index("speech_end")


def test_realtime_auto_detect_maps_unknown_to_auto(monkeypatch):
    monkeypatch.setenv("STT_ENGINE", "realtime")
    stt_inst = SarvamSTTProvider(api_key="fake").create_stt(language="unknown", sample_rate=8000)
    assert stt_inst._opts.language == "auto"


def test_v4_auto_detect_maps_auto_to_unknown(monkeypatch):
    monkeypatch.setenv("STT_ENGINE", "v4")
    stt_inst = SarvamSTTProvider(api_key="fake").create_stt(language="auto", sample_rate=8000)
    assert stt_inst._opts.language == "unknown"

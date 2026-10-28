"""Live transcript and call recording in the shared stream session (Prompt 26 R3, R4)."""

import asyncio
import json
import logging
import time
import wave
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pytest
from agent.api_client import ApiClient
from agent.exotel_stream import recorder as recorder_mod
from agent.exotel_stream.recorder import AGENT, BYTES_PER_SECOND, CUSTOMER, CallRecorder
from agent.exotel_stream.session import (
    RECORDING_NOTICE_TEXT,
    ExotelStreamSession,
    insert_recording_notice,
)
from agent.exotel_stream.transcript_writer import TranscriptWriter
from agent.main import get_greeting_text
from livekit import rtc
from livekit.agents import tts
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

FRAME = 320  # 20 ms at 8 kHz 16-bit mono


@pytest.fixture(autouse=True)
def _no_paid_services(monkeypatch: pytest.MonkeyPatch) -> None:
    """No Sarvam request from these tests (the greeting transliterates Latin names through Sarvam)."""
    monkeypatch.setenv("SARVAM_API_KEY", "")


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


def tone(n_bytes: int, value: int = 8000) -> bytes:
    return np.full(n_bytes // 2, value, dtype="<i2").tobytes()


def read_stereo(path: Path) -> tuple[wave._wave_params, np.ndarray, np.ndarray]:
    with wave.open(str(path), "rb") as w:
        params = w.getparams()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    return params, data[0::2], data[1::2]


# ---------------------------------------------------------------------------
# R4: recorder
# ---------------------------------------------------------------------------


def test_channel_alignment_with_known_delay(tmp_path: Path) -> None:
    """Agent audio that starts 500 ms after the customer lands 500 ms later on the right channel."""
    clock = FakeClock()
    rec = CallRecorder("align", directory=tmp_path, fmt="wav", clock=clock)
    for i in range(100):  # 2 s of customer audio, 20 ms frames
        if i == 25:
            pass
        rec.write(CUSTOMER, tone(FRAME, 1000))
        if i >= 25:  # agent starts at 500 ms
            rec.write(AGENT, tone(FRAME, 2000))
        clock.advance(0.02)
    meta = rec.finish()
    assert meta is not None
    _, left, right = read_stereo(tmp_path / meta["path"])
    first_left = int(np.argmax(left != 0)) / 8000
    first_right = int(np.argmax(right != 0)) / 8000
    assert abs(first_left - 0.0) <= 0.1
    assert abs(first_right - 0.5) <= 0.1  # aligned within 100 ms
    # customer on the left, agent on the right
    assert set(np.unique(left)) <= {0, 1000}
    assert set(np.unique(right)) <= {0, 2000}


def test_silence_padding_for_a_gap(tmp_path: Path) -> None:
    """A frame that arrives behind its position is preceded by silence on that channel only."""
    clock = FakeClock()
    rec = CallRecorder("gap", directory=tmp_path, fmt="wav", clock=clock)
    for _ in range(10):  # 0-200 ms
        rec.write(CUSTOMER, tone(FRAME))
        clock.advance(0.02)
    clock.advance(0.4)  # nothing for 400 ms
    for _ in range(10):  # 600-800 ms
        rec.write(CUSTOMER, tone(FRAME))
        clock.advance(0.02)
    meta = rec.finish()
    assert meta is not None
    _, left, right = read_stereo(tmp_path / meta["path"])
    assert len(left) == pytest.approx(0.8 * 8000, abs=8)
    assert np.all(left[1600:4800] == 0)  # 200-600 ms padded with silence
    assert np.all(left[4800:6400] != 0)
    assert np.all(right == 0)


def test_small_jitter_is_not_padded(tmp_path: Path) -> None:
    clock = FakeClock()
    rec = CallRecorder("jitter", directory=tmp_path, fmt="wav", clock=clock)
    for i in range(50):
        clock.advance(0.02 + (0.015 if i % 2 else -0.015))
        rec.write(CUSTOMER, tone(FRAME))
    meta = rec.finish()
    assert meta is not None
    _, left, _ = read_stereo(tmp_path / meta["path"])
    assert np.all(left != 0)


def test_valid_stereo_wav_and_temp_files_removed(tmp_path: Path) -> None:
    clock = FakeClock()
    rec = CallRecorder("call-uuid", directory=tmp_path, fmt="wav", clock=clock)
    rec.write(CUSTOMER, tone(1600))
    rec.write(AGENT, tone(3200))
    meta = rec.finish()
    assert meta == {
        "path": "call-uuid.wav",
        "format": "wav",
        "duration_ms": 200,
        "size_bytes": (tmp_path / "call-uuid.wav").stat().st_size,
        "channels": 2,
    }
    params, left, right = read_stereo(tmp_path / "call-uuid.wav")
    assert (params.nchannels, params.sampwidth, params.framerate) == (2, 2, 8000)
    assert len(left) == len(right) == 1600
    assert sorted(p.name for p in tmp_path.iterdir()) == ["call-uuid.wav"]


def test_discard_deletes_everything(tmp_path: Path) -> None:
    rec = CallRecorder("gone", directory=tmp_path, fmt="wav", clock=FakeClock())
    rec.write(CUSTOMER, tone(FRAME))
    rec.discard()
    assert list(tmp_path.iterdir()) == []
    rec.write(CUSTOMER, tone(FRAME))  # after discard: ignored, no error


def test_write_failure_never_raises(tmp_path: Path) -> None:
    rec = CallRecorder("broken", directory=tmp_path, fmt="wav", clock=FakeClock())
    rec._files[CUSTOMER].close()
    rec.write(CUSTOMER, tone(FRAME))  # closed file -> recording disabled, no exception
    assert rec.failed is True
    assert rec.finish() is None
    assert list(tmp_path.iterdir()) == []


def test_mp3_requires_ffmpeg(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RECORDING_FORMAT", "mp3")
    monkeypatch.setattr(recorder_mod.shutil, "which", lambda _name: None)
    assert recorder_mod.recording_format() == "wav"
    monkeypatch.setattr(recorder_mod.shutil, "which", lambda _name: "/usr/bin/ffmpeg")
    assert recorder_mod.recording_format() == "mp3"
    monkeypatch.setenv("RECORDING_FORMAT", "wav")
    assert recorder_mod.recording_format() == "wav"


def test_recordings_dir_defaults_to_repo_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RECORDINGS_DIR", raising=False)
    assert recorder_mod.recordings_dir() == recorder_mod.REPO_ROOT / "recordings"
    monkeypatch.setenv("RECORD_CALLS", "false")
    assert recorder_mod.recording_enabled() is False
    monkeypatch.setenv("RECORD_CALLS", "true")
    assert recorder_mod.recording_enabled() is True


# ---------------------------------------------------------------------------
# 2.7: recording notice placement
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("source", ["website", "inbound", "callback", "facebook", ""])
def test_recording_notice_right_after_ai_disclosure(source: str) -> None:
    ctx = {"lead_source": source, "lead_name": "రవి", "direction": "inbound" if source == "inbound" else "outbound"}
    greeting = get_greeting_text(ctx)
    with_notice = insert_recording_notice(greeting)
    disclosure_end = with_notice.index("అసిస్టెంట్ని.") + len("అసిస్టెంట్ని.")
    assert with_notice[disclosure_end:].lstrip().startswith(RECORDING_NOTICE_TEXT)
    assert with_notice.replace(" " + RECORDING_NOTICE_TEXT, "", 1) == greeting
    # The AI disclosure is still in the first sentence(s), before the notice
    assert with_notice.index("ఏఐ అసిస్టెంట్ని") < with_notice.index(RECORDING_NOTICE_TEXT)


def test_recording_notice_for_custom_template() -> None:
    assert insert_recording_notice("Hello, I am an AI assistant. How are you?") == (
        f"Hello, I am an AI assistant. {RECORDING_NOTICE_TEXT} How are you?"
    )
    assert insert_recording_notice("no sentence end") == f"no sentence end {RECORDING_NOTICE_TEXT}"


# ---------------------------------------------------------------------------
# R3: transcript writer
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_transcript_writer_writes_turns_in_order() -> None:
    api = MagicMock()
    api.save_transcript_turns = AsyncMock(return_value=True)
    w = TranscriptWriter("call-1", api, t0_wall=100.0)
    w.add_turn("agent", "నమస్తే అండి", started_at=100.5, ended_at=102.0)
    w.add_turn("customer", "చెప్పండి", started_at=103.0, ended_at=104.25)
    w.add_turn("agent", "  ", started_at=105.0)  # empty: ignored
    w.add_turn("agent", "సరే", started_at=105.0, ended_at=105.4, interrupted=True)
    await w.aclose()
    sent = [t for call in api.save_transcript_turns.call_args_list for t in call.args[1]]
    assert [t["seq"] for t in sent] == [1, 2, 3]
    assert sent[0] == {
        "seq": 1,
        "speaker": "agent",
        "text": "నమస్తే అండి",
        "started_ms": 500,
        "ended_ms": 2000,
        "interrupted": False,
    }
    assert sent[1]["speaker"] == "customer" and sent[1]["ended_ms"] == 4250
    assert sent[2]["interrupted"] is True


@pytest.mark.asyncio
async def test_transcript_writer_queue_full_drops_oldest(caplog: pytest.LogCaptureFixture) -> None:
    gate = asyncio.Event()
    api = MagicMock()

    async def slow_save(_call_id: str, turns: list[dict[str, Any]]) -> bool:
        await gate.wait()
        return True

    api.save_transcript_turns = AsyncMock(side_effect=slow_save)
    w = TranscriptWriter("call-full", api, t0_wall=0.0, max_queue=3, batch_size=1)
    w.add_turn("agent", "t1")
    await asyncio.sleep(0.01)  # t1 is in flight
    with caplog.at_level(logging.WARNING, logger="voice_agent.exotel_stream.transcript"):
        for i in range(2, 7):
            w.add_turn("customer", f"t{i}")
    assert w.dropped == 2
    assert "call=call-full writer queue full: dropped the oldest turn" in caplog.text
    assert "t4" not in caplog.text  # turn text is never logged
    gate.set()
    await w.aclose()
    written = [t["text"] for call in api.save_transcript_turns.call_args_list for t in call.args[1]]
    assert written == ["t1", "t4", "t5", "t6"]


@pytest.mark.asyncio
async def test_transcript_write_failure_warns_and_continues(caplog: pytest.LogCaptureFixture) -> None:
    api = MagicMock()
    api.save_transcript_turns = AsyncMock(side_effect=[False, RuntimeError("down"), True])
    w = TranscriptWriter("call-fail", api, t0_wall=0.0, batch_size=1)
    with caplog.at_level(logging.WARNING, logger="voice_agent.exotel_stream.transcript"):
        for i in range(3):
            w.add_turn("agent", f"x{i}")
            await asyncio.sleep(0.01)
        await w.aclose()
    assert w.failed_writes == 2
    assert caplog.text.count("call=call-fail") >= 2


@pytest.mark.asyncio
async def test_audio_loop_overhead_under_5_ms(tmp_path: Path) -> None:
    """R3.4 / 5.2: per-frame cost of the recording taps and per-turn cost of queueing a transcript turn."""
    api = MagicMock()
    api.save_transcript_turns = AsyncMock(return_value=True)
    w = TranscriptWriter("perf", api, t0_wall=time.time())
    worst_turn = 0.0
    for i in range(200):
        t0 = time.perf_counter()
        w.add_turn("agent" if i % 2 else "customer", "ఈ ప్రాజెక్ట్ గురించి చెప్పండి అండి " * 4)
        worst_turn = max(worst_turn, time.perf_counter() - t0)
    await w.aclose()

    rec = CallRecorder("perf", directory=tmp_path, fmt="wav")
    frame = tone(FRAME)
    worst_frame = 0.0
    cpu0 = time.process_time()
    for _ in range(3000):  # 60 s of 20 ms frames on both channels
        t0 = time.perf_counter()
        rec.write(CUSTOMER, frame)
        rec.write(AGENT, frame)
        worst_frame = max(worst_frame, time.perf_counter() - t0)
    meta = rec.finish()
    cpu = time.process_time() - cpu0
    assert meta is not None and meta["duration_ms"] >= 59_000
    assert worst_turn < 0.005
    assert worst_frame < 0.005
    # recording CPU for a 60 s call, as a share of one core
    assert cpu / 60.0 < 0.05
    print(
        f"\n[perf] add_turn worst {worst_turn * 1000:.3f} ms; recorder write worst {worst_frame * 1000:.3f} ms; "
        f"recording CPU {cpu * 1000:.1f} ms per 60 s call = {cpu / 60.0 * 100:.3f}% of one core"
    )


# ---------------------------------------------------------------------------
# Session: turns, notice rule and recording end to end (fake TTS, no network)
# ---------------------------------------------------------------------------


class FakeWS:
    """Carrier stand-in: echoes marks back like Exotel/Twilio do after playback."""

    def __init__(self) -> None:
        self.closed = False
        self.sent: list[str] = []
        self.session: Any = None

    async def send_str(self, data: str) -> None:
        if self.closed:
            raise RuntimeError("closed")
        self.sent.append(data)
        msg = json.loads(data)
        if msg.get("event") == "mark" and self.session is not None:
            name = (msg.get("mark") or {}).get("name", "")
            asyncio.get_running_loop().call_later(0.01, self.session.handle_mark, {"name": name})

    async def close(self, code: int = 1000, message: bytes = b"") -> bool:
        self.closed = True
        return True


class _Chunked(tts.ChunkedStream):
    def __init__(self, tts_inst: tts.TTS, text: str, conn_options: Any, frames: int, delay: float) -> None:
        super().__init__(tts=tts_inst, input_text=text, conn_options=conn_options)
        self._frames, self._delay = frames, delay

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        output_emitter.initialize(request_id="r", sample_rate=8000, num_channels=1, mime_type="audio/pcm")
        for _ in range(self._frames):
            output_emitter.push(
                rtc.AudioFrame(data=tone(FRAME, 3000), sample_rate=8000, num_channels=1, samples_per_channel=160)
            )
            await asyncio.sleep(self._delay)


class _TTS(tts.TTS):
    def __init__(self, frames: int = 5, delay: float = 0.005) -> None:
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=8000, num_channels=1)
        self.frames, self.delay = frames, delay

    def synthesize(self, text: str, *args: Any, **kwargs: Any) -> tts.ChunkedStream:
        return _Chunked(self, text, kwargs.get("conn_options") or DEFAULT_API_CONNECT_OPTIONS, self.frames, self.delay)


def _api(call_id: str) -> MagicMock:
    api = MagicMock(spec=ApiClient)
    api.stream_start = AsyncMock(
        return_value={
            "action": "accept",
            "direction": "outbound",
            "call_id": call_id,
            "lead_id": "lead-1",
            "is_dnc": False,
            "context": {"system_prompt": "Prompt", "lead_name": "కస్టమర్", "lead_source": "inbound"},
        }
    )
    for name in (
        "update_call_outcome",
        "save_lead_profile",
        "log_call_event",
        "save_transcript_turns",
        "save_call_recording",
    ):
        setattr(api, name, AsyncMock(return_value=True))
    return api


def _start_event() -> dict[str, Any]:
    return {"stream_sid": "s1", "call_sid": "c1", "from": "+919876543210", "to": "+918000000000"}


@pytest.mark.asyncio
async def test_session_records_both_channels_and_saves_turns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RECORD_CALLS", "true")
    monkeypatch.setenv("RECORDINGS_DIR", str(tmp_path))
    monkeypatch.setenv("RECORDING_FORMAT", "wav")
    monkeypatch.setenv("EXOTEL_TTS_CACHE", "0")
    api = _api("call-rec-1")
    ws = FakeWS()
    session = ExotelStreamSession(ws=ws, api_client=api, tts_provider=_TTS(), stt_provider=MagicMock(), llm_provider=MagicMock())
    ws.session = session
    await session.handle_start(_start_event())
    assert session._greeting_task is not None
    await asyncio.wait_for(session._greeting_task, timeout=10)
    for _ in range(10):
        session.handle_media_pcm(tone(FRAME, 1500))
    await session.handle_stop({"reason": "callended"})

    assert session.recording_notice_played is True
    api.log_call_event.assert_any_call("call-rec-1", "recording_notice_played", {})
    rec_payload = api.save_call_recording.call_args.args[1]
    assert rec_payload["notice_played"] is True and rec_payload["channels"] == 2
    params, left, right = read_stereo(tmp_path / rec_payload["path"])
    assert (params.nchannels, params.framerate) == (2, 8000)
    assert np.any(left == 1500) and np.any(right == 3000)

    turns = [t for c in api.save_transcript_turns.call_args_list for t in c.args[1]]
    assert turns and turns[0]["speaker"] == "agent" and turns[0]["seq"] == 1
    assert RECORDING_NOTICE_TEXT in turns[0]["text"]
    # the session reports completion after the outcome
    event_types = [c.args[1] for c in api.log_call_event.call_args_list]
    assert event_types[-1] == "session_finalized" and event_types.count("session_finalized") == 1


@pytest.mark.asyncio
async def test_hangup_during_greeting_deletes_recording_and_marks_interrupted_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RECORD_CALLS", "true")
    monkeypatch.setenv("RECORDINGS_DIR", str(tmp_path))
    monkeypatch.setenv("EXOTEL_TTS_CACHE", "0")
    api = _api("call-rec-2")
    ws = FakeWS()
    session = ExotelStreamSession(
        ws=ws, api_client=api, tts_provider=_TTS(frames=60, delay=0.05), stt_provider=MagicMock(), llm_provider=MagicMock()
    )
    ws.session = session
    await session.handle_start(_start_event())
    await asyncio.sleep(0.4)  # greeting is playing
    await session.handle_stop({"reason": "callended"})

    assert session.recording_notice_played is False
    rec_payload = api.save_call_recording.call_args.args[1]
    assert rec_payload == {
        "path": None,
        "format": None,
        "duration_ms": None,
        "size_bytes": None,
        "channels": None,
        "notice_played": False,
    }
    assert list(tmp_path.iterdir()) == []
    turns = [t for c in api.save_transcript_turns.call_args_list for t in c.args[1]]
    assert len(turns) == 1 and turns[0]["speaker"] == "agent" and turns[0]["interrupted"] is True
    finals = [c for c in api.log_call_event.call_args_list if c.args[1] == "session_finalized"]
    assert len(finals) == 1  # the call completes once


@pytest.mark.asyncio
async def test_no_recording_and_unchanged_greeting_when_disabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RECORD_CALLS", "false")
    monkeypatch.setenv("RECORDINGS_DIR", str(tmp_path))
    monkeypatch.setenv("EXOTEL_TTS_CACHE", "0")
    api = _api("call-rec-3")
    ws = FakeWS()
    session = ExotelStreamSession(ws=ws, api_client=api, tts_provider=_TTS(), stt_provider=MagicMock(), llm_provider=MagicMock())
    ws.session = session
    await session.handle_start(_start_event())
    await asyncio.wait_for(session._greeting_task, timeout=10)
    await session.handle_stop({"reason": "callended"})
    api.save_call_recording.assert_not_called()
    turns = [t for c in api.save_transcript_turns.call_args_list for t in c.args[1]]
    assert RECORDING_NOTICE_TEXT not in turns[0]["text"]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.asyncio
async def test_transcript_failure_never_ends_the_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RECORD_CALLS", "false")
    monkeypatch.setenv("EXOTEL_TTS_CACHE", "0")
    api = _api("call-rec-4")
    api.save_transcript_turns = AsyncMock(side_effect=RuntimeError("api down"))
    ws = FakeWS()
    session = ExotelStreamSession(ws=ws, api_client=api, tts_provider=_TTS(), stt_provider=MagicMock(), llm_provider=MagicMock())
    ws.session = session
    await session.handle_start(_start_event())
    await asyncio.wait_for(session._greeting_task, timeout=10)
    assert ws.closed is False  # still running after a failed write
    await session.handle_stop({"reason": "callended"})
    assert api.update_call_outcome.await_count >= 1
    assert BYTES_PER_SECOND == 16000

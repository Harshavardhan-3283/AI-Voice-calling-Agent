"""Feasibility test for Design A: LiveKit AgentSession with custom AudioInput/AudioOutput."""

import asyncio
from typing import Any

import pytest
from livekit import rtc
from livekit.agents import tts, voice
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS
from livekit.agents.voice import io


class FakeAudioInput(io.AudioInput):
    def __init__(self, sample_rate: int = 8000) -> None:
        super().__init__(label="fake_audio_input")
        self.sample_rate = sample_rate
        self.queue: asyncio.Queue[rtc.AudioFrame] = asyncio.Queue()

    async def __anext__(self) -> rtc.AudioFrame:
        return await self.queue.get()


class FakeAudioOutput(io.AudioOutput):
    def __init__(self, sample_rate: int = 8000) -> None:
        super().__init__(
            label="fake_audio_output",
            capabilities=io.AudioOutputCapabilities(pause=False),
            sample_rate=sample_rate,
        )
        self.captured_frames: list[rtc.AudioFrame] = []
        self.flushed = False

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        await super().capture_frame(frame)
        self.captured_frames.append(frame)

    def flush(self) -> None:
        super().flush()
        self.flushed = True
        self.on_playback_finished(playback_position=0.0, interrupted=False)

    def clear_buffer(self) -> None:
        super().clear_buffer()
        self.captured_frames.clear()
        self.on_playback_finished(playback_position=0.0, interrupted=True)


class FakeChunkedStream(tts.ChunkedStream):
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


@pytest.mark.asyncio
async def test_design_a_custom_audio_io_without_livekit_room():
    """Proves Design A: AgentSession starts and speaks without a LiveKit room."""
    fake_in = FakeAudioInput(sample_rate=8000)
    fake_out = FakeAudioOutput(sample_rate=8000)
    fake_tts = FakeTTS(sample_rate=8000)

    session = voice.AgentSession(
        tts=fake_tts,
    )
    session.input.audio = fake_in
    session.output.audio = fake_out

    agent = voice.Agent(instructions="Test Agent")
    await asyncio.wait_for(session.start(agent=agent), timeout=10.0)

    # Speak greeting into output sink
    speech = session.say("నమస్తే అండి", allow_interruptions=False)
    await asyncio.wait_for(speech.wait_for_playout(), timeout=10.0)

    assert len(fake_out.captured_frames) >= 3
    assert fake_out.flushed is True

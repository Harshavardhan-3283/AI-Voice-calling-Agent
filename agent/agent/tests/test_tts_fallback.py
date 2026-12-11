"""Cartesia silence must still produce caller audio through the Sarvam fallback."""

import asyncio

import pytest
from livekit.agents import tts

from agent.providers.fallback_tts import CartesiaWithSarvamFallback, mark_cartesia_silent


class _Event:
    def __init__(self, payload: bytes) -> None:
        self.frame = payload


class _FakeStream:
    def __init__(self, *, fail: bool, payload: bytes) -> None:
        self.fail = fail
        self.payload = payload
        self.text = ""
        self.ended = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.aclose()

    def push_text(self, token: str) -> None:
        self.text += token

    def flush(self) -> None:
        return None

    def end_input(self) -> None:
        self.ended = True

    async def aclose(self) -> None:
        return None

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        while not self.ended:
            await asyncio.sleep(0)
        if self.fail:
            raise RuntimeError("no audio frames were pushed for text: hello")
        yield _Event(self.payload)


class _FakeTTS:
    def __init__(self, *, fail: bool, payload: bytes) -> None:
        self.fail = fail
        self.payload = payload
        self.capabilities = tts.TTSCapabilities(streaming=True)
        self.sample_rate = 8000
        self.num_channels = 1
        self.provider = "fake"
        self.streams: list[_FakeStream] = []

    def stream(self, conn_options=None):
        stream = _FakeStream(fail=self.fail, payload=self.payload)
        self.streams.append(stream)
        return stream

    def synthesize(self, text: str, conn_options=None):
        async def _gen():
            if self.fail:
                raise RuntimeError("Payment Required")
            yield _Event(self.payload)

        return _gen()

    async def aclose(self) -> None:
        return None


@pytest.mark.asyncio
async def test_silent_cartesia_replays_text_through_sarvam():
    mark_cartesia_silent(False)
    primary = _FakeTTS(fail=True, payload=b"cartesia")
    backup = _FakeTTS(fail=False, payload=b"sarvam-audio")
    wrapped = CartesiaWithSarvamFallback(primary, lambda: backup)

    frames = []
    async with wrapped.stream() as stream:
        stream.push_text("నమస్తే ")
        stream.end_input()
        async for ev in stream:
            frames.append(ev.frame)

    assert frames == [b"sarvam-audio"]
    assert backup.streams[0].text == "నమస్తే "
    mark_cartesia_silent(False)


@pytest.mark.asyncio
async def test_working_cartesia_audio_is_kept():
    mark_cartesia_silent(False)
    primary = _FakeTTS(fail=False, payload=b"cartesia-audio")
    backup = _FakeTTS(fail=False, payload=b"sarvam-audio")
    wrapped = CartesiaWithSarvamFallback(primary, lambda: backup)

    frames = []
    async with wrapped.stream() as stream:
        stream.push_text("hello ")
        stream.end_input()
        async for ev in stream:
            frames.append(ev.frame)

    assert frames == [b"cartesia-audio"]
    assert backup.streams == []
    mark_cartesia_silent(False)

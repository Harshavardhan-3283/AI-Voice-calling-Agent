"""Phone audio output: the agent goes quiet when the caller talks, then resumes or stops."""

import asyncio

import pytest
from agent.call_stream.audio_io import BYTES_PER_SECOND, StreamAudioOutput


def _output(sent: list[tuple[str, object]]) -> StreamAudioOutput:
    async def media(b: bytes) -> None:
        sent.append(("media", b))

    async def mark(n: str) -> None:
        sent.append(("mark", n))

    async def clear() -> None:
        sent.append(("clear", None))

    return StreamAudioOutput(media, mark, clear, chunk_bytes=320, min_chunk_bytes=320, lead_ms=0, pad_fn=lambda c: c)


def _media(sent: list[tuple[str, object]]) -> bytes:
    return b"".join(p for k, p in sent if k == "media")  # type: ignore[misc]


def test_output_supports_pause():
    async def run() -> None:
        out = _output([])
        assert out.can_pause
        await out.aclose()

    asyncio.run(run())


@pytest.mark.asyncio
async def test_pause_stops_sending_and_resume_replays_what_the_caller_did_not_hear():
    sent: list[tuple[str, object]] = []
    out = _output(sent)
    out.lead_ms = 200  # the carrier holds up to 200 ms the caller has not heard yet
    audio = b"".join(i.to_bytes(2, "little") * 160 for i in range(40))  # 0.8 s, one value per 20 ms frame
    for i in range(0, len(audio), 320):
        out._out_queue.put_nowait(("chunk", audio[i : i + 320]))

    await asyncio.sleep(0.3)
    out.pause()
    await asyncio.sleep(0)
    sent_at_pause = len(_media(sent))
    assert ("clear", None) in sent  # the carrier drops its buffered audio
    await asyncio.sleep(0.3)
    assert len(_media(sent)) == sent_at_pause  # nothing is sent while paused

    out.resume()
    await asyncio.sleep(1.0)
    media = _media(sent)
    replayed = len(media) - len(audio)
    # The unheard lead (up to 200 ms plus a frame) and 0.25 s before it were sent again
    assert 0 < replayed <= 4800 + 4000
    # The caller hears the rest of the sentence, picked up a little earlier, after a 20 ms fade-in
    assert media[sent_at_pause + 320 :] == audio[sent_at_pause - replayed + 320 :]
    await out.aclose()


@pytest.mark.asyncio
async def test_resume_continues_the_same_audio_in_order():
    sent: list[tuple[str, object]] = []
    out = _output(sent)
    out.lead_ms = 200
    audio = b"".join(i.to_bytes(2, "little") * 160 for i in range(40))  # 40 frames of 20 ms, each a distinct value
    for i in range(0, len(audio), 320):
        out._out_queue.put_nowait(("chunk", audio[i : i + 320]))
    await asyncio.sleep(0.25)
    out.pause()
    before = _media(sent)
    out.resume()
    await asyncio.sleep(1.2)
    after = _media(sent)[len(before) :]
    frames_before = {before[i : i + 2] for i in range(0, len(before), 320)}
    frames_after = [after[i + 318 : i + 320] for i in range(0, len(after), 320)]  # each frame's last sample (after the fade-in)
    frames_before = {before[i + 318 : i + 320] for i in range(0, len(before), 320)}
    # The replay starts with a frame sent before the pause and then follows the original order to the end
    assert frames_after[0] in frames_before
    values = [int.from_bytes(f, "little") for f in frames_after]
    assert values == sorted(values) and values[-1] == 39
    await out.aclose()


@pytest.mark.asyncio
async def test_barge_in_sends_clear_and_drops_queued_8k_audio():
    """Interrupting the agent must stop 8 kHz playback and tell the carrier to clear."""
    sent: list[tuple[str, object]] = []
    out = _output(sent)
    finished: list[dict] = []
    out.on_playback_finished = lambda **kw: finished.append(kw)  # type: ignore[method-assign]
    out._is_playing = True
    out._out_queue.put_nowait(("chunk", b"\x01\x00" * 160))  # one 20 ms frame at 8 kHz
    out.clear_buffer()
    await asyncio.sleep(0)
    assert ("clear", None) in sent
    assert out._out_queue.empty()
    assert finished == [{"playback_position": 0.0, "interrupted": True}]
    assert out.sample_rate == 8000
    await out.aclose()


@pytest.mark.asyncio
async def test_clear_while_paused_drops_the_rest_and_reports_what_was_heard():
    sent: list[tuple[str, object]] = []
    out = _output(sent)
    finished: list[dict] = []
    out.on_playback_finished = lambda **kw: finished.append(kw)  # type: ignore[method-assign]
    out.on_playback_started = lambda **kw: None  # type: ignore[method-assign]
    out._is_playing = True
    for _ in range(40):  # 0.8 s
        out._out_queue.put_nowait(("chunk", b"\x01\x00" * 160))
    out._out_queue.put_nowait(("mark", "utt"))
    await asyncio.sleep(0.3)
    out.pause()
    sent_at_pause = len(_media(sent))
    out.clear_buffer()  # the caller said something: the sentence is cancelled
    await asyncio.sleep(0.3)
    assert len(_media(sent)) == sent_at_pause
    assert not [k for k, _ in sent if k == "mark"]
    assert len(finished) == 1 and finished[0]["interrupted"] is True
    # About 0.3 s had been played, not 0
    assert 0.15 <= finished[0]["playback_position"] <= 0.4
    await out.aclose()


@pytest.mark.asyncio
async def test_pause_during_the_final_mark_waits_and_replays_before_finishing():
    sent: list[tuple[str, object]] = []
    out = _output(sent)
    out.lead_ms = 200
    finished: list[dict] = []
    out.on_playback_finished = lambda **kw: finished.append(kw)  # type: ignore[method-assign]
    for _ in range(5):  # 0.1 s, all sent within the lead
        out._out_queue.put_nowait(("chunk", b"\x02\x00" * 160))
    out._out_queue.put_nowait(("mark", "utt"))
    await asyncio.sleep(0.02)
    out.pause()
    await asyncio.sleep(0.2)
    assert not finished  # not finished while paused
    out.resume()
    for _ in range(100):
        marks = [n for k, n in sent if k == "mark"]
        if len(marks) == 2:
            break
        await asyncio.sleep(0.02)
    assert len(marks) == 2 and marks[0] == "utt" and marks[1] != "utt"
    out.handle_mark(marks[1])
    await asyncio.sleep(0.05)
    assert len(finished) == 1 and finished[0]["interrupted"] is False
    assert finished[0]["playback_position"] == pytest.approx(5 * 320 / BYTES_PER_SECOND, abs=0.05)
    await out.aclose()

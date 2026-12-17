"""Custom AudioInput and AudioOutput implementations for the call stream (8 kHz PCM16)."""

import asyncio
import logging
import os
import time
import uuid
from typing import Any, Awaitable, Callable, Optional

from livekit import rtc
from livekit.agents.voice import io

logger = logging.getLogger("voice_agent.call_stream.audio_io")

DEFAULT_CHUNK_BYTES = 3200  # 200ms at 8kHz 16-bit mono
# Audio sent ahead of real-time playback (STREAM_SEND_LEAD_MS). 600 ms rides out tunnel / home-network jitter
# that 200 ms did not (choppy phone audio); barge-in is unaffected because pause and clear_buffer send the
# carrier a clear, which drops everything it has buffered.
DEFAULT_SEND_LEAD_MS = 600
SAMPLE_RATE = 8000
BYTES_PER_SECOND = SAMPLE_RATE * 2  # 8000 Hz * 2 bytes * 1 ch
CHUNK_MULTIPLE = 320  # 20ms at 8kHz 16-bit mono
# Defaults when a protocol sets no chunking of its own (Vobiz sends 20 ms frames, protocols.py):
# minimum chunk 3.2k, maximum 100k, always a multiple of 320 bytes.
MIN_CHUNK_BYTES = 3200
MAX_CHUNK_BYTES = 100000
MARK_TIMEOUT_SECONDS = 5.0  # mark / checkpoint confirmation wait before playback counts as finished
# After a pause for noise, resume this much before the point the caller had heard (the network delays playback,
# so they heard less than was sent): the agent picks the word up again instead of starting mid-syllable.
RESUME_BACKOFF_BYTES = 4000  # 0.25 s at 8 kHz PCM16
RESUME_FADE_BYTES = 320  # 20 ms fade-in, no click


def fade_in(pcm: bytes, fade_bytes: int = RESUME_FADE_BYTES) -> bytes:
    """Linear fade-in over the first fade_bytes of 16-bit PCM."""
    head = bytearray(pcm[:fade_bytes])
    samples = len(head) // 2
    for i in range(samples):
        value = int.from_bytes(head[2 * i : 2 * i + 2], "little", signed=True)
        head[2 * i : 2 * i + 2] = int(value * i / max(1, samples)).to_bytes(2, "little", signed=True)
    return bytes(head) + pcm[fade_bytes:]


def strip_wav_header(pcm: bytes) -> bytes:
    """Strips any RIFF/WAV header from PCM16 audio and drops an odd trailing byte."""
    if pcm.startswith(b"RIFF") and len(pcm) >= 44:
        data_idx = pcm[:100].find(b"data")
        pcm = pcm[data_idx + 8 :] if data_idx != -1 and len(pcm) >= data_idx + 8 else pcm[44:]
    if len(pcm) % 2 != 0:
        pcm = pcm[: len(pcm) - 1]
    return pcm


def pad_pcm_chunk(
    chunk: bytes,
    chunk_multiple: int = CHUNK_MULTIPLE,
    min_chunk_bytes: int = MIN_CHUNK_BYTES,
) -> bytes:
    """Pads an outgoing PCM chunk with silence to a frame multiple and minimum size."""
    rem = len(chunk) % chunk_multiple
    if rem:
        chunk += b"\x00" * (chunk_multiple - rem)
    if len(chunk) < min_chunk_bytes:
        chunk += b"\x00" * (min_chunk_bytes - len(chunk))
    return chunk


def pad_outgoing_chunk(chunk: bytes) -> bytes:
    """Pads an outgoing chunk with silence to a multiple of 320 bytes and at least 3,200 bytes."""
    return pad_pcm_chunk(chunk)


class StreamAudioInput(io.AudioInput):
    """Subclass of io.AudioInput that receives 8 kHz PCM frames from the call stream."""

    def __init__(self, sample_rate: int = 8000, num_channels: int = 1) -> None:
        super().__init__(label="stream_audio_input")
        self._sample_rate = sample_rate
        self._num_channels = num_channels
        self._queue: asyncio.Queue[Optional[rtc.AudioFrame]] = asyncio.Queue()
        self._closed = False

    def push_chunk(self, pcm_bytes: bytes) -> bool:
        """Pushes raw PCM bytes into the audio input queue.

        Rejects chunks with odd byte length (PCM 16-bit requires even byte length).
        """
        if self._closed or not pcm_bytes:
            return False

        if len(pcm_bytes) % 2 != 0:
            logger.warning("[StreamAudioInput] Rejected audio chunk with odd byte length: %d", len(pcm_bytes))
            return False

        # Slice into 20ms frames (320 bytes) for optimal downstream VAD/STT processing
        frame_bytes = int(self._sample_rate * 0.02) * 2 * self._num_channels
        offset = 0
        total = len(pcm_bytes)

        while offset < total:
            slice_bytes = pcm_bytes[offset : offset + frame_bytes]
            offset += len(slice_bytes)
            samples = len(slice_bytes) // (2 * self._num_channels)
            frame = rtc.AudioFrame(
                data=slice_bytes,
                sample_rate=self._sample_rate,
                num_channels=self._num_channels,
                samples_per_channel=samples,
            )
            self._queue.put_nowait(frame)

        return True

    async def __anext__(self) -> rtc.AudioFrame:
        if self._closed and self._queue.empty():
            raise StopAsyncIteration

        frame = await self._queue.get()
        if frame is None:
            raise StopAsyncIteration
        return frame

    def close(self) -> None:
        """Closes the audio input stream."""
        if not self._closed:
            self._closed = True
            self._queue.put_nowait(None)


class StreamAudioOutput(io.AudioOutput):
    """Subclass of io.AudioOutput that chunks, pads, paces, and transmits 8 kHz PCM to the carrier."""

    def __init__(
        self,
        send_media_fn: Callable[[bytes], Awaitable[None]],
        send_mark_fn: Callable[[str], Awaitable[None]],
        send_clear_fn: Callable[[], Awaitable[None]],
        chunk_bytes: Optional[int] = None,
        lead_ms: Optional[int] = None,
        on_interruption_fn: Optional[Callable[[], None]] = None,
        min_chunk_bytes: Optional[int] = None,
        pad_fn: Optional[Callable[[bytes], bytes]] = None,
        mark_timeout_after_playback: bool = False,
    ) -> None:
        # pause=True: when the caller starts talking the agent goes quiet at once; LiveKit resumes it
        # after a false interruption (a cough, noise) or cancels it when the caller said something.
        super().__init__(
            label="stream_audio_output",
            capabilities=io.AudioOutputCapabilities(pause=True),
            sample_rate=8000,
        )
        self.send_media_fn = send_media_fn
        self.send_mark_fn = send_mark_fn
        self.send_clear_fn = send_clear_fn
        self.on_interruption_fn = on_interruption_fn

        # Configurable chunk size and lead time
        raw_chunk_bytes = chunk_bytes or int((os.environ.get("STREAM_CHUNK_BYTES") or "").strip() or DEFAULT_CHUNK_BYTES)
        # Ensure chunk_bytes is a multiple of 320 and within [3200, 100000]
        if raw_chunk_bytes % CHUNK_MULTIPLE != 0:
            raw_chunk_bytes = (raw_chunk_bytes // CHUNK_MULTIPLE) * CHUNK_MULTIPLE
        # Default minimum 3,200 bytes; the protocol passes its own (Vobiz: 20 ms frames).
        min_bytes = min_chunk_bytes if min_chunk_bytes is not None else MIN_CHUNK_BYTES
        raw_chunk_bytes = max(min_bytes, min(MAX_CHUNK_BYTES, raw_chunk_bytes))
        self._pad = pad_fn or pad_outgoing_chunk
        self.chunk_bytes = raw_chunk_bytes

        self.lead_ms = lead_ms if lead_ms is not None else int((os.environ.get("STREAM_SEND_LEAD_MS") or "").strip() or DEFAULT_SEND_LEAD_MS)
        # False: wait MARK_TIMEOUT_SECONDS from the mark send. True: from the expected end
        # of playback (Vobiz playedStream is conditional; docs/telephony/vobiz-stream.md section 4).
        self.mark_timeout_after_playback = mark_timeout_after_playback

        self._buffer = bytearray()
        self._out_queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        self._pending_marks: dict[str, asyncio.Event] = {}

        self._worker_task: Optional[asyncio.Task[None]] = None
        self._closed = False
        self._is_playing = False
        self.last_cancel_latency_ms: Optional[float] = None
        self.clear_calls: int = 0

        # Current utterance: when its playback started and how much audio the carrier has received.
        self._playback_t0: Optional[float] = None
        self._bytes_sent = 0
        self._sent_audio = bytearray()  # this utterance's audio as sent, to replay what a pause cut off
        # Pause (caller started talking): the sender waits; audio the carrier dropped is sent again on resume.
        self._playing = asyncio.Event()
        self._playing.set()
        self._paused_at: Optional[float] = None
        self._replay = b""
        # Bumped by clear_buffer so the sender drops the utterance it was working on.
        self._generation = 0

        self._start_worker()

    def _start_worker(self) -> None:
        self._worker_task = asyncio.create_task(self._sender_loop(), name="stream_audio_output_sender")

    def _played_bytes(self) -> int:
        """Audio of this utterance the caller has heard (sent and due by now), in bytes."""
        if self._playback_t0 is None:
            return 0
        reference = self._paused_at if self._paused_at is not None else time.monotonic()
        due = int((reference - self._playback_t0) * BYTES_PER_SECOND)
        return max(0, min(self._bytes_sent, due))

    async def _send_paced(self, chunk_bytes: bytes) -> None:
        generation = self._generation
        if self._playback_t0 is None:
            self._playback_t0 = time.monotonic()
        # Pacing: stay at most lead_ms ahead of real-time playback
        expected_sec = (self._bytes_sent + len(chunk_bytes)) / BYTES_PER_SECOND
        lead_sec = expected_sec - (time.monotonic() - self._playback_t0)
        max_lead_sec = self.lead_ms / 1000.0
        if lead_sec > max_lead_sec:
            await asyncio.sleep(lead_sec - max_lead_sec)
        if generation != self._generation:
            return  # cleared while waiting
        if self._paused_at is not None:
            self._replay += chunk_bytes  # paused while waiting: send it after the resume
            return
        if self._replay:  # paused and resumed while waiting: the cut-off audio goes first
            chunk_bytes, self._replay = self._replay + chunk_bytes, b""
        await self.send_media_fn(chunk_bytes)
        self._bytes_sent += len(chunk_bytes)
        self._sent_audio.extend(chunk_bytes)

    async def _send_replay(self) -> None:
        replay, self._replay = self._replay, b""
        if replay:
            await self._send_paced(self._pad(replay))

    def _finish_utterance(self) -> None:
        self._playback_t0 = None
        self._bytes_sent = 0
        self._sent_audio.clear()

    async def _sender_loop(self) -> None:
        """Paces chunks and coordinates mark confirmations."""
        while not self._closed:
            try:
                item = await self._out_queue.get()
                if item is None:
                    break

                kind, payload = item
                await self._playing.wait()
                generation = self._generation
                await self._send_replay()

                if kind == "chunk":
                    await self._send_paced(payload)

                elif kind == "mark":
                    mark_name: str = payload
                    while True:
                        mark_event = asyncio.Event()
                        self._pending_marks[mark_name] = mark_event

                        await self.send_mark_fn(mark_name)

                        # Wait for the carrier's mark confirmation or the timeout
                        timeout = MARK_TIMEOUT_SECONDS
                        if self.mark_timeout_after_playback and self._playback_t0 is not None:
                            expected_end = self._playback_t0 + self._bytes_sent / BYTES_PER_SECOND
                            timeout += max(0.0, expected_end - time.monotonic())
                        try:
                            await asyncio.wait_for(mark_event.wait(), timeout=timeout)
                            logger.debug("[StreamAudioOutput] Mark confirmed by the carrier: %s", mark_name)
                        except asyncio.TimeoutError:
                            logger.warning(
                                "[StreamAudioOutput] Mark timeout after %.1fs for: %s; playback treated as finished",
                                timeout,
                                mark_name,
                            )
                        finally:
                            self._pending_marks.pop(mark_name, None)

                        # Paused while the carrier played the tail: wait, then replay the cut-off audio
                        # and wait for a new mark, or stop if the utterance was cleared meanwhile.
                        if self._paused_at is None and not self._replay:
                            break
                        await self._playing.wait()
                        if generation != self._generation:
                            break
                        await self._send_replay()
                        mark_name = f"{payload}_r{uuid.uuid4().hex[:4]}"

                    if generation != self._generation:
                        continue  # clear_buffer already reported this utterance as interrupted

                    # Utterance finished playback
                    played_sec = self._bytes_sent / BYTES_PER_SECOND
                    self.on_playback_finished(playback_position=played_sec, interrupted=False)
                    self._is_playing = False
                    self._finish_utterance()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("[StreamAudioOutput] Sender loop error: %s", e)

    def handle_mark(self, mark_name: str) -> None:
        """Called when the carrier confirms a mark (checkpoint)."""
        ev = self._pending_marks.get(mark_name)
        if ev:
            ev.set()

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        """Captures synthesized audio frame from LiveKit agent."""
        await super().capture_frame(frame)

        if not self._is_playing:
            self._is_playing = True
            self.on_playback_started(created_at=time.time())

        # Frame data as bytes; strip any 44-byte RIFF/WAV header from TTS linear16 chunks
        data = strip_wav_header(bytes(frame.data))
        if not data:
            return

        self._buffer.extend(data)

        # Enqueue full chunks
        while len(self._buffer) >= self.chunk_bytes:
            chunk = bytes(self._buffer[: self.chunk_bytes])
            del self._buffer[: self.chunk_bytes]
            self._out_queue.put_nowait(("chunk", chunk))

    def flush(self) -> None:
        """Marks end of utterance, pads remaining bytes, and appends mark event."""
        super().flush()

        if len(self._buffer) > 0:
            # Pad the tail with silence to a multiple of 320 and at least 3,200 bytes
            chunk = self._pad(bytes(self._buffer))
            self._buffer.clear()
            self._out_queue.put_nowait(("chunk", chunk))

        self._buffer.clear()

        # Emit mark event for completion tracking
        mark_name = f"utterance_{uuid.uuid4().hex[:8]}"
        self._out_queue.put_nowait(("mark", mark_name))

    def pause(self) -> None:
        """The caller started talking: stop at once. The carrier drops what it buffered; the part
        the caller has not heard is kept and sent first on resume."""
        super().pause()
        if self._paused_at is not None:
            return
        self._playing.clear()
        self._paused_at = time.monotonic()
        played = self._played_bytes() // CHUNK_MULTIPLE * CHUNK_MULTIPLE  # cut on a 20 ms frame
        unplayed = self._bytes_sent - played
        if unplayed > 0:
            resume_at = max(0, played - RESUME_BACKOFF_BYTES)
            self._replay = fade_in(bytes(self._sent_audio[resume_at:])) + self._replay
            self._bytes_sent = resume_at
            del self._sent_audio[resume_at:]
            asyncio.create_task(self.send_clear_fn(), name="stream_send_clear_pause")

    def resume(self) -> None:
        """A false interruption (noise, a cough): continue where the caller stopped hearing."""
        super().resume()
        if self._paused_at is None:
            return
        if self._playback_t0 is not None:
            self._playback_t0 += time.monotonic() - self._paused_at
        self._paused_at = None
        self._playing.set()
        # The carrier may never confirm a mark sent before the clear; stop waiting for it.
        for ev in self._pending_marks.values():
            ev.set()

    def clear_buffer(self) -> None:
        """Barge-in / interruption: drops queued chunks and sends clear to the carrier."""
        t0 = time.perf_counter()
        super().clear_buffer()

        played_sec = self._played_bytes() / BYTES_PER_SECOND
        self._generation += 1
        self._replay = b""
        self._paused_at = None
        self._finish_utterance()
        self._playing.set()
        self._buffer.clear()
        self.clear_calls += 1

        # Drain pending queue
        while not self._out_queue.empty():
            try:
                self._out_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

        # Cancel any pending mark waits
        for ev in self._pending_marks.values():
            ev.set()
        self._pending_marks.clear()

        # Transmit clear message to the carrier immediately
        asyncio.create_task(self.send_clear_fn(), name="stream_send_clear")

        if self._is_playing:
            self._is_playing = False
            # What the caller actually heard, so the agent knows where it was cut off
            self.on_playback_finished(playback_position=played_sec, interrupted=True)

        self.last_cancel_latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        if self.on_interruption_fn:
            self.on_interruption_fn()

    def close(self) -> None:
        """Cleans up background sender task."""
        if not self._closed:
            self._closed = True
            if self._worker_task:
                self._worker_task.cancel()

    async def aclose(self) -> None:
        """Asynchronously cleans up sender task and awaits cancellation."""
        self.close()
        if self._worker_task and not self._worker_task.done():
            try:
                await self._worker_task
            except (asyncio.CancelledError, Exception):
                pass

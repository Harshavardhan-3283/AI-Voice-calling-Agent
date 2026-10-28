"""Custom AudioInput and AudioOutput implementations for Exotel Voicebot stream."""

import asyncio
import logging
import os
import time
import uuid
from typing import Any, Awaitable, Callable, Optional

from livekit import rtc
from livekit.agents.voice import io

logger = logging.getLogger("voice_agent.exotel_stream.audio_io")

DEFAULT_CHUNK_BYTES = 3200  # 200ms at 8kHz 16-bit mono
DEFAULT_SEND_LEAD_MS = 200  # 200ms ahead of real-time playback
BYTES_PER_SECOND = 16000  # 8000 Hz * 2 bytes * 1 ch
CHUNK_MULTIPLE = 320  # 20ms at 8kHz 16-bit mono
# Exotel Voicebot (docs.exotel.com/exotel-agentstream/voicebot-applet, "Bidirectional streaming"):
# minimum chunk 3.2k, maximum 100k, always a multiple of 320 bytes.
MIN_CHUNK_BYTES = 3200
MAX_CHUNK_BYTES = 100000
MARK_TIMEOUT_SECONDS = 5.0  # mark / checkpoint confirmation wait before playback counts as finished


def pad_outgoing_chunk(chunk: bytes) -> bytes:
    """Pads an outgoing chunk with silence to a multiple of 320 bytes and at least 3,200 bytes."""
    rem = len(chunk) % CHUNK_MULTIPLE
    if rem:
        chunk += b"\x00" * (CHUNK_MULTIPLE - rem)
    if len(chunk) < MIN_CHUNK_BYTES:
        chunk += b"\x00" * (MIN_CHUNK_BYTES - len(chunk))
    return chunk


class ExotelAudioInput(io.AudioInput):
    """Subclass of io.AudioInput that receives 8 kHz PCM frames from Exotel WebSocket."""

    def __init__(self, sample_rate: int = 8000, num_channels: int = 1) -> None:
        super().__init__(label="exotel_audio_input")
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
            logger.warning("[ExotelAudioInput] Rejected audio chunk with odd byte length: %d", len(pcm_bytes))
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


class ExotelAudioOutput(io.AudioOutput):
    """Subclass of io.AudioOutput that chunks, pads, paces, and transmits 8 kHz PCM to Exotel."""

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
        super().__init__(
            label="exotel_audio_output",
            capabilities=io.AudioOutputCapabilities(pause=False),
            sample_rate=8000,
        )
        self.send_media_fn = send_media_fn
        self.send_mark_fn = send_mark_fn
        self.send_clear_fn = send_clear_fn
        self.on_interruption_fn = on_interruption_fn

        # Configurable chunk size and lead time
        raw_chunk_bytes = chunk_bytes or int(os.environ.get("EXOTEL_CHUNK_BYTES", DEFAULT_CHUNK_BYTES))
        # Ensure chunk_bytes is a multiple of 320 and within [3200, 100000]
        if raw_chunk_bytes % CHUNK_MULTIPLE != 0:
            raw_chunk_bytes = (raw_chunk_bytes // CHUNK_MULTIPLE) * CHUNK_MULTIPLE
        # Exotel: minimum 3,200 bytes. Other protocols (Twilio: 20 ms frames) pass their own minimum.
        min_bytes = min_chunk_bytes if min_chunk_bytes is not None else MIN_CHUNK_BYTES
        raw_chunk_bytes = max(min_bytes, min(MAX_CHUNK_BYTES, raw_chunk_bytes))
        self._pad = pad_fn or pad_outgoing_chunk
        self.chunk_bytes = raw_chunk_bytes

        self.lead_ms = lead_ms if lead_ms is not None else int(os.environ.get("EXOTEL_SEND_LEAD_MS", DEFAULT_SEND_LEAD_MS))
        # False: wait MARK_TIMEOUT_SECONDS from the mark send (Exotel, Twilio). True: from the expected end
        # of playback (Vobiz playedStream is conditional; docs/telephony/vobiz-stream.md section 4).
        self.mark_timeout_after_playback = mark_timeout_after_playback

        self._buffer = bytearray()
        self._out_queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        self._pending_marks: dict[str, asyncio.Event] = {}

        self._worker_task: Optional[asyncio.Task[None]] = None
        self._closed = False
        self._is_playing = False
        self._current_utterance_bytes = 0
        self._playback_start_mono: Optional[float] = None

        self._start_worker()

    def _start_worker(self) -> None:
        self._worker_task = asyncio.create_task(self._sender_loop(), name="exotel_audio_output_sender")

    async def _sender_loop(self) -> None:
        """Paces chunks and coordinates mark confirmations."""
        bytes_sent_in_utterance = 0
        playback_t0: Optional[float] = None

        while not self._closed:
            try:
                item = await self._out_queue.get()
                if item is None:
                    break

                kind, payload = item

                if kind == "chunk":
                    chunk_bytes: bytes = payload
                    if playback_t0 is None:
                        playback_t0 = time.monotonic()
                        bytes_sent_in_utterance = 0

                    # Pacing: Compute audio duration sent vs elapsed time
                    expected_sec = (bytes_sent_in_utterance + len(chunk_bytes)) / BYTES_PER_SECOND
                    elapsed_sec = time.monotonic() - playback_t0
                    lead_sec = expected_sec - elapsed_sec
                    max_lead_sec = self.lead_ms / 1000.0

                    if lead_sec > max_lead_sec:
                        await asyncio.sleep(lead_sec - max_lead_sec)

                    await self.send_media_fn(chunk_bytes)
                    bytes_sent_in_utterance += len(chunk_bytes)

                elif kind == "mark":
                    mark_name: str = payload
                    mark_event = asyncio.Event()
                    self._pending_marks[mark_name] = mark_event

                    await self.send_mark_fn(mark_name)

                    # Wait for the carrier's mark confirmation or the timeout
                    timeout = MARK_TIMEOUT_SECONDS
                    if self.mark_timeout_after_playback and playback_t0 is not None:
                        expected_end = playback_t0 + bytes_sent_in_utterance / BYTES_PER_SECOND
                        timeout += max(0.0, expected_end - time.monotonic())
                    try:
                        await asyncio.wait_for(mark_event.wait(), timeout=timeout)
                        logger.debug("[ExotelAudioOutput] Mark confirmed by the carrier: %s", mark_name)
                    except asyncio.TimeoutError:
                        logger.warning(
                            "[ExotelAudioOutput] Mark timeout after %.1fs for: %s; playback treated as finished",
                            timeout,
                            mark_name,
                        )
                    finally:
                        self._pending_marks.pop(mark_name, None)

                    # Utterance finished playback
                    played_sec = bytes_sent_in_utterance / BYTES_PER_SECOND
                    self.on_playback_finished(playback_position=played_sec, interrupted=False)
                    self._is_playing = False
                    playback_t0 = None
                    bytes_sent_in_utterance = 0

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("[ExotelAudioOutput] Sender loop error: %s", e)

    def handle_mark(self, mark_name: str) -> None:
        """Called when Exotel sends a mark event back."""
        ev = self._pending_marks.get(mark_name)
        if ev:
            ev.set()

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        """Captures synthesized audio frame from LiveKit agent."""
        await super().capture_frame(frame)

        if not self._is_playing:
            self._is_playing = True
            self.on_playback_started(created_at=time.time())

        # Frame data as bytes
        data = bytes(frame.data)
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

    def clear_buffer(self) -> None:
        """Barge-in / interruption: drops queued chunks and sends clear to Exotel."""
        super().clear_buffer()

        self._buffer.clear()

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

        # Transmit clear message to Exotel immediately
        asyncio.create_task(self.send_clear_fn(), name="exotel_send_clear")

        if self._is_playing:
            self._is_playing = False
            self.on_playback_finished(playback_position=0.0, interrupted=True)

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

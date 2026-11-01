#!/usr/bin/env python3
"""Carrier-neutral fake caller for the stream server: connects to a stream URL, sends the caller's
audio, receives the agent's audio and marks, and records what happened (StreamResult).

The message shapes here are a JSON default; each carrier's fake overrides them (fake_vobiz.py).
Phone numbers are kept as last-4 digits; secrets are never printed.
"""

import asyncio
import base64
import json
import logging
import math
import os
import struct
import time
import uuid
import wave
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import parse_qsl, urlsplit, urlunsplit

import aiohttp

logger = logging.getLogger("fake_stream")

BYTES_PER_SECOND = 16000  # 8 kHz, 16-bit, mono
CALLER_CHUNK_BYTES = 1600  # "Audio arrives roughly every 100 ms"


def last4(phone: Optional[str]) -> str:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    return f"***{digits[-4:]}" if len(digits) >= 4 else "***"


def load_pcm(path: Optional[str], default_seconds: float = 1.5) -> bytes:
    """Reads an 8 kHz mono 16-bit WAV, or returns a speech-like tone when no file is given."""
    if path:
        with wave.open(path, "rb") as wf:
            if wf.getframerate() != 8000 or wf.getnchannels() != 1 or wf.getsampwidth() != 2:
                raise ValueError(f"{path}: expected 8000 Hz mono 16-bit WAV")
            return wf.readframes(wf.getnframes())
    n = int(default_seconds * 8000)
    return b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * 300 * i / 8000))) for i in range(n))


@dataclass
class StreamOptions:
    stream_url: str
    call_sid: str
    from_: str
    to: str
    account_sid: str = "ACfake"
    wav: Optional[str] = None
    hangup: str = "after_replies"
    expect_replies: int = 1
    barge_in: bool = False
    barge_wav: Optional[str] = None
    max_seconds: float = 30.0
    out_wav: Optional[str] = None
    caller_start_delay: float = 0.3


@dataclass
class StreamResult:
    call_sid: str
    done: bool = False
    connected: bool = False
    http_status: Optional[int] = None
    close_code: Optional[int] = None
    stop_sent: bool = False
    stop_reason: Optional[str] = None
    greeting_bytes: int = 0
    agent_bytes: int = 0
    agent_chunks: int = 0
    chunk_size_errors: list[str] = field(default_factory=list)
    marks_received: int = 0
    marks_echoed: int = 0
    clears_received: int = 0
    caller_bytes_sent: int = 0
    replies_after_caller: int = 0
    turnaround_seconds: list[float] = field(default_factory=list)
    duration_seconds: float = 0.0
    error: Optional[str] = None

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


class StreamRun:
    """One stream session, from the carrier's side."""

    def __init__(self, opts: StreamOptions) -> None:
        self.opts = opts
        self.result = StreamResult(call_sid=opts.call_sid)
        self.stream_sid = f"MZ{uuid.uuid4().hex[:24]}"
        self._seq = 0
        self._chunk = 0
        self._t0 = time.monotonic()
        self._playback_end = 0.0
        self._agent_pcm = bytearray()
        self._greeting_done = asyncio.Event()
        self._agent_audio_after_caller = asyncio.Event()
        self._reply_done = asyncio.Event()
        self._caller_done_at: Optional[float] = None
        self._awaiting_first_reply_chunk = False
        self._echo_tasks: set[asyncio.Task[None]] = set()

    def _next_seq(self) -> str:
        self._seq += 1
        return str(self._seq)

    def _split_url(self) -> tuple[str, dict[str, str], dict[str, str]]:
        parts = urlsplit(self.opts.stream_url)
        headers: dict[str, str] = {}
        if parts.username is not None:
            raw = f"{parts.username}:{parts.password or ''}".encode()
            headers["Authorization"] = "Basic " + base64.b64encode(raw).decode()
        netloc = parts.hostname or ""
        if parts.port:
            netloc += f":{parts.port}"
        params = dict(parse_qsl(parts.query))
        url = urlunsplit((parts.scheme, netloc, parts.path, parts.query, ""))
        return url, headers, params

    # --- carrier message hooks (JSON default; fake_vobiz.py overrides them) ---
    caller_chunk_bytes = CALLER_CHUNK_BYTES
    # Event names the agent sends (Vobiz: playAudio / checkpoint / clearAudio / stop)
    agent_media_events: tuple[str, ...] = ("media",)
    agent_mark_events: tuple[str, ...] = ("mark",)
    agent_clear_events: tuple[str, ...] = ("clear",)
    agent_stop_events: tuple[str, ...] = ()

    def _mark_name(self, data: dict[str, Any]) -> str:
        return data.get("mark", {}).get("name", "")

    async def _deliver_mark(self, ws: aiohttp.ClientWebSocketResponse, name: str) -> bool:
        """Confirms that playback reached the mark; returns False when nothing was delivered."""
        await ws.send_json(self._mark_msg(name))
        return True

    async def _on_agent_stop(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        """The agent ended the stream (carriers with a stop command)."""

    def _connect_target(self) -> tuple[str, dict[str, str], dict[str, str]]:
        return self._split_url()

    def _connected_msg(self) -> Optional[dict[str, Any]]:
        return {"event": "connected"}

    def _start_msg(self, custom_params: dict[str, str]) -> dict[str, Any]:
        return {
            "event": "start",
            "sequence_number": self._next_seq(),
            "stream_sid": self.stream_sid,
            "start": {
                "stream_sid": self.stream_sid,
                "call_sid": self.opts.call_sid,
                "account_sid": self.opts.account_sid,
                "from": self.opts.from_,
                "to": self.opts.to,
                "custom_parameters": custom_params,
                "media_format": {"encoding": "audio/x-raw", "sample_rate": "8000", "bit_rate": "16"},
            },
        }

    def _media_msg(self, pcm: bytes) -> dict[str, Any]:
        return {
            "event": "media",
            "sequence_number": self._next_seq(),
            "stream_sid": self.stream_sid,
            "media": {
                "chunk": str(self._chunk),
                "timestamp": str(int((time.monotonic() - self._t0) * 1000)),
                "payload": base64.b64encode(pcm).decode("ascii"),
            },
        }

    def _stop_msg(self, reason: str) -> dict[str, Any]:
        return {
            "event": "stop",
            "sequence_number": self._next_seq(),
            "stream_sid": self.stream_sid,
            "stop": {"call_sid": self.opts.call_sid, "account_sid": self.opts.account_sid, "reason": reason},
        }

    def _mark_msg(self, name: str) -> dict[str, Any]:
        return {"event": "mark", "sequence_number": self._next_seq(), "stream_sid": self.stream_sid, "mark": {"name": name}}

    def _agent_media_pcm(self, data: dict[str, Any]) -> bytes:
        """Agent audio as PCM16; records a chunk size error when the carrier's rules are broken."""
        pcm = base64.b64decode(data["media"]["payload"])
        n = len(pcm)
        if n % 320 != 0 or n < 3200 or n > 100000:
            self.result.chunk_size_errors.append(f"chunk of {n} bytes")
        return pcm

    async def run(self) -> StreamResult:
        url, headers, custom_params = self._connect_target()
        start_t = time.monotonic()
        try:
            async with aiohttp.ClientSession() as http:
                try:
                    ws = await http.ws_connect(url, headers=headers, heartbeat=None)
                except aiohttp.WSServerHandshakeError as e:
                    self.result.http_status = e.status
                    self.result.error = f"handshake HTTP {e.status}"
                    return self.result
                async with ws:
                    self.result.connected = True
                    connected = self._connected_msg()
                    if connected:
                        await ws.send_json(connected)
                    await ws.send_json(self._start_msg(custom_params))
                    sender = asyncio.create_task(self._sender(ws))
                    try:
                        await asyncio.wait_for(self._receiver(ws), timeout=self.opts.max_seconds)
                    except asyncio.TimeoutError:
                        self.result.error = "max_seconds reached"
                        await self._send_stop(ws, "callended")
                    finally:
                        sender.cancel()
                        for t in list(self._echo_tasks):
                            t.cancel()
                        try:
                            await sender
                        except (asyncio.CancelledError, Exception):
                            pass
                    if not ws.closed:
                        await ws.close()
                    self.result.close_code = ws.close_code
        except Exception as e:  # noqa: BLE001
            self.result.error = f"{type(e).__name__}: {e}"
        finally:
            self.result.duration_seconds = round(time.monotonic() - start_t, 3)
            self.result.done = True
            if self.opts.out_wav and self._agent_pcm:
                os.makedirs(os.path.dirname(os.path.abspath(self.opts.out_wav)), exist_ok=True)
                with wave.open(self.opts.out_wav, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(8000)
                    wf.writeframes(bytes(self._agent_pcm))
        return self.result

    async def _send_media(self, ws: aiohttp.ClientWebSocketResponse, pcm: bytes) -> None:
        self._chunk += 1
        await ws.send_json(self._media_msg(pcm))

    async def _send_stop(self, ws: aiohttp.ClientWebSocketResponse, reason: str) -> None:
        if self.result.stop_sent or ws.closed:
            return
        self.result.stop_sent = True
        self.result.stop_reason = reason
        await ws.send_json(self._stop_msg(reason))

    async def _stream_pcm(self, ws: aiohttp.ClientWebSocketResponse, pcm: bytes) -> None:
        size = self.caller_chunk_bytes
        for off in range(0, len(pcm), size):
            chunk = pcm[off : off + size]
            if len(chunk) < size:
                chunk += b"\x00" * (size - len(chunk))
            await self._send_media(ws, chunk)
            self.result.caller_bytes_sent += len(chunk)
            await asyncio.sleep(size / BYTES_PER_SECOND)

    async def _silence_until(self, ws: aiohttp.ClientWebSocketResponse, event: asyncio.Event, limit: float) -> None:
        silence = b"\x00" * self.caller_chunk_bytes
        deadline = time.monotonic() + limit
        while not event.is_set() and time.monotonic() < deadline and not ws.closed:
            await self._send_media(ws, silence)
            await asyncio.sleep(self.caller_chunk_bytes / BYTES_PER_SECOND)

    async def _sender(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        """Continuous caller audio: silence, then the caller WAV after the greeting, then silence."""
        try:
            await self._silence_until(ws, self._greeting_done, self.opts.max_seconds)
            if self.opts.hangup == "during_greeting":
                return
            await self._silence_until(ws, asyncio.Event(), self.opts.caller_start_delay)
            await self._stream_pcm(ws, load_pcm(self.opts.wav))
            self._caller_done_at = time.monotonic()
            self._awaiting_first_reply_chunk = True
            if self.opts.barge_in:
                await self._silence_until(ws, self._agent_audio_after_caller, self.opts.max_seconds)
                await asyncio.sleep(0.3)
                await self._stream_pcm(ws, load_pcm(self.opts.barge_wav or self.opts.wav))
                self._caller_done_at = time.monotonic()
                self._awaiting_first_reply_chunk = True
            await self._silence_until(ws, asyncio.Event(), self.opts.max_seconds)
        except (asyncio.CancelledError, ConnectionResetError, RuntimeError):
            pass

    def _schedule_mark_echo(self, ws: aiohttp.ClientWebSocketResponse, name: str) -> None:
        delay = max(0.0, self._playback_end - time.monotonic())

        async def _echo() -> None:
            await asyncio.sleep(delay)
            if ws.closed:
                return
            if await self._deliver_mark(ws, name):
                self.result.marks_echoed += 1
            if not self._greeting_done.is_set():
                self._greeting_done.set()
            elif self._caller_done_at is not None:
                self.result.replies_after_caller += 1
                if self.result.replies_after_caller >= self.opts.expect_replies:
                    self._reply_done.set()

        task = asyncio.create_task(_echo())
        self._echo_tasks.add(task)
        task.add_done_callback(self._echo_tasks.discard)

    async def _receiver(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        stop_task: Optional[asyncio.Task[None]] = None

        async def _stop_after_replies() -> None:
            await self._reply_done.wait()
            await asyncio.sleep(0.3)
            await self._send_stop(ws, "callended")

        if self.opts.hangup == "after_replies":
            stop_task = asyncio.create_task(_stop_after_replies())
        try:
            async for msg in ws:
                if msg.type != aiohttp.WSMsgType.TEXT:
                    break
                data = json.loads(msg.data)
                event = data.get("event")
                if event in self.agent_media_events:
                    pcm = self._agent_media_pcm(data)
                    n = len(pcm)
                    now = time.monotonic()
                    self._playback_end = max(self._playback_end, now) + n / BYTES_PER_SECOND
                    self.result.agent_bytes += n
                    self.result.agent_chunks += 1
                    self._agent_pcm.extend(pcm)
                    if not self._greeting_done.is_set():
                        self.result.greeting_bytes += n
                        if self.opts.hangup == "during_greeting" and self.result.greeting_bytes >= 3200:
                            await self._send_stop(ws, "callended")
                    if self._awaiting_first_reply_chunk and self._caller_done_at is not None:
                        self._awaiting_first_reply_chunk = False
                        self.result.turnaround_seconds.append(round(now - self._caller_done_at, 3))
                        self._agent_audio_after_caller.set()
                        if self.opts.hangup == "during_agent_speech":
                            await self._send_stop(ws, "callended")
                elif event in self.agent_mark_events:
                    self.result.marks_received += 1
                    self._schedule_mark_echo(ws, self._mark_name(data))
                elif event in self.agent_clear_events:
                    self.result.clears_received += 1
                    self._playback_end = time.monotonic()
                elif event in self.agent_stop_events:
                    await self._on_agent_stop(ws)
        finally:
            if stop_task:
                stop_task.cancel()


@dataclass
class Scenario:
    mode: str = "answer"
    ring_delay: float = 1.0
    answer_delay: float = 1.0
    api_delay: float = 0.0
    duplicate_callback: bool = False
    late_callback: bool = False
    early_callback: bool = False
    billed_seconds: Optional[int] = None
    suppress_callbacks: bool = False
    stream: dict[str, Any] = field(default_factory=dict)


def _stream_kwargs(stream: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "wav",
        "hangup",
        "expect_replies",
        "barge_in",
        "barge_wav",
        "max_seconds",
        "out_wav",
        "caller_start_delay",
    }
    return {k: v for k, v in (stream or {}).items() if k in allowed}

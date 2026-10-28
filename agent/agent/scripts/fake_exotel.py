#!/usr/bin/env python3
"""Fake Exotel: REST API, status callbacks and Voicebot WebSocket stream, for local tests.

Imitates (shapes taken from the Exotel pages opened for Prompt 21 R1):
- POST /v1/Accounts/<sid>/Calls/connect(.json)  "Outgoing call to a call flow": Basic auth;
  From = customer, CallerId = ExoPhone, Url = flow, CustomField, StatusCallback,
  StatusCallbackContentType, StatusCallbackEvents[]. Response {"Call": {"Sid", "Status", ...}}.
- GET  /v1/Accounts/<sid>/Calls/<CallSid>.json   Call Details (read-only).
- GET  /v1/Accounts/<sid>/Calls.json             used by the read-only login check.
- Status callbacks (JSON): CallSid, Status, EventType, CustomField, ConversationDuration, ...
- Voicebot stream: connected, start (custom_parameters from the applet URL query string,
  media_format), media every 100 ms, mark echo when playback reaches it, dtmf, stop.

Run modes:
  serve    long-running fake with a control API (used by the vitest end-to-end tests)
  inbound  one inbound stream against a stream server; prints a JSON result (used by R9)

Control API (serve mode):
  POST /_control/scenario {mode, ring_delay, answer_delay, api_delay, duplicate_callback,
                           late_callback, early_callback, billed_seconds, suppress_callbacks,
                           stream: {...}}
       mode: answer | no-answer | busy | failed | credit | timeout
  POST /_control/inbound  {from, to, call_sid?, stream: {...}} -> {run_id}
  GET  /_control/state    connect requests, callbacks posted, stream runs
  POST /_control/reset
  stream options: wav, hangup (after_replies | during_greeting | during_agent_speech),
                  expect_replies, barge_in, barge_wav, max_seconds, out_wav, caller_start_delay

Phone numbers are kept as last-4 digits in the state; secrets are never printed.
"""

import argparse
import asyncio
import base64
import json
import logging
import math
import os
import struct
import sys
import time
import uuid
import wave
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import parse_qsl, urlsplit, urlunsplit

import aiohttp
from aiohttp import web

logger = logging.getLogger("fake_exotel")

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
    """One Voicebot stream session, from Exotel's side."""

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

    # --- carrier message hooks (Exotel format; scripts/fake_twilio.py and fake_vobiz.py override them) ---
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


class FakeExotel:
    def __init__(
        self,
        api_key: str,
        api_token: str,
        account_sid: str,
        outbound_stream_url: str,
        inbound_stream_url: str,
    ) -> None:
        self.api_key = api_key
        self.api_token = api_token
        self.account_sid = account_sid
        self.outbound_stream_url = outbound_stream_url
        self.inbound_stream_url = inbound_stream_url
        self.scenario = Scenario()
        self.connect_requests: list[dict[str, Any]] = []
        self.callbacks: list[dict[str, Any]] = []
        self.calls: dict[str, dict[str, Any]] = {}
        self.runs: dict[str, StreamRun] = {}
        self._tasks: set[asyncio.Task[Any]] = set()
        self.app = web.Application()
        r = self.app.router
        r.add_post("/v1/Accounts/{sid}/Calls/connect", self.handle_connect)
        r.add_post("/v1/Accounts/{sid}/Calls/connect.json", self.handle_connect)
        r.add_get("/v1/Accounts/{sid}/Calls.json", self.handle_list_calls)
        r.add_get("/v1/Accounts/{sid}/Calls/{call_sid}.json", self.handle_call_details)
        r.add_post("/_control/scenario", self.handle_scenario)
        r.add_post("/_control/inbound", self.handle_inbound)
        r.add_get("/_control/state", self.handle_state)
        r.add_post("/_control/reset", self.handle_reset)
        r.add_get("/healthz", lambda _req: web.json_response({"status": "ok", "service": "fake_exotel"}))

    def _spawn(self, coro: Any) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _authorized(self, request: web.Request) -> bool:
        expected = "Basic " + base64.b64encode(f"{self.api_key}:{self.api_token}".encode()).decode()
        return request.headers.get("Authorization", "") == expected

    # --- REST ---------------------------------------------------------------------------
    async def handle_connect(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.Response(status=401, text="Unauthorized")
        form = await request.post()
        sc = self.scenario
        call_sid = uuid.uuid4().hex
        req = {
            "call_sid": call_sid,
            "from_last4": last4(form.get("From")),
            "caller_id_last4": last4(form.get("CallerId")),
            "has_to": "To" in form,
            "url": form.get("Url"),
            "custom_field": form.get("CustomField"),
            "call_type": form.get("CallType"),
            "status_callback_set": bool(form.get("StatusCallback")),
            "status_callback_content_type": form.get("StatusCallbackContentType"),
            "status_callback_events": form.getall("StatusCallbackEvents[]", []),
            "mode": sc.mode,
        }
        self.connect_requests.append(req)

        if sc.mode == "credit":
            body = (
                "<TwilioResponse><RestException><Status>402</Status>"
                "<Message>Insufficient balance</Message></RestException></TwilioResponse>"
            )
            return web.Response(status=402, text=body, content_type="application/xml")

        call = {
            "Sid": call_sid,
            "Status": "in-progress",
            "Direction": "outbound-api",
            "From": form.get("From"),
            "CallerId": form.get("CallerId"),
            "CustomField": form.get("CustomField"),
            "StatusCallback": form.get("StatusCallback"),
            "Events": form.getall("StatusCallbackEvents[]", []),
            "Duration": 0,
            "SuppressCallbacks": sc.suppress_callbacks,
        }
        self.calls[call_sid] = call
        self._spawn(self._drive_outbound(call, sc))

        delay = sc.api_delay
        if sc.mode == "timeout" and delay <= 0:
            delay = 3.0
        if delay > 0:
            await asyncio.sleep(delay)
        return web.json_response(
            {
                "Call": {
                    "Sid": call_sid,
                    "ParentCallSid": None,
                    "AccountSid": self.account_sid,
                    "Status": "in-progress",
                    "Direction": "outbound-api",
                    "Uri": f"/v1/Accounts/{self.account_sid}/Calls/{call_sid}.json",
                }
            }
        )

    async def handle_list_calls(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.Response(status=401, text="Unauthorized")
        return web.json_response({"Calls": []})

    async def handle_call_details(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.Response(status=401, text="Unauthorized")
        call = self.calls.get(request.match_info["call_sid"])
        if not call:
            return web.Response(status=404, text="Not Found")
        return web.json_response(
            {
                "Call": {
                    "Sid": call["Sid"],
                    "Status": call["Status"],
                    "Duration": str(call.get("Duration", 0)),
                    "Details": {"ConversationDuration": call.get("Duration", 0)},
                }
            }
        )

    async def _post_callback(self, call: dict[str, Any], status: str, event_type: Optional[str] = None) -> None:
        url = call.get("StatusCallback")
        if not url or call.get("SuppressCallbacks"):
            return
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        body = {
            "CallSid": call["Sid"],
            "Status": status,
            "CustomField": call.get("CustomField"),
            "DateCreated": now,
            "DateUpdated": now,
            "Direction": "outbound-api",
            "From": call.get("From"),
            "To": call.get("CallerId"),
            "ConversationDuration": call.get("Duration", 0),
            "StartTime": now,
            "EndTime": now if status not in ("ringing", "in-progress") else None,
            "RecordingUrl": None,
        }
        if event_type:
            body["EventType"] = event_type
        http_status = None
        try:
            async with aiohttp.ClientSession() as http:
                async with http.post(url, json=body, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    http_status = resp.status
        except Exception as e:  # noqa: BLE001
            logger.warning("callback post failed: %s", type(e).__name__)
        self.callbacks.append(
            {"call_sid": call["Sid"], "status": status, "event_type": event_type, "http_status": http_status}
        )

    async def _drive_outbound(self, call: dict[str, Any], sc: Scenario) -> None:
        if sc.early_callback:
            await self._post_callback(call, "ringing")  # before the API response (edge case 9.1)
        await asyncio.sleep(sc.ring_delay)
        if not sc.early_callback:
            await self._post_callback(call, "ringing")
        await asyncio.sleep(sc.answer_delay)

        terminal = sc.mode if sc.mode in ("no-answer", "busy", "failed") else None
        if sc.mode == "timeout":
            terminal = "no-answer"
        if terminal:
            call["Status"] = terminal
            await self._post_callback(call, terminal, "terminal")
        else:
            if "answered" in call.get("Events", []):
                await self._post_callback(call, "in-progress", "answered")
            opts = StreamOptions(
                stream_url=self.outbound_stream_url,
                call_sid=call["Sid"],
                from_=call.get("From") or "",
                to=call.get("CallerId") or "",
                account_sid=self.account_sid,
                **_stream_kwargs(sc.stream),
            )
            run = StreamRun(opts)
            self.runs[call["Sid"]] = run
            result = await run.run()
            billed = sc.billed_seconds if sc.billed_seconds is not None else max(1, int(round(result.duration_seconds)))
            call["Duration"] = billed
            call["Status"] = "completed"
            await self._post_callback(call, "completed", "terminal")
            terminal = "completed"

        if sc.duplicate_callback:
            await self._post_callback(call, terminal, "terminal")
        if sc.late_callback:
            await self._post_callback(call, "ringing")
            await self._post_callback(call, "in-progress", "answered")

    # --- control ------------------------------------------------------------------------
    async def handle_scenario(self, request: web.Request) -> web.Response:
        body = await request.json()
        self.scenario = Scenario(**{k: v for k, v in body.items() if k in Scenario.__dataclass_fields__})
        return web.json_response({"ok": True})

    async def handle_inbound(self, request: web.Request) -> web.Response:
        body = await request.json()
        call_sid = body.get("call_sid") or uuid.uuid4().hex
        opts = StreamOptions(
            stream_url=body.get("stream_url") or self.inbound_stream_url,
            call_sid=call_sid,
            from_=body.get("from", ""),
            to=body.get("to", ""),
            account_sid=self.account_sid,
            **_stream_kwargs(body.get("stream", {})),
        )
        run = StreamRun(opts)
        self.runs[call_sid] = run
        self._spawn(run.run())
        return web.json_response({"run_id": call_sid})

    async def handle_state(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "connect_requests": self.connect_requests,
                "callbacks": self.callbacks,
                "runs": {k: v.result.as_dict() for k, v in self.runs.items()},
            }
        )

    async def handle_reset(self, request: web.Request) -> web.Response:
        self.scenario = Scenario()
        self.connect_requests.clear()
        self.callbacks.clear()
        self.calls.clear()
        self.runs.clear()
        return web.json_response({"ok": True})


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


def _with_env_auth(url: str) -> str:
    """Adds user:pass (EXOTEL_STREAM_USERNAME/PASSWORD, else the API key pair) as in the applet URL; never printed."""
    parts = urlsplit(url)
    if parts.username is not None:
        return url
    key = os.environ.get("EXOTEL_STREAM_USERNAME") or os.environ.get("EXOTEL_API_KEY", "")
    token = os.environ.get("EXOTEL_STREAM_PASSWORD") or os.environ.get("EXOTEL_API_TOKEN", "")
    if not key and not token:
        return url
    netloc = f"{key}:{token}@{parts.hostname}" + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, ""))


async def _serve(args: argparse.Namespace) -> None:
    fake = FakeExotel(
        api_key=args.api_key or os.environ.get("FAKE_EXOTEL_API_KEY", "test_key"),
        api_token=args.api_token or os.environ.get("FAKE_EXOTEL_API_TOKEN", "test_token"),
        account_sid=args.account_sid,
        outbound_stream_url=args.outbound_stream_url,
        inbound_stream_url=args.inbound_stream_url,
    )
    runner = web.AppRunner(fake.app)
    await runner.setup()
    site = web.TCPSite(runner, args.host, args.port)
    await site.start()
    logger.info("fake exotel listening on http://%s:%d", args.host, args.port)
    print(json.dumps({"ready": True, "port": args.port}), flush=True)
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await runner.cleanup()


async def _inbound(args: argparse.Namespace) -> int:
    if args.auth_from_env:
        from dotenv import find_dotenv, load_dotenv

        load_dotenv(find_dotenv(), override=False)
    url = _with_env_auth(args.stream_url) if args.auth_from_env else args.stream_url
    opts = StreamOptions(
        stream_url=url,
        call_sid=args.call_sid or uuid.uuid4().hex,
        from_=args.from_phone,
        to=args.to_phone,
        wav=args.wav,
        hangup=args.hangup,
        expect_replies=args.expect_replies,
        barge_in=args.barge_in,
        max_seconds=args.max_seconds,
        out_wav=args.out,
    )
    result = await StreamRun(opts).run()
    print(json.dumps(result.as_dict(), ensure_ascii=False))
    ok = result.error is None and result.agent_bytes > 0 and not result.chunk_size_errors
    return 0 if ok else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Fake Exotel (REST, callbacks, Voicebot stream)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=9090)
    s.add_argument("--account-sid", default="ACfake")
    s.add_argument("--api-key", default=None)
    s.add_argument("--api-token", default=None)
    s.add_argument("--outbound-stream-url", default="ws://127.0.0.1:8765/exotel/stream?direction=outbound")
    s.add_argument("--inbound-stream-url", default="ws://127.0.0.1:8765/exotel/stream")

    i = sub.add_parser("inbound")
    i.add_argument("--stream-url", default="ws://127.0.0.1:8765/exotel/stream")
    i.add_argument("--auth-from-env", action="store_true", help="Basic auth from EXOTEL_API_KEY/TOKEN")
    i.add_argument("--from-phone", required=True)
    i.add_argument("--to-phone", required=True)
    i.add_argument("--call-sid", default=None)
    i.add_argument("--wav", default=None)
    i.add_argument("--out", default=None)
    i.add_argument("--hangup", default="after_replies")
    i.add_argument("--expect-replies", type=int, default=1)
    i.add_argument("--barge-in", action="store_true")
    i.add_argument("--max-seconds", type=float, default=40.0)

    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    if args.cmd == "serve":
        asyncio.run(_serve(args))
    else:
        sys.exit(asyncio.run(_inbound(args)))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Fake Vobiz server + stream client for local testing and CI (Prompt 25 R10.2).

Implements (docs/telephony/vobiz-stream.md):
1. Call API: POST /api/v1/Account/{auth_id}/Call/ (X-Auth-ID / X-Auth-Token, JSON) -> request_uuid;
   DELETE .../Call/{uuid}/ (hang-up); GET .../Call/{uuid}/?status=live and GET .../Call/{uuid}/ (record).
2. Signed callbacks (X-Vobiz-Signature-V3/-V2 + nonces over the base URL): ring_url (Event=Ring),
   answer_url (Event=StartApp, returns XML), hangup_url (Event=Hangup), stream statusCallbackUrl
   (StartStream, PlayedStream). Scenarios send invalid or no signatures.
3. Vobiz stream client (VobizStreamRun): start with extra_headers, 20 ms mu-law media; checks every
   playAudio frame (160 mu-law bytes, audio/x-mulaw, 8000, streamId); answers checkpoints with
   playedStream over the WebSocket and/or the HTTP status callback; clearAudio -> clearedAudio;
   stop -> closes the socket. There is no inbound stop event: the call ends with a WebSocket close.
4. Read-only endpoints for live_readiness: GET /api/v1/auth/me, .../balance/INR, .../numbers.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import random
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlsplit, urlunsplit

import aiohttp
from aiohttp import web

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
AGENT_DIR = os.path.join(ROOT_DIR, "agent")
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

try:
    from agent.call_stream.g711 import pcm16_to_ulaw, ulaw_to_pcm16
    from agent.scripts.fake_stream import Scenario, StreamOptions, StreamResult, StreamRun, _stream_kwargs, last4
except ImportError:
    from call_stream.g711 import pcm16_to_ulaw, ulaw_to_pcm16
    from scripts.fake_stream import Scenario, StreamOptions, StreamResult, StreamRun, _stream_kwargs, last4

logger = logging.getLogger("fake_vobiz")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

VOBIZ_FRAME_PCM_BYTES = 320  # 20 ms @ 8 kHz PCM16 = 160 mu-law bytes


def sign_headers(auth_token: str, url: str, broken: bool = False) -> dict[str, str]:
    """X-Vobiz-Signature-V3/-V2 with 20-digit nonces over the URL without its query string."""
    parts = urlsplit(url)
    base = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    headers: dict[str, str] = {}
    for name, sep in (("X-Vobiz-Signature-V3", "."), ("X-Vobiz-Signature-V2", "")):
        nonce = "".join(random.choice("0123456789") for _ in range(20))
        mac = hmac.new(auth_token.encode(), f"{base}{sep}{nonce}".encode(), hashlib.sha256)
        sig = base64.b64encode(mac.digest()).decode()
        headers[name] = (("B" if sig[0] == "A" else "A") + sig[1:]) if broken else sig
        headers[f"{name}-Nonce"] = nonce
    return headers


async def post_form(url: str, form: dict[str, Any], headers: dict[str, str]) -> tuple[Optional[int], str]:
    try:
        async with aiohttp.ClientSession() as http:
            async with http.post(url, data=form, headers=headers, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                return resp.status, await resp.text()
    except Exception as e:  # noqa: BLE001
        logger.warning("Vobiz callback post failed: %s", type(e).__name__)
        return None, ""


@dataclass
class VobizStreamOptions(StreamOptions):
    extra_headers: str = "{}"
    status_url: str = ""
    played_via: str = "ws"  # ws | http | both | none
    signing: str = "valid"  # valid | invalid | none (HTTP status callbacks)
    ignore_stop: bool = False  # after a stop the call stays live until the API hang-up (lost stop)


@dataclass
class VobizStreamResult(StreamResult):
    checkpoints: int = 0
    played_ws: int = 0
    played_http: int = 0
    played_http_status: list[Optional[int]] = field(default_factory=list)
    played_http_matched: int = 0
    stops_received: int = 0
    cleared_acks: int = 0
    protocol_errors: list[str] = field(default_factory=list)
    stream_id: str = ""


class VobizStreamRun(StreamRun):
    """Vobiz bidirectional stream, from Vobiz's side."""

    caller_chunk_bytes = VOBIZ_FRAME_PCM_BYTES
    agent_media_events = ("playAudio",)
    agent_mark_events = ("checkpoint",)
    agent_clear_events = ("clearAudio",)
    agent_stop_events = ("stop",)

    def __init__(self, opts: VobizStreamOptions, auth_token: str = "") -> None:
        super().__init__(opts)
        self.opts: VobizStreamOptions = opts
        self.auth_token = auth_token
        self.stream_sid = str(uuid.uuid4())
        self.result = VobizStreamResult(call_sid=opts.call_sid, stream_id=self.stream_sid)
        self._seq_int = 0
        self.ws: Optional[aiohttp.ClientWebSocketResponse] = None

    def _next_int_seq(self) -> int:
        self._seq_int += 1
        return self._seq_int

    def _connect_target(self) -> tuple[str, dict[str, str], dict[str, str]]:
        url, headers, _ = self._split_url()
        parts = urlsplit(url)
        if parts.scheme == "wss" and parts.hostname in ("127.0.0.1", "localhost"):
            url = urlunsplit(("ws", parts.netloc, parts.path, parts.query, ""))
        return url, headers, {}

    async def run(self) -> StreamResult:  # type: ignore[override]
        if self.opts.status_url:
            await self._status_callback("StartStream", {"ServiceURL": self.opts.stream_url.split("?")[0]})
        return await super().run()

    def _connected_msg(self) -> Optional[dict[str, Any]]:
        return None  # Vobiz sends no 'connected' event; 'start' is the first message

    async def _receiver(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        self.ws = ws  # kept so the Call API hang-up can close the stream
        await super()._receiver(ws)

    def _start_msg(self, custom_params: dict[str, str]) -> dict[str, Any]:
        return {
            "sequenceNumber": 0,
            "event": "start",
            "start": {
                "callId": self.opts.call_sid,
                "streamId": self.stream_sid,
                "accountId": "500025",
                "tracks": ["inbound"],
                "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000},
            },
            "extra_headers": self.opts.extra_headers,
        }

    def _media_msg(self, pcm: bytes) -> dict[str, Any]:
        return {
            "sequenceNumber": self._next_int_seq(),
            "streamId": self.stream_sid,
            "event": "media",
            "media": {
                "track": "inbound",
                "timestamp": str(int(time.time() * 1000)),
                "chunk": self._chunk,
                "payload": base64.b64encode(pcm16_to_ulaw(pcm)).decode("ascii"),
            },
            "extra_headers": self.opts.extra_headers,
        }

    def _mark_msg(self, name: str) -> dict[str, Any]:
        return {"event": "playedStream", "name": name}

    def _mark_name(self, data: dict[str, Any]) -> str:
        self.result.checkpoints += 1
        if data.get("streamId") != self.stream_sid or not data.get("name"):
            self.result.protocol_errors.append("checkpoint without the active streamId or a name")
        return str(data.get("name") or "")

    def _agent_media_pcm(self, data: dict[str, Any]) -> bytes:
        media = data.get("media") or {}
        if data.get("streamId") != self.stream_sid:
            self.result.protocol_errors.append("playAudio without the active streamId")
        if media.get("contentType") != "audio/x-mulaw" or media.get("sampleRate") != 8000:
            self.result.protocol_errors.append(f"playAudio format {media.get('contentType')}/{media.get('sampleRate')}")
        ulaw = base64.b64decode(media.get("payload", ""))
        if len(ulaw) not in (160, 320, 480):  # whole 20 ms frames, 20-60 ms per chunk (Vobiz recommendation)
            self.result.chunk_size_errors.append(f"playAudio of {len(ulaw)} mu-law bytes (expected 160/320/480)")
        return ulaw_to_pcm16(ulaw)

    async def _deliver_mark(self, ws: aiohttp.ClientWebSocketResponse, name: str) -> bool:
        via = self.opts.played_via
        delivered = False
        if via in ("ws", "both"):
            await ws.send_json(self._mark_msg(name))
            self.result.played_ws += 1
            delivered = True
        if via in ("http", "both") and self.opts.status_url:
            status, text = await self._status_callback("PlayedStream", {"Name": name})
            self.result.played_http += 1
            self.result.played_http_status.append(status)
            try:
                if json.loads(text or "{}").get("matched"):
                    self.result.played_http_matched += 1
            except ValueError:
                pass
            delivered = True
        return delivered

    async def _on_agent_stop(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        # Server-initiated stop: the stream stops and the WebSocket closes (no inbound stop event).
        self.result.stops_received += 1
        if not ws.closed and not self.opts.ignore_stop:
            await ws.close()

    async def _send_stop(self, ws: aiohttp.ClientWebSocketResponse, reason: str) -> None:
        # Vobiz sends no stop event: the caller hanging up closes the WebSocket.
        if self.result.stop_sent or ws.closed:
            return
        self.result.stop_sent = True
        self.result.stop_reason = reason
        await ws.close()

    async def _status_callback(self, event: str, extra: dict[str, Any]) -> tuple[Optional[int], str]:
        form = {
            "From": self.opts.from_,
            "To": self.opts.to,
            "CallUUID": self.opts.call_sid,
            "Event": event,
            "StreamID": self.stream_sid,
            "ParentAuthID": "MA_FAKE",
            "Timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "Error": "",
            **extra,
        }
        headers = {} if self.opts.signing == "none" else sign_headers(self.auth_token, self.opts.status_url, self.opts.signing == "invalid")
        return await post_form(self.opts.status_url, form, headers)


def parse_answer_xml(xml_text: str) -> dict[str, Any]:
    """Stream URL and attributes from answer XML; 'hangup' when the XML has no <Stream>."""
    root = ET.fromstring(xml_text)
    stream = root.find("Stream")
    if stream is None:
        speak = root.find("Speak")
        return {"action": "hangup", "speak": speak.text if speak is not None else None}
    extra_raw = stream.get("extraHeaders") or ""
    extra = dict(p.split("=", 1) for p in extra_raw.split(",") if "=" in p)
    return {
        "action": "stream",
        "url": (stream.text or "").strip(),
        "attrs": dict(stream.attrib),
        "extra_headers": extra,
        "status_url": stream.get("statusCallbackUrl") or "",
    }


@dataclass
class VobizScenario(Scenario):
    signing: str = "valid"  # valid | invalid | none
    hangup_cause_code: int = 0  # e.g. 1010 (out of credits) or 2030 (country barred) at hang-up
    api_status: int = 0  # e.g. 401, 402, 403 from the Call API


class FakeVobiz:
    def __init__(self, auth_id: str, auth_token: str, from_number: str = "+918071387423", public_api_url: str = "") -> None:
        self.auth_id = auth_id
        self.auth_token = auth_token
        self.from_number = from_number
        self.public_api_url = public_api_url.rstrip("/")
        self.scenario = VobizScenario()
        self.connect_requests: list[dict[str, Any]] = []
        self.callbacks: list[dict[str, Any]] = []
        self.hangup_requests: list[str] = []
        self.answers: dict[str, dict[str, Any]] = {}
        self.calls: dict[str, dict[str, Any]] = {}
        self.runs: dict[str, VobizStreamRun] = {}
        self._tasks: set[asyncio.Task[Any]] = set()

        self.app = web.Application()
        r = self.app.router
        r.add_post("/api/v1/Account/{auth_id}/Call/", self.handle_create_call)
        r.add_delete("/api/v1/Account/{auth_id}/Call/{uuid}/", self.handle_hangup)
        r.add_get("/api/v1/Account/{auth_id}/Call/{uuid}/", self.handle_call_get)
        r.add_get("/api/v1/auth/me", self.handle_me)
        r.add_get("/api/v1/Account/{auth_id}/balance/{currency}", self.handle_balance)
        r.add_get("/api/v1/Account/{auth_id}/numbers", self.handle_numbers)
        r.add_post("/_control/scenario", self.handle_scenario)
        r.add_post("/_control/inbound", self.handle_inbound)
        r.add_get("/_control/state", self.handle_state)
        r.add_post("/_control/reset", self.handle_reset)
        r.add_get("/healthz", lambda _req: web.json_response({"status": "ok", "service": "fake_vobiz"}))

    def _spawn(self, coro: Any) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _authorized(self, request: web.Request) -> bool:
        return request.headers.get("X-Auth-ID") == self.auth_id and request.headers.get("X-Auth-Token") == self.auth_token

    # --- Call API -------------------------------------------------------------------------

    async def handle_create_call(self, request: web.Request) -> web.Response:
        if not self._authorized(request) or request.match_info["auth_id"] != self.auth_id:
            return web.json_response({"status": "error", "error": {"code": "INVALID_CREDENTIALS", "message": "Unauthorized"}}, status=401)
        body = await request.json()
        sc = self.scenario
        call_uuid = str(uuid.uuid4())
        self.connect_requests.append(
            {
                "call_uuid": call_uuid,
                "to_last4": last4(body.get("to")),
                "from_last4": last4(body.get("from")),
                "fields": sorted(body.keys()),
                "mode": sc.mode,
            }
        )
        if sc.api_status in (401, 402, 403) or sc.mode in ("credit", "auth", "suspended"):
            status = sc.api_status or {"credit": 402, "auth": 401, "suspended": 403}[sc.mode]
            code = {401: "INVALID_CREDENTIALS", 402: "INSUFFICIENT_BALANCE", 403: "ACCOUNT_INACTIVE"}[status]
            return web.json_response({"status": "error", "error": {"code": code, "message": code.lower()}}, status=status)

        call = {
            "uuid": call_uuid,
            "from": body.get("from", ""),
            "to": body.get("to", ""),
            "answer_url": body.get("answer_url", ""),
            "ring_url": body.get("ring_url", ""),
            "hangup_url": body.get("hangup_url", ""),
            "status": "queued",
            "duration": 0,
            "answered": False,
            "cause_code": 0,
            "hangup_event": asyncio.Event(),
        }
        self.calls[call_uuid] = call
        self._spawn(self._drive_outbound(call, sc))
        delay = sc.api_delay if sc.api_delay > 0 else (3.0 if sc.mode == "timeout" else 0.0)
        if delay > 0:
            await asyncio.sleep(delay)
        return web.json_response({"api_id": str(uuid.uuid4()), "message": "Call fired", "request_uuid": call_uuid})

    async def handle_hangup(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"status": "error", "error": {"code": "INVALID_CREDENTIALS"}}, status=401)
        call_uuid = request.match_info["uuid"]
        self.hangup_requests.append(call_uuid)
        if call_uuid in self.calls:
            self.calls[call_uuid]["hangup_event"].set()
        run = self.runs.get(call_uuid)
        if run is not None and run.ws is not None and not run.ws.closed:
            await run.ws.close()
        if call_uuid not in self.calls:
            return web.json_response({"status": "error", "error": {"code": "NOT_FOUND"}}, status=404)
        return web.Response(status=204)

    async def handle_call_get(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"status": "error", "error": {"code": "INVALID_CREDENTIALS"}}, status=401)
        call = self.calls.get(request.match_info["uuid"])
        if call is None:
            return web.json_response({"status": "error", "error": {"code": "NOT_FOUND"}}, status=404)
        live = call["status"] in ("queued", "ringing", "in-progress")
        if request.query.get("status") == "live":
            if not live:
                return web.json_response({"status": "error", "error": {"code": "NOT_FOUND"}}, status=404)
            return web.json_response({"api_id": "x", "call_status": call["status"], "call_uuid": call["uuid"]})
        return web.json_response(
            {
                "call_uuid": call["uuid"],
                "answer_time": "2026-10-24 12:00:00" if call["answered"] else "",
                "call_duration": call["duration"],
                "hangup_cause_code": call["cause_code"],
            }
        )

    async def handle_me(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"status": "error", "error": {"code": "INVALID_CREDENTIALS"}}, status=401)
        return web.json_response({"auth_id": self.auth_id, "is_active": True})

    async def handle_balance(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"status": "error", "error": {"code": "INVALID_CREDENTIALS"}}, status=401)
        return web.json_response({"currency": "INR", "balance": 25.0, "available_balance": 25.0, "status": "active"})

    async def handle_numbers(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"status": "error", "error": {"code": "INVALID_CREDENTIALS"}}, status=401)
        search = request.query.get("search", "")
        items = [{"e164": self.from_number, "voice_enabled": True}]
        if search and search != self.from_number:
            items = []
        return web.json_response({"items": items, "page": 1, "per_page": 25, "total": len(items)})

    # --- Callbacks ------------------------------------------------------------------------

    async def _callback(self, url: str, form: dict[str, Any], kind: str) -> tuple[Optional[int], str]:
        if not url or self.scenario.suppress_callbacks:
            return None, ""
        sc = self.scenario
        headers = {} if sc.signing == "none" else sign_headers(self.auth_token, url, sc.signing == "invalid")
        status, text = await post_form(url, form, headers)
        self.callbacks.append({"kind": kind, "call_uuid": form.get("CallUUID"), "event": form.get("Event"), "status": form.get("CallStatus"), "http_status": status})
        return status, text

    def _base_form(self, call: dict[str, Any], direction: str = "outbound") -> dict[str, Any]:
        return {"From": call["from"], "To": call["to"], "CallUUID": call["uuid"], "RequestUUID": call["uuid"], "Direction": direction}

    async def _hangup_callback(self, call: dict[str, Any], status: str, cause: str, code: int) -> None:
        call["status"] = status
        call["cause_code"] = code
        form = {
            **self._base_form(call),
            "Event": "Hangup",
            "CallStatus": status,
            "HangupCause": cause,
            "HangupCauseCode": code,
            "Duration": call["duration"],
            "BillDuration": call["duration"],
            "StartTime": "2026-10-24 12:00:00",
            "EndTime": "2026-10-24 12:01:00",
        }
        if call["answered"]:
            form["AnswerTime"] = "2026-10-24 12:00:05"
        await self._callback(call["hangup_url"], form, "hangup")

    async def _drive_outbound(self, call: dict[str, Any], sc: VobizScenario) -> None:
        await asyncio.sleep(sc.ring_delay)
        call["status"] = "ringing"
        await self._callback(call["ring_url"], {**self._base_form(call), "Event": "Ring", "CallStatus": "ringing"}, "ring")
        await asyncio.sleep(sc.answer_delay)

        if sc.hangup_cause_code in (1010, 2030, 2040, 2050):
            await self._hangup_callback(call, "failed" if sc.hangup_cause_code != 1010 else "cancel", "CALL_REJECTED", sc.hangup_cause_code)
            return
        terminal = {"no-answer": ("no-answer", "NO_ANSWER", 3000), "busy": ("busy", "USER_BUSY", 3010), "failed": ("failed", "SERVER_ERROR", 5020), "timeout": ("no-answer", "NO_ANSWER", 6010)}.get(sc.mode)
        if terminal:
            await self._hangup_callback(call, *terminal)
            if sc.duplicate_callback:
                await self._hangup_callback(call, *terminal)
            return

        call["status"] = "in-progress"
        call["answered"] = True
        form = {**self._base_form(call), "Event": "StartApp", "CallStatus": "in-progress", "ALegUUID": call["uuid"]}
        status, xml_text = await self._callback(call["answer_url"], form, "answer")
        result = None
        run = None
        stops = 0
        try:
            answer = parse_answer_xml(xml_text) if status == 200 else {"action": "error"}
        except ET.ParseError:
            answer = {"action": "invalid_xml"}  # Vobiz: 8011 Invalid Answer XML
        self.answers[call["uuid"]] = {k: v for k, v in answer.items() if k != "extra_headers"}
        if answer.get("action") == "stream":
            run = self._make_run(call["uuid"], call["to"], call["from"], answer, sc.stream)
            self.runs[call["uuid"]] = run
            result = await run.run()
            stops = run.result.stops_received
        call["duration"] = sc.billed_seconds if sc.billed_seconds is not None else max(1, int(round(result.duration_seconds if result else 1)))
        if stops and run.opts.ignore_stop:
            # Lost stop: the call stays live until the Call API hang-up (or 20 s)
            try:
                await asyncio.wait_for(call["hangup_event"].wait(), timeout=20)
            except asyncio.TimeoutError:
                pass
            await self._hangup_callback(call, "completed", "NORMAL_CLEARING", 1000 if call["hangup_event"].is_set() else 4010)
        elif stops:
            await self._hangup_callback(call, "completed", "NORMAL_CLEARING", 4010)  # End Of XML Instructions
        else:
            await self._hangup_callback(call, "completed", "NORMAL_CLEARING", 4000)
        if sc.duplicate_callback:
            await self._hangup_callback(call, "completed", "NORMAL_CLEARING", 4000)
        if sc.late_callback:
            await self._callback(call["ring_url"], {**self._base_form(call), "Event": "Ring", "CallStatus": "ringing"}, "ring")

    def _make_run(self, call_uuid: str, caller: str, callee: str, answer: dict[str, Any], stream: dict[str, Any]) -> VobizStreamRun:
        extra = answer.get("extra_headers") or {}
        opts = VobizStreamOptions(
            stream_url=answer["url"],
            call_sid=call_uuid,
            from_=caller,
            to=callee,
            extra_headers=json.dumps(extra),
            status_url=answer.get("status_url", ""),
            played_via=str((stream or {}).get("played_via", "ws")),
            signing=self.scenario.signing,
            ignore_stop=bool((stream or {}).get("ignore_stop", False)),
            **_stream_kwargs(stream),
        )
        return VobizStreamRun(opts, auth_token=self.auth_token)

    # --- Control --------------------------------------------------------------------------

    async def handle_scenario(self, request: web.Request) -> web.Response:
        data = await request.json()
        self.scenario = VobizScenario(
            mode=data.get("mode", "answer"),
            ring_delay=float(data.get("ring_delay", 0.3)),
            answer_delay=float(data.get("answer_delay", 0.3)),
            api_delay=float(data.get("api_delay", 0.0)),
            duplicate_callback=bool(data.get("duplicate_callback", False)),
            late_callback=bool(data.get("late_callback", False)),
            billed_seconds=data.get("billed_seconds"),
            suppress_callbacks=bool(data.get("suppress_callbacks", False)),
            stream=data.get("stream", {}),
            signing=str(data.get("signing", "valid")),
            hangup_cause_code=int(data.get("hangup_cause_code", 0)),
            api_status=int(data.get("api_status", 0)),
        )
        return web.json_response({"status": "ok"})

    async def handle_inbound(self, request: web.Request) -> web.Response:
        """Inbound call: POST the application's Answer URL (Direction=inbound), then drive the stream."""
        data = await request.json()
        call_uuid = str(uuid.uuid4())
        caller = data.get("from", "+919876543210")
        callee = data.get("to", self.from_number)
        answer_url = data.get("answer_url") or f"{self.public_api_url}/webhooks/vobiz/answer"
        form = {"From": caller, "To": callee, "CallUUID": call_uuid, "Direction": "inbound", "CallStatus": "ringing", "Event": "StartApp"}
        status, xml_text = await self._callback(answer_url, form, "answer")
        if status != 200:
            return web.json_response({"call_uuid": call_uuid, "http_status": status, "action": "rejected"})
        answer = parse_answer_xml(xml_text)
        self.answers[call_uuid] = {k: v for k, v in answer.items() if k != "extra_headers"}
        if answer["action"] != "stream":
            return web.json_response({"call_uuid": call_uuid, "http_status": status, "action": "hangup", "speak": answer.get("speak")})
        run = self._make_run(call_uuid, caller, callee, answer, data.get("stream", {}))
        self.runs[call_uuid] = run
        self._spawn(run.run())
        return web.json_response({"call_uuid": call_uuid, "http_status": status, "action": "stream"})

    async def handle_state(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "connect_requests": self.connect_requests,
                "callbacks": self.callbacks,
                "hangup_requests": self.hangup_requests,
                "answers": self.answers,
                "calls": {k: {kk: vv for kk, vv in v.items() if kk not in ("from", "to", "hangup_event")} for k, v in self.calls.items()},
                "runs": {k: v.result.as_dict() for k, v in self.runs.items()},
            }
        )

    async def handle_reset(self, request: web.Request) -> web.Response:
        for t in list(self._tasks):
            t.cancel()
        self.connect_requests.clear()
        self.callbacks.clear()
        self.hangup_requests.clear()
        self.answers.clear()
        self.calls.clear()
        self.runs.clear()
        self.scenario = VobizScenario()
        return web.json_response({"status": "reset"})


async def _serve(args: argparse.Namespace) -> None:
    fake = FakeVobiz(auth_id=args.auth_id, auth_token=args.auth_token, from_number=args.from_number, public_api_url=args.api_url)
    runner = web.AppRunner(fake.app)
    await runner.setup()
    site = web.TCPSite(runner, args.host, args.port)
    await site.start()
    logger.info("Fake Vobiz serving on http://%s:%d", args.host, args.port)
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await runner.cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description="Fake Vobiz server")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="Run the fake Vobiz HTTP server")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=9098)
    s.add_argument("--auth-id", default=os.environ.get("VOBIZ_AUTH_ID", "MA_FAKE"))
    s.add_argument("--auth-token", default=os.environ.get("VOBIZ_AUTH_TOKEN", "fake_vobiz_token"))
    s.add_argument("--from-number", default=os.environ.get("VOBIZ_FROM_NUMBER", "+918071387423"))
    s.add_argument("--api-url", default="http://127.0.0.1:3000")
    args = parser.parse_args()
    if args.cmd == "serve":
        asyncio.run(_serve(args))


if __name__ == "__main__":
    main()

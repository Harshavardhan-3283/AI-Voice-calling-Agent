#!/usr/bin/env python3
"""Fake Twilio server + carrier client for local testing and CI (Prompt 24 R9).

Implements:
1. Calls API (create, fetch, hangup): POST/GET /2010-04-01/Accounts/{AccountSid}/Calls.json
   Basic auth with AccountSid:AuthToken; returns JSON call representations.
2. Signed status callbacks (X-Twilio-Signature: HMAC-SHA1 over URL + sorted form params).
3. Twilio Media Streams client (TwilioStreamRun): 20 ms mu-law frames (160 bytes),
   customParameters in the start event, marks and clear events. Checks that every agent
   media frame is exactly 160 mu-law bytes.
4. Voice webhook trigger (/webhooks/twilio/voice) with signature and TwiML stream runner.
5. Read-only endpoints for live_readiness checks (Accounts/{Sid}.json, IncomingPhoneNumbers, OutgoingCallerIds).
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import logging
import os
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
    from agent.exotel_stream.g711 import pcm16_to_ulaw, ulaw_to_pcm16
    from agent.scripts.fake_exotel import (
        Scenario,
        StreamOptions,
        StreamRun,
        _stream_kwargs,
        last4,
    )
except ImportError:
    from exotel_stream.g711 import pcm16_to_ulaw, ulaw_to_pcm16
    from scripts.fake_exotel import (
        Scenario,
        StreamOptions,
        StreamRun,
        _stream_kwargs,
        last4,
    )

logger = logging.getLogger("fake_twilio")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

TWILIO_FRAME_PCM_BYTES = 320  # 20 ms @ 8 kHz 16-bit PCM = 160 mu-law bytes


def compute_twilio_signature(auth_token: str, url: str, params: dict[str, Any]) -> str:
    """HMAC-SHA1(authToken, url + sorted_keys(k + v))."""
    data = url
    for k in sorted(params.keys()):
        v = params[k]
        if v is not None:
            data += k + str(v)
    mac = hmac.new(auth_token.encode("utf-8"), data.encode("utf-8"), hashlib.sha1)
    return base64.b64encode(mac.digest()).decode("ascii")


@dataclass
class TwilioStreamOptions(StreamOptions):
    custom_parameters: dict[str, str] = field(default_factory=dict)


class TwilioStreamRun(StreamRun):
    """Twilio Media Streams protocol client: 160-byte mu-law frames and camelCase messages."""

    caller_chunk_bytes = TWILIO_FRAME_PCM_BYTES

    def __init__(self, opts: StreamOptions, auth_token: str = "") -> None:
        super().__init__(opts)
        self.auth_token = auth_token

    def _connect_target(self) -> tuple[str, dict[str, str], dict[str, str]]:
        url, headers, _ = self._split_url()
        parts = urlsplit(url)
        if parts.scheme == "wss" and parts.hostname in ("127.0.0.1", "localhost"):
            url = urlunsplit(("ws", parts.netloc, parts.path, parts.query, ""))
        # Twilio sends wss://host/path with no query string; query params were passed in TwiML
        # If public handshake signature validation is enabled, add header
        if self.auth_token:
            headers["X-Twilio-Signature"] = compute_twilio_signature(self.auth_token, url, {})
        params = getattr(self.opts, "custom_parameters", {}) or {}
        return url, headers, params

    def _connected_msg(self) -> dict[str, Any]:
        return {"event": "connected", "protocol": "Call", "version": "1.0.0"}

    def _start_msg(self, custom_params: dict[str, str]) -> dict[str, Any]:
        return {
            "event": "start",
            "sequenceNumber": self._next_seq(),
            "streamSid": self.stream_sid,
            "start": {
                "streamSid": self.stream_sid,
                "callSid": self.opts.call_sid,
                "accountSid": self.opts.account_sid,
                "tracks": ["inbound"],
                "customParameters": custom_params,
                "mediaFormat": {
                    "encoding": "audio/x-mulaw",
                    "sampleRate": 8000,
                    "channels": 1,
                },
            },
        }

    def _media_msg(self, pcm: bytes) -> dict[str, Any]:
        ulaw = pcm16_to_ulaw(pcm)
        return {
            "event": "media",
            "sequenceNumber": self._next_seq(),
            "streamSid": self.stream_sid,
            "media": {
                "track": "inbound",
                "chunk": str(self._chunk),
                "timestamp": str(int((time.monotonic() - self._t0) * 1000)),
                "payload": base64.b64encode(ulaw).decode("ascii"),
            },
        }

    def _stop_msg(self, reason: str) -> dict[str, Any]:
        # Twilio's stop message has no reason field
        return {
            "event": "stop",
            "sequenceNumber": self._next_seq(),
            "streamSid": self.stream_sid,
            "stop": {
                "callSid": self.opts.call_sid,
                "accountSid": self.opts.account_sid,
            },
        }

    def _mark_msg(self, name: str) -> dict[str, Any]:
        return {
            "event": "mark",
            "sequenceNumber": self._next_seq(),
            "streamSid": self.stream_sid,
            "mark": {"name": name},
        }

    def _agent_media_pcm(self, data: dict[str, Any]) -> bytes:
        payload_b64 = data.get("media", {}).get("payload", "")
        ulaw = base64.b64decode(payload_b64)
        # R4.3 / R9.1: Agent audio MUST be sent as 20 ms frames (160 mu-law bytes)
        if len(ulaw) != 160:
            self.result.chunk_size_errors.append(f"Twilio frame was {len(ulaw)} mu-law bytes (expected 160)")
        return ulaw_to_pcm16(ulaw)


@dataclass
class TwilioScenario(Scenario):
    invalid_signature: bool = False
    error_code: int = 0  # 21219, 21215, 20003, etc.


class FakeTwilio:
    """Fake Twilio HTTP server + Media Streams client."""

    def __init__(
        self,
        account_sid: str,
        auth_token: str,
        from_number: str = "+12055550100",
        verified_number: str = "+919876543210",
        outbound_stream_url: str = "",
        public_api_url: str = "",
    ) -> None:
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self.verified_number = verified_number
        self.outbound_stream_url = outbound_stream_url
        self.public_api_url = public_api_url.rstrip("/")

        self.scenario = TwilioScenario()
        self.connect_requests: list[dict[str, Any]] = []
        self.callbacks: list[dict[str, Any]] = []
        self.calls: dict[str, dict[str, Any]] = {}
        self.runs: dict[str, TwilioStreamRun] = {}
        self._tasks: set[asyncio.Task[Any]] = set()

        self.app = web.Application()
        r = self.app.router

        # Calls API
        r.add_post("/2010-04-01/Accounts/{sid}/Calls", self.handle_create_call)
        r.add_post("/2010-04-01/Accounts/{sid}/Calls.json", self.handle_create_call)
        r.add_get("/2010-04-01/Accounts/{sid}/Calls.json", self.handle_list_calls)
        r.add_get("/2010-04-01/Accounts/{sid}/Calls/{call_sid}.json", self.handle_call_details)
        r.add_post("/2010-04-01/Accounts/{sid}/Calls/{call_sid}.json", self.handle_update_call)

        # Readiness check endpoints (R8)
        r.add_get("/2010-04-01/Accounts/{sid}.json", self.handle_account_info)
        r.add_get("/2010-04-01/Accounts/{sid}/IncomingPhoneNumbers.json", self.handle_incoming_numbers)
        r.add_get("/2010-04-01/Accounts/{sid}/OutgoingCallerIds.json", self.handle_outgoing_caller_ids)

        # Control endpoints for tests
        r.add_post("/_control/scenario", self.handle_scenario)
        r.add_post("/_control/inbound", self.handle_inbound)
        r.add_get("/_control/state", self.handle_state)
        r.add_post("/_control/reset", self.handle_reset)
        r.add_get("/healthz", lambda _req: web.json_response({"status": "ok", "service": "fake_twilio"}))

    def _spawn(self, coro: Any) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _authorized(self, request: web.Request) -> bool:
        expected = "Basic " + base64.b64encode(f"{self.account_sid}:{self.auth_token}".encode()).decode()
        return request.headers.get("Authorization", "") == expected

    # --- REST Calls API -----------------------------------------------------------------

    async def handle_create_call(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"code": 20003, "message": "Permission Denied"}, status=401)

        form = await request.post()
        sc = self.scenario
        call_sid = "CA" + uuid.uuid4().hex

        to_num = form.get("To", "")
        from_num = form.get("From", "")
        twiml = form.get("Twiml", "")
        status_callback = form.get("StatusCallback", "")
        events = form.getall("StatusCallbackEvent", [])

        req_info = {
            "call_sid": call_sid,
            "to_last4": last4(to_num),
            "from_last4": last4(from_num),
            "has_twiml": bool(twiml),
            "status_callback": status_callback,
            "events": events,
            "mode": sc.mode,
        }
        self.connect_requests.append(req_info)

        # Scenario mode checks
        if sc.mode == "credit" or sc.error_code == 20003:
            return web.json_response({"code": 20003, "message": "Permission Denied"}, status=401)
        if sc.mode == "21219" or sc.error_code == 21219:
            return web.json_response({"code": 21219, "message": "The 'To' number is not verified"}, status=400)
        if sc.mode == "21215" or sc.error_code == 21215:
            return web.json_response({"code": 21215, "message": "Geo Permission configuration blocked"}, status=400)

        # Parse TwiML to extract stream URL and customParameters
        stream_url = self.outbound_stream_url
        custom_params: dict[str, str] = {}
        if twiml:
            try:
                root = ET.fromstring(twiml)
                stream_elem = root.find(".//Stream")
                if stream_elem is not None:
                    if stream_elem.get("url"):
                        stream_url = stream_elem.get("url") or stream_url
                    for p in stream_elem.findall("Parameter"):
                        name = p.get("name")
                        val = p.get("value")
                        if name and val is not None:
                            custom_params[name] = val
            except Exception as e:
                logger.warning("Failed to parse TwiML: %s", e)

        call = {
            "Sid": call_sid,
            "Status": "queued",
            "Direction": "outbound-api",
            "From": from_num,
            "To": to_num,
            "StatusCallback": status_callback,
            "Events": events,
            "Duration": 0,
            "StreamUrl": stream_url,
            "CustomParameters": custom_params,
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
                "sid": call_sid,
                "account_sid": self.account_sid,
                "status": "queued",
                "direction": "outbound-api",
                "from": from_num,
                "to": to_num,
            },
            status=201,
        )

    async def handle_list_calls(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"code": 20003, "message": "Permission Denied"}, status=401)
        return web.json_response({"calls": list(self.calls.values())})

    async def handle_call_details(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"code": 20003, "message": "Permission Denied"}, status=401)
        call_sid = request.match_info["call_sid"]
        call = self.calls.get(call_sid)
        if not call:
            return web.json_response({"code": 20404, "message": "The requested resource was not found"}, status=404)
        return web.json_response(
            {
                "sid": call["Sid"],
                "status": call["Status"],
                "duration": str(call.get("Duration", 0)),
            }
        )

    async def handle_update_call(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"code": 20003, "message": "Permission Denied"}, status=401)
        call_sid = request.match_info["call_sid"]
        call = self.calls.get(call_sid)
        if not call:
            return web.json_response({"code": 20404, "message": "The requested resource was not found"}, status=404)
        form = await request.post()
        if form.get("Status") == "completed":
            call["Status"] = "completed"
        return web.json_response({"sid": call_sid, "status": call["Status"]})

    # --- Readiness check endpoints ------------------------------------------------------

    async def handle_account_info(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"code": 20003, "message": "Permission Denied"}, status=401)
        return web.json_response({"sid": self.account_sid, "status": "active"})

    async def handle_incoming_numbers(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"code": 20003, "message": "Permission Denied"}, status=401)
        query_phone = request.query.get("PhoneNumber", "").strip()
        numbers = [{"phone_number": self.from_number}]
        if query_phone and query_phone != self.from_number:
            numbers = []
        return web.json_response({"incoming_phone_numbers": numbers})

    async def handle_outgoing_caller_ids(self, request: web.Request) -> web.Response:
        if not self._authorized(request):
            return web.json_response({"code": 20003, "message": "Permission Denied"}, status=401)
        query_phone = request.query.get("PhoneNumber", "").strip()
        numbers = [{"phone_number": self.verified_number}]
        if query_phone and query_phone != self.verified_number:
            numbers = []
        return web.json_response({"outgoing_caller_ids": numbers})

    # --- Callbacks ----------------------------------------------------------------------

    async def _post_callback(self, call: dict[str, Any], call_status: str, duration: Optional[int] = None) -> None:
        url = call.get("StatusCallback")
        if not url or call.get("SuppressCallbacks"):
            return

        body = {
            "CallSid": call["Sid"],
            "AccountSid": self.account_sid,
            "From": call.get("From", ""),
            "To": call.get("To", ""),
            "CallStatus": call_status,
            "Direction": "outbound-api",
            "ApiVersion": "2010-04-01",
        }
        if duration is not None:
            body["CallDuration"] = str(duration)
            body["Duration"] = str(max(1, (duration + 59) // 60))

        # Sign with X-Twilio-Signature
        sig = compute_twilio_signature(self.auth_token, url, body)
        if self.scenario.invalid_signature:
            sig = "invalid_sig_" + sig[:10]

        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Twilio-Signature": sig,
        }

        http_status = None
        try:
            async with aiohttp.ClientSession() as http:
                async with http.post(url, data=body, headers=headers, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    http_status = resp.status
        except Exception as e:
            logger.warning("Twilio callback post failed: %s", type(e).__name__)

        self.callbacks.append(
            {"call_sid": call["Sid"], "status": call_status, "http_status": http_status}
        )

    async def _drive_outbound(self, call: dict[str, Any], sc: TwilioScenario) -> None:
        if sc.early_callback:
            await self._post_callback(call, "ringing")

        await asyncio.sleep(sc.ring_delay)
        if not sc.early_callback and "ringing" in call.get("Events", []):
            await self._post_callback(call, "ringing")

        await asyncio.sleep(sc.answer_delay)

        terminal = sc.mode if sc.mode in ("no-answer", "busy", "failed") else None
        if sc.mode == "timeout":
            terminal = "no-answer"

        if terminal:
            call["Status"] = terminal
            await self._post_callback(call, terminal)
        else:
            call["Status"] = "in-progress"
            if "answered" in call.get("Events", []):
                await self._post_callback(call, "in-progress")

            # Run Media Streams WebSocket connection
            stream_url = call.get("StreamUrl") or self.outbound_stream_url
            custom_params = call.get("CustomParameters") or {}
            opts = TwilioStreamOptions(
                stream_url=stream_url,
                call_sid=call["Sid"],
                from_=call.get("From") or "",
                to=call.get("To") or "",
                account_sid=self.account_sid,
                custom_parameters=custom_params,
                **_stream_kwargs(sc.stream),
            )
            run = TwilioStreamRun(opts, auth_token=self.auth_token)
            self.runs[call["Sid"]] = run
            result = await run.run()

            billed = sc.billed_seconds if sc.billed_seconds is not None else max(1, int(round(result.duration_seconds)))
            call["Duration"] = billed
            call["Status"] = "completed"
            await self._post_callback(call, "completed", duration=billed)
            terminal = "completed"

        if sc.duplicate_callback:
            await self._post_callback(call, terminal, duration=call.get("Duration"))
        if sc.late_callback:
            await self._post_callback(call, "ringing")
            await self._post_callback(call, "in-progress")

    # --- Control / Test Hooks -----------------------------------------------------------

    async def handle_scenario(self, request: web.Request) -> web.Response:
        data = await request.json()
        self.scenario = TwilioScenario(
            mode=data.get("mode", "answer"),
            ring_delay=float(data.get("ring_delay", 0.5)),
            answer_delay=float(data.get("answer_delay", 0.5)),
            api_delay=float(data.get("api_delay", 0.0)),
            duplicate_callback=bool(data.get("duplicate_callback", False)),
            late_callback=bool(data.get("late_callback", False)),
            early_callback=bool(data.get("early_callback", False)),
            billed_seconds=data.get("billed_seconds"),
            suppress_callbacks=bool(data.get("suppress_callbacks", False)),
            invalid_signature=bool(data.get("invalid_signature", False)),
            error_code=int(data.get("error_code", 0)),
            stream=data.get("stream", {}),
        )
        return web.json_response({"status": "ok", "scenario": self.scenario.__dict__})

    async def handle_inbound(self, request: web.Request) -> web.Response:
        """Trigger an inbound call to the API voice webhook and drive its stream."""
        data = await request.json()
        from_phone = data.get("from", self.verified_number)
        to_phone = data.get("to", self.from_number)
        call_sid = "CA" + uuid.uuid4().hex

        webhook_url = f"{self.public_api_url}/webhooks/twilio/voice"
        form_params = {
            "CallSid": call_sid,
            "AccountSid": self.account_sid,
            "From": from_phone,
            "To": to_phone,
            "Direction": "inbound",
        }
        sig = compute_twilio_signature(self.auth_token, webhook_url, form_params)
        if data.get("invalid_signature"):
            sig = "invalid_" + sig

        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Twilio-Signature": sig,
        }

        async with aiohttp.ClientSession() as http:
            async with http.post(webhook_url, data=form_params, headers=headers) as resp:
                twiml_text = await resp.text()
                if resp.status != 200:
                    return web.json_response(
                        {"error": "Webhook returned non-200", "status": resp.status, "body": twiml_text},
                        status=resp.status,
                    )

        # Parse TwiML response
        try:
            root = ET.fromstring(twiml_text)
            stream_elem = root.find(".//Stream")
            if stream_elem is None:
                return web.json_response({"call_sid": call_sid, "twiml": twiml_text, "action": "hangup"})
            stream_url = stream_elem.get("url") or self.outbound_stream_url
            custom_params = {p.get("name"): p.get("value") for p in stream_elem.findall("Parameter")}
        except Exception as e:
            return web.json_response({"error": f"Failed to parse returned TwiML: {e}", "twiml": twiml_text}, status=500)

        # Convert wss:// to ws:// if needed for local test
        parts = urlsplit(stream_url)
        scheme = "ws" if parts.scheme == "wss" else parts.scheme
        target_ws_url = urlunsplit((scheme, parts.netloc, parts.path, parts.query, ""))

        opts = TwilioStreamOptions(
            stream_url=target_ws_url,
            call_sid=call_sid,
            from_=from_phone,
            to=to_phone,
            account_sid=self.account_sid,
            custom_parameters=custom_params,
            **_stream_kwargs(data.get("stream", {})),
        )
        run = TwilioStreamRun(opts, auth_token=self.auth_token)
        self.runs[call_sid] = run
        self._spawn(run.run())
        return web.json_response({"run_id": call_sid, "call_sid": call_sid})

    async def handle_state(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "connect_requests": self.connect_requests,
                "callbacks": self.callbacks,
                "calls": self.calls,
                "runs": {k: v.result.as_dict() for k, v in self.runs.items()},
            }
        )

    async def handle_reset(self, request: web.Request) -> web.Response:
        for t in list(self._tasks):
            t.cancel()
        self.connect_requests.clear()
        self.callbacks.clear()
        self.calls.clear()
        self.runs.clear()
        self.scenario = TwilioScenario()
        return web.json_response({"status": "reset"})


async def _serve(args: argparse.Namespace) -> None:
    fake = FakeTwilio(
        account_sid=args.account_sid,
        auth_token=args.auth_token,
        from_number=args.from_number,
        verified_number=args.verified_number,
        outbound_stream_url=args.stream_url,
        public_api_url=args.api_url,
    )
    runner = web.AppRunner(fake.app)
    await runner.setup()
    site = web.TCPSite(runner, args.host, args.port)
    await site.start()
    logger.info("Fake Twilio serving on http://%s:%d (account=%s)", args.host, args.port, args.account_sid)
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await runner.cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description="Fake Twilio server")
    sub = parser.add_subparsers(dest="cmd", required=True)

    serve_p = sub.add_parser("serve", help="Run the fake Twilio HTTP server")
    serve_p.add_argument("--host", default="127.0.0.1")
    serve_p.add_argument("--port", type=int, default=9099)
    serve_p.add_argument("--account-sid", default=os.environ.get("TWILIO_ACCOUNT_SID", "ACtest"))
    serve_p.add_argument("--auth-token", default=os.environ.get("TWILIO_AUTH_TOKEN", "test_auth_token"))
    serve_p.add_argument("--from-number", default=os.environ.get("TWILIO_FROM_NUMBER", "+12055550100"))
    serve_p.add_argument("--verified-number", default=os.environ.get("TWILIO_TEST_TO_NUMBER", "+919876543210"))
    serve_p.add_argument("--stream-url", default="ws://127.0.0.1:8765/twilio/stream")
    serve_p.add_argument("--api-url", default="http://127.0.0.1:3000")

    args = parser.parse_args()
    if args.cmd == "serve":
        asyncio.run(_serve(args))


if __name__ == "__main__":
    main()

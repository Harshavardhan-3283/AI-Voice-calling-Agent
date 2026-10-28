"""Aiohttp WebSocket server for Exotel Voicebot stream."""

import asyncio
import base64
import hmac
import ipaddress
import json
import logging
import os
from typing import Any, Optional

from aiohttp import WSMsgType, web
from aiohttp.abc import AbstractAccessLogger
from dotenv import find_dotenv, load_dotenv
from livekit.agents import utils

# Process environment wins over .env (tests and run-local.sh pass explicit values).
load_dotenv(find_dotenv(), override=False)

try:
    from agent.api_client import ApiClient
    from agent.exotel_stream.fakes import (
        FakeApiClient,
        FakeTTS,
        ScriptedFakeLLM,
        ScriptedFakeSTT,
        TranscriptScript,
    )
    from agent.exotel_stream.protocols import (
        ExotelProtocol,
        NonceCache,
        StreamProtocol,
        TwilioProtocol,
        VobizProtocol,
        compact_to_uuid,
        twilio_handshake_signature_valid,
        vobiz_signature_check,
        vobiz_token_valid,
    )
    from agent.exotel_stream.session import ExotelStreamSession
    from agent.exotel_stream.tts_cache import default_greeting_cache, tts_cache_enabled, warm_ack_cache
except ImportError:
    from api_client import ApiClient
    from exotel_stream.fakes import (
        FakeApiClient,
        FakeTTS,
        ScriptedFakeLLM,
        ScriptedFakeSTT,
        TranscriptScript,
    )
    from exotel_stream.protocols import (
        ExotelProtocol,
        NonceCache,
        StreamProtocol,
        TwilioProtocol,
        VobizProtocol,
        compact_to_uuid,
        twilio_handshake_signature_valid,
        vobiz_signature_check,
        vobiz_token_valid,
    )
    from exotel_stream.session import ExotelStreamSession
    from exotel_stream.tts_cache import default_greeting_cache, tts_cache_enabled, warm_ack_cache

# Backwards-compatible names for the fake providers
FakeSTT = ScriptedFakeSTT
FakeLLM = ScriptedFakeLLM

logger = logging.getLogger("voice_agent.exotel_stream.server")

MAX_MESSAGE_SIZE = 256 * 1024  # 256 KB
HEARTBEAT_TIMEOUT_SECONDS = 20.0  # 20 seconds


class PathOnlyAccessLogger(AbstractAccessLogger):
    """Access log without the query string: Vobiz stream and status URLs carry the per-call token there."""

    def log(self, request: web.BaseRequest, response: web.StreamResponse, time: float) -> None:
        self.logger.info("%s %s %s %s %.3fs", request.remote, request.method, request.path, response.status, time)


class ExotelStreamServer:
    """Manages WebSocket connections from Exotel Voicebot applets."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        api_client: Optional[ApiClient] = None,
        max_concurrent_calls: Optional[int] = None,
        fake_providers: Optional[bool] = None,
    ) -> None:
        self.host = host or os.environ.get("EXOTEL_STREAM_HOST") or "127.0.0.1"
        self.port = port if port is not None else int(os.environ.get("EXOTEL_STREAM_PORT") or "8765")
        if fake_providers is None:
            self.fake_providers = os.environ.get("EXOTEL_STREAM_FAKE_PROVIDERS", "0").lower() in ("1", "true", "yes")
        else:
            self.fake_providers = fake_providers

        self.transcript_script = TranscriptScript()
        if self.fake_providers:
            # EXOTEL_STREAM_FAKE_DB=1 keeps the real ApiClient (database) with fake STT/LLM/TTS.
            use_real_api = os.environ.get("EXOTEL_STREAM_FAKE_DB", "0").lower() in ("1", "true", "yes")
            self.api_client: Any = api_client or (ApiClient() if use_real_api else FakeApiClient())
            self.stt_provider: Optional[Any] = ScriptedFakeSTT(self.transcript_script)
            self.llm_provider: Optional[Any] = ScriptedFakeLLM()
            self.tts_provider: Optional[Any] = FakeTTS(sample_rate=8000)
            self.vad_provider: Any = False
            logger.info("[ExotelStreamServer] Initialized with FAKE providers for simulation/testing.")
        else:
            self.api_client = api_client or ApiClient()
            self.stt_provider = None
            self.llm_provider = None
            self.tts_provider = None
            self.vad_provider = None

        self.max_concurrent_calls = (
            max_concurrent_calls
            if max_concurrent_calls is not None
            else int(os.environ.get("MAX_CONCURRENT_CALLS", "5"))
        )

        self.active_sessions: dict[str, ExotelStreamSession] = {}
        self._lock = asyncio.Lock()

        self.app = web.Application()
        self.app.router.add_get("/exotel/stream", self.handle_stream)
        self.app.router.add_get("/exotel-voicebot", self.handle_stream)
        self.app.router.add_get("/twilio/stream", self.handle_twilio_stream)
        self.app.router.add_get("/vobiz/stream", self.handle_vobiz_stream)
        self.app.router.add_post("/vobiz/stream-status", self.handle_vobiz_stream_status)
        self._vobiz_nonces = NonceCache()
        self.app.router.add_get("/healthz", self.handle_healthz)
        if self.fake_providers:
            self.app.router.add_post("/_fake/stt-script", self.handle_fake_stt_script)
        self._warm_task: Optional[asyncio.Task[bool]] = None
        self._runner: Optional[web.AppRunner] = None
        self._site: Optional[web.TCPSite] = None
        self._http_ctx: Optional[Any] = None

    @staticmethod
    def stream_credentials() -> tuple[str, str, bool]:
        """(username, password, is_legacy). Dedicated EXOTEL_STREAM_USERNAME/PASSWORD are used when set;
        otherwise the Exotel API key/token (legacy: those then sit in the applet URL)."""
        user = os.environ.get("EXOTEL_STREAM_USERNAME", "")
        pwd = os.environ.get("EXOTEL_STREAM_PASSWORD", "")
        if user or pwd:
            return user, pwd, False
        return os.environ.get("EXOTEL_API_KEY", ""), os.environ.get("EXOTEL_API_TOKEN", ""), True

    @staticmethod
    def client_ip_allowed(request: web.Request) -> bool:
        """Optional allowlist EXOTEL_STREAM_ALLOWED_CIDRS (comma-separated). Behind a tunnel or proxy set
        EXOTEL_STREAM_TRUST_PROXY=1 to use the first X-Forwarded-For address."""
        raw = (os.environ.get("EXOTEL_STREAM_ALLOWED_CIDRS") or "").strip()
        if not raw:
            return True
        ip_str = request.remote or ""
        if (os.environ.get("EXOTEL_STREAM_TRUST_PROXY") or "0").lower() in ("1", "true", "yes"):
            forwarded = request.headers.get("X-Forwarded-For", "")
            if forwarded:
                ip_str = forwarded.split(",")[0].strip()
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            return False
        for cidr in raw.split(","):
            try:
                if ip in ipaddress.ip_network(cidr.strip(), strict=False):
                    return True
            except ValueError:
                continue
        return False

    def authenticate_request(self, request: web.Request) -> bool:
        """Verifies HTTP Basic Authentication header using hmac.compare_digest in constant time."""
        expected_key, expected_token, _legacy = self.stream_credentials()

        # If credentials are not configured, allow connections (e.g. testing)
        if not expected_key and not expected_token:
            return True

        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Basic "):
            return False

        b64_creds = auth_header[6:].strip()
        try:
            raw_creds = base64.b64decode(b64_creds).decode("utf-8")
            if ":" not in raw_creds:
                return False
            key, token = raw_creds.split(":", 1)
        except Exception:
            return False

        return hmac.compare_digest(key, expected_key) and hmac.compare_digest(token, expected_token)

    async def handle_stream(self, request: web.Request) -> web.WebSocketResponse:
        """Handles an incoming WebSocket stream connection."""
        # 1. Source IP (optional allowlist) and authentication
        if not self.client_ip_allowed(request):
            logger.warning("[ExotelStreamServer] Connection from a non-allowlisted address refused")
            return web.Response(status=403, text="Forbidden")
        if not self.authenticate_request(request):
            logger.warning("[ExotelStreamServer] Authentication failed for %s", request.remote)
            return web.Response(
                status=401,
                text="Unauthorized",
                headers={"WWW-Authenticate": 'Basic realm="Exotel Stream"'},
            )
        return await self._serve_stream(request, ExotelProtocol())

    async def handle_twilio_stream(self, request: web.Request) -> web.StreamResponse:
        """Twilio Media Streams (<Connect><Stream>). Authenticated per call by the secret in the start
        message (TwilioProtocol.verify_start). The handshake X-Twilio-Signature is checked and logged;
        it is enforced only with TWILIO_VALIDATE_HANDSHAKE=1 (the signed URL form is UNVERIFIED)."""
        signature = request.headers.get("X-Twilio-Signature", "")
        public_url = (os.environ.get("PUBLIC_STREAM_URL") or "").rstrip("/") + "/twilio/stream"
        sig_ok = twilio_handshake_signature_valid(public_url, signature, os.environ.get("TWILIO_AUTH_TOKEN", ""))
        logger.info(
            "[ExotelStreamServer] Twilio handshake: signature header %s, valid=%s",
            "present" if signature else "absent",
            sig_ok,
        )
        if not sig_ok and (os.environ.get("TWILIO_VALIDATE_HANDSHAKE") or "0").lower() in ("1", "true", "yes"):
            return web.Response(status=403, text="Forbidden")
        return await self._serve_stream(request, TwilioProtocol())

    async def handle_vobiz_stream(self, request: web.Request) -> web.StreamResponse:
        """Vobiz bidirectional <Stream>. The handshake carries no documented signature, so the stream is
        authenticated per call by the token in the URL query / extraHeaders (VobizProtocol.verify_start).
        The optional source-address allowlist (EXOTEL_STREAM_ALLOWED_CIDRS) also applies here."""
        if not self.client_ip_allowed(request):
            logger.warning("[ExotelStreamServer] Vobiz connection from a non-allowlisted address refused")
            return web.Response(status=403, text="Forbidden")
        # The query holds the token: it goes to the protocol only, not into the session's parameters.
        return await self._serve_stream(request, VobizProtocol(query=dict(request.query)), url_params={})

    async def handle_vobiz_stream_status(self, request: web.Request) -> web.Response:
        """statusCallbackUrl of the Vobiz <Stream> (StartStream, PlayedStream, ClearedAudio, DegradedStream,
        DroppedStream, StopStream). Authenticated by the X-Vobiz-Signature headers when present (required
        with VOBIZ_REQUIRE_SIGNATURE=1) and always by the per-call token in the query. Failure: 403, no change."""
        auth_token = os.environ.get("VOBIZ_AUTH_TOKEN", "")
        public = (os.environ.get("PUBLIC_STREAM_URL") or "").rstrip("/")
        sig = vobiz_signature_check(public + request.path, request.headers, auth_token) if public else False
        require_sig = (os.environ.get("VOBIZ_REQUIRE_SIGNATURE") or "0").lower() in ("1", "true", "yes")
        form = await request.post()
        call_uuid = str(form.get("CallUUID") or "")
        direction = request.query.get("dir", "")
        key = compact_to_uuid(request.query.get("callid", "")) if direction == "outbound" else call_uuid
        token_ok = vobiz_token_valid(auth_token, key, direction, request.query.get("token", ""))
        if sig is False or (sig is None and require_sig) or not token_ok:
            logger.warning(
                "[ExotelStreamServer] Vobiz stream status rejected: signature %s, token %s",
                {None: "absent", True: "valid", False: "invalid"}[sig],
                "valid" if token_ok else "invalid",
            )
            return web.json_response({"error": "FORBIDDEN"}, status=403)
        nonce = request.headers.get("X-Vobiz-Signature-V3-Nonce") or request.headers.get("X-Vobiz-Signature-V2-Nonce") or ""
        if sig and self._vobiz_nonces.seen_before(nonce):
            return web.json_response({"ok": True, "ignored": "replayed_nonce"})

        event = str(form.get("Event") or "")
        session = self.active_sessions.get(call_uuid)
        if event == "PlayedStream":
            name = str(form.get("Name") or "")
            if session is not None and name:
                session.handle_mark({"name": name})
            return web.json_response({"ok": True, "matched": session is not None})
        if event in ("DegradedStream", "DroppedStream"):
            logger.warning("[ExotelStreamServer] Vobiz %s for call %s: %s", event, call_uuid, form.get("Error") or "")
        else:
            logger.info("[ExotelStreamServer] Vobiz stream status %s for call %s", event or "(none)", call_uuid)
        return web.json_response({"ok": True})

    async def _serve_stream(
        self,
        request: web.Request,
        protocol: StreamProtocol,
        url_params: Optional[dict[str, str]] = None,
    ) -> web.WebSocketResponse:
        """Carrier-neutral stream loop: the protocol converts messages; the session handles the call."""
        ws = web.WebSocketResponse(
            max_msg_size=MAX_MESSAGE_SIZE,
            autoclose=False,
            autoping=True,
        )
        await ws.prepare(request)

        # 2. Concurrency check: at capacity the session plays a short apology after the start
        #    event and closes with 1000 (1013 would tell Exotel to retry).
        async with self._lock:
            at_capacity = len(self.active_sessions) >= self.max_concurrent_calls
        if at_capacity:
            logger.warning(
                "[ExotelStreamServer] Max concurrent calls reached (%d >= %d). Apology and close.",
                len(self.active_sessions),
                self.max_concurrent_calls,
            )

        # 3. Connection parameters from the URL query (custom parameters of the applet URL)
        if url_params is None:
            url_params = {k: v for k, v in request.query.items()}
        query_call_sid = request.query.get("CallSid") or request.query.get("call_sid") or ""

        # Duplicate call_sid check if provided in query string
        if query_call_sid:
            async with self._lock:
                if query_call_sid in self.active_sessions:
                    logger.warning("[ExotelStreamServer] Duplicate call_sid '%s'. Rejecting with 1008.", query_call_sid)
                    await ws.close(code=1008, message=b"Duplicate call_sid")
                    return ws

        session = ExotelStreamSession(
            ws=ws,
            call_sid=query_call_sid,
            api_client=self.api_client,
            stt_provider=self.stt_provider,
            llm_provider=self.llm_provider,
            tts_provider=self.tts_provider,
            vad_provider=self.vad_provider,
            url_params=url_params,
            capacity_rejected=at_capacity,
            protocol=protocol,
        )

        session_key: Optional[str] = (query_call_sid or None) if not at_capacity else None
        if session_key:
            async with self._lock:
                self.active_sessions[session_key] = session

        logger.info("[ExotelStreamServer] WebSocket connection established (%s)", protocol.name)
        started = False
        warned_media_before_start = False

        try:
            while not ws.closed:
                try:
                    # R2.6 Heartbeat: timeout after 20s of silence
                    msg = await asyncio.wait_for(ws.receive(), timeout=HEARTBEAT_TIMEOUT_SECONDS)
                except asyncio.TimeoutError:
                    logger.info("[ExotelStreamServer] 20s heartbeat timeout. Sending ping.")
                    try:
                        await ws.ping()
                        # Wait an additional 5s for any response
                        msg = await asyncio.wait_for(ws.receive(), timeout=5.0)
                    except asyncio.TimeoutError:
                        logger.warning("[ExotelStreamServer] Heartbeat ping unanswered. Closing connection with 1000.")
                        await ws.close(code=1000, message=b"Heartbeat timeout")
                        break

                if msg.type == WSMsgType.TEXT:
                    # Message size check
                    if len(msg.data.encode("utf-8")) > MAX_MESSAGE_SIZE:
                        logger.warning("[ExotelStreamServer] Message exceeded 256 KB. Closing with 1009.")
                        await ws.close(code=1009, message=b"Message too large")
                        break

                    try:
                        data = json.loads(msg.data)
                    except Exception as err:
                        logger.warning("[ExotelStreamServer] Malformed JSON received: %s", err)
                        continue

                    if not isinstance(data, dict):
                        continue
                    ev = protocol.parse(data)

                    if ev.kind == "connected":
                        logger.info("[ExotelStreamServer] connected event received (%s)", protocol.name)

                    elif ev.kind == "start":
                        if started:
                            logger.warning("[ExotelStreamServer] Second start event ignored")
                            continue
                        if not protocol.verify_start(ev):
                            logger.warning("[ExotelStreamServer] %s stream secret missing or wrong. Closing 1008.", protocol.name)
                            session._finalized = True  # no call was set up
                            await ws.close(code=1008, message=b"Stream authentication failed")
                            break
                        start_data = ev.start
                        call_sid = start_data.get("call_sid", "")

                        # Check duplicate call_sid
                        async with self._lock:
                            if call_sid and call_sid in self.active_sessions and self.active_sessions[call_sid] is not session:
                                logger.warning(
                                    "[ExotelStreamServer] Duplicate call_sid '%s' on start event. Rejecting with 1008.",
                                    call_sid,
                                )
                                session._finalized = True
                                await ws.close(code=1008, message=b"Duplicate call_sid")
                                break

                            if not session_key and call_sid and not at_capacity:
                                session_key = call_sid
                                self.active_sessions[session_key] = session

                        started = True
                        await session.handle_start(start_data)

                    elif ev.kind == "media":
                        if not started:
                            if not warned_media_before_start:
                                logger.warning("[ExotelStreamServer] Media before start ignored")
                                warned_media_before_start = True
                            continue
                        if ev.pcm:
                            session.handle_media_pcm(ev.pcm)

                    elif ev.kind == "mark":
                        session.handle_mark({"name": ev.mark_name})

                    elif ev.kind == "dtmf":
                        await session.handle_dtmf({"digit": ev.digit})

                    elif ev.kind == "cleared":
                        logger.debug("[ExotelStreamServer] playback cleared (%s)", protocol.name)

                    elif ev.kind == "stop":
                        await session.handle_stop(ev.stop)
                        break

                elif msg.type in (WSMsgType.CLOSED, WSMsgType.CLOSING, WSMsgType.CLOSE):
                    logger.info("[ExotelStreamServer] WebSocket closed by client: code=%s", ws.close_code)
                    break
                elif msg.type == WSMsgType.ERROR:
                    logger.error("[ExotelStreamServer] WebSocket error: %s", ws.exception())
                    break

        except asyncio.CancelledError:
            logger.info("[ExotelStreamServer] Session cancelled.")
        except Exception as e:
            logger.error("[ExotelStreamServer] Error during WebSocket stream: %s", e)
        finally:
            # R2.7 Clean disconnection
            async with self._lock:
                if session_key and session_key in self.active_sessions:
                    self.active_sessions.pop(session_key, None)

            if not session._finalized:
                await session.finalize_call(outcome="caller_hung_up")
            else:
                await session.aclose()

            if not ws.closed:
                await ws.close()

            logger.info("[ExotelStreamServer] Cleaned up session %s", session_key)

        return ws

    async def handle_healthz(self, request: web.Request) -> web.Response:
        """Liveness for run-local.sh and live_readiness.py (through the public tunnel)."""
        return web.json_response(
            {
                "status": "ok",
                "service": "exotel_stream",
                "active_sessions": len(self.active_sessions),
                "max_concurrent_calls": self.max_concurrent_calls,
                "fake_providers": self.fake_providers,
            }
        )

    async def handle_fake_stt_script(self, request: web.Request) -> web.Response:
        """Fake mode only: sets the transcripts the fake STT returns for the next caller utterances."""
        body = await request.json()
        lines = [str(x) for x in body.get("transcripts", [])]
        self.transcript_script.set(lines)
        return web.json_response({"ok": True, "count": len(lines)})

    async def start(self) -> None:
        """Starts the aiohttp HTTP/WebSocket server."""
        self._http_ctx = utils.http_context.open()
        await self._http_ctx.__aenter__()
        self._runner = web.AppRunner(self.app, access_log_class=PathOnlyAccessLogger)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, self.host, self.port)
        await self._site.start()
        logger.info("[ExotelStreamServer] Server listening on http://%s:%d/exotel/stream", self.host, self.port)

        _user, _pwd, legacy = self.stream_credentials()
        if legacy and (_user or _pwd):
            logger.warning(
                "[ExotelStreamServer] Stream auth uses EXOTEL_API_KEY/EXOTEL_API_TOKEN (they appear in the "
                "Voicebot URL). Set EXOTEL_STREAM_USERNAME and EXOTEL_STREAM_PASSWORD instead."
            )

        # Warm the 8 kHz acknowledgement clips in the background (disk-cached after the first run).
        if not self.fake_providers and tts_cache_enabled():
            self._warm_task = asyncio.create_task(
                warm_ack_cache(
                    voice=os.environ.get("TTS_VOICE") or "roopa",
                    pace=float(os.environ.get("TTS_PACE") or "1.0"),
                    temperature=float(os.environ.get("TTS_TEMPERATURE") or "0.6"),
                ),
                name="tts_ack_cache_warmup",
            )

    async def stop(self) -> None:
        """Stops the server and cleans up active sessions."""
        if self._warm_task is not None and not self._warm_task.done():
            self._warm_task.cancel()
            try:
                await self._warm_task
            except (asyncio.CancelledError, Exception):
                pass
        await default_greeting_cache.aclose()
        for session in list(self.active_sessions.values()):
            session.close()
        self.active_sessions.clear()

        if self._runner:
            await self._runner.cleanup()

        if self._http_ctx:
            await self._http_ctx.__aexit__(None, None, None)
            self._http_ctx = None
        logger.info("[ExotelStreamServer] Server stopped.")


async def run_server(
    fake_providers: Optional[bool] = None,
    host: Optional[str] = None,
    port: Optional[int] = None,
) -> None:
    """Entrypoint to run the Exotel WebSocket server as a standalone daemon."""
    server = ExotelStreamServer(fake_providers=fake_providers, host=host, port=port)
    await server.start()
    try:
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, asyncio.CancelledError):
        await server.stop()


def main() -> None:
    """CLI entrypoint: python -m agent.exotel_stream [--host H] [--port P] [--fake-providers]."""
    import argparse

    parser = argparse.ArgumentParser(description="Exotel Voicebot WebSocket Server")
    parser.add_argument("--host", default=None, help="Host to bind (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Port to bind (default: 8765)")
    parser.add_argument(
        "--fake-providers",
        "-f",
        action="store_true",
        help="Use fake STT/LLM/TTS providers for offline simulation testing",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    asyncio.run(
        run_server(
            fake_providers=True if args.fake_providers else None,
            host=args.host,
            port=args.port,
        )
    )


if __name__ == "__main__":
    main()

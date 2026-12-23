"""Call stream session: one phone call on the Vobiz stream.

Manages call lifecycle, audio streaming, VAD, STT, LLM, TTS, safety timers
and barge-in for a single call. The carrier's message format is the protocol's job (protocols.py).
"""

import asyncio
import logging
import os
import re
import statistics
import time
from typing import Any, Optional
from urllib.parse import parse_qsl

from aiohttp import web
from livekit.agents import AgentSession, llm
from livekit.agents.llm import FallbackAdapter
from livekit.plugins import silero

try:
    from agent.api_client import ApiClient, StreamStartError
    from agent.call_lifecycle import CallState, TimingConfig
    from agent.call_stream.audio_io import (
        BYTES_PER_SECOND,
        StreamAudioInput,
        StreamAudioOutput,
        strip_wav_header,
    )
    from agent.call_stream.protocols import StreamProtocol, VobizProtocol
    from agent.call_stream.recorder import AGENT, CUSTOMER, CallRecorder, recording_enabled
    from agent.call_stream.transcript_writer import TranscriptWriter
    from agent.echo_guard import EchoGuard
    from agent.lead_scoring import build_sales_lead_summary, compute_lead_score
    from agent.main import (
        TeluguVoiceAgent,
        attach_session_event_handlers,
        build_turn_handling_options,
        build_voice_agent,
        caller_intent,
        create_call_safety_manager,
        get_greeting_text,
        split_greeting_text,
        spoken_name_spellings,
    )
    from agent.metrics_tracker import TurnMetricsTracker
    from agent.normalizer import (
        bind_call_names,
        bind_speech_language,
        live_speech_transform,
    )
    from agent.providers import get_tts_provider
    from agent.providers.cartesia import call_pace, call_voice, local_speaker_context
    from agent.providers.sarvam import (
        SarvamLLMProvider,
        SarvamSTTProvider,
        normalize_tts_language,
        usable_llm_model,
    )
    from agent.safety import CallSafetyManager
    from agent.spoken_lines import (
        GOODBYE_INSTRUCTION,
        greeting_instruction,
        has_said_goodbye,
        mentions_recording_notice,
        rejection_prompt,
    )
    from agent.tools import create_call_tools
    from agent.training_spec import parse_training_spec
except ImportError:
    from api_client import ApiClient, StreamStartError
    from call_lifecycle import CallState, TimingConfig
    from call_stream.audio_io import (
        BYTES_PER_SECOND,
        StreamAudioInput,
        StreamAudioOutput,
        strip_wav_header,
    )
    from call_stream.protocols import StreamProtocol, VobizProtocol
    from call_stream.recorder import AGENT, CUSTOMER, CallRecorder, recording_enabled
    from call_stream.transcript_writer import TranscriptWriter
    from echo_guard import EchoGuard
    from lead_scoring import build_sales_lead_summary, compute_lead_score
    from main import (
        TeluguVoiceAgent,
        attach_session_event_handlers,
        build_turn_handling_options,
        build_voice_agent,
        caller_intent,
        create_call_safety_manager,
        get_greeting_text,
        split_greeting_text,
        spoken_name_spellings,
    )
    from metrics_tracker import TurnMetricsTracker
    from normalizer import (
        bind_call_names,
        bind_speech_language,
        live_speech_transform,
    )
    from providers import get_tts_provider
    from providers.cartesia import call_pace, call_voice, local_speaker_context
    from providers.sarvam import (
        SarvamLLMProvider,
        SarvamSTTProvider,
        normalize_tts_language,
        usable_llm_model,
    )
    from safety import CallSafetyManager
    from spoken_lines import (
        GOODBYE_INSTRUCTION,
        greeting_instruction,
        has_said_goodbye,
        mentions_recording_notice,
        rejection_prompt,
    )
    from tools import create_call_tools
    from training_spec import parse_training_spec

logger = logging.getLogger("voice_agent.call_stream.session")

# In-memory cache populated when Vobiz sends Event=Ring (10-25s before pickup)
_PREWARMED_CALL_CONTEXTS: dict[str, dict[str, Any]] = {}


def prewarm_call_context(call_sid: str, payload: dict[str, Any]) -> None:
    """Called when Vobiz Ring webhook fires so handle_start doesn't wait on HTTP."""
    if call_sid:
        _PREWARMED_CALL_CONTEXTS[call_sid] = payload


# Telugu + English goodbye detector so _end_call_from_tool never double-fires
def mask_phone(phone: Optional[str]) -> str:
    """Last 4 digits only, for logs."""
    digits = re.sub(r"\D", "", phone or "")
    return f"***{digits[-4:]}" if len(digits) >= 4 else "***"


def parse_custom_parameters(raw: Any) -> dict[str, str]:
    """start.custom_parameters is an object; a provider may also send 'k=v&k2=v2'."""
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items()}
    if isinstance(raw, str) and raw:
        return dict(parse_qsl(raw, keep_blank_values=True))
    return {}


def normalize_from_phone(raw: str) -> Optional[str]:
    """Normalizes caller phone number according to R5.2.

    - Removes spaces, dashes, parentheses.
    - Removes leading trunk zero if 11 digits.
    - If 10 digits, prepends +91.
    - Rejects if not a valid E.164 number.
    """
    if not raw or not isinstance(raw, str):
        return None

    cleaned = re.sub(r"[\s\-().]", "", raw.strip())
    if cleaned.startswith("0") and len(cleaned) == 11:
        cleaned = cleaned[1:]

    if len(cleaned) == 10 and cleaned.isdigit():
        return f"+91{cleaned}"

    if cleaned.startswith("+") and re.match(r"^\+[1-9]\d{9,14}$", cleaned):
        return cleaned

    if cleaned.startswith("91") and len(cleaned) == 12 and cleaned.isdigit():
        return f"+{cleaned}"

    return None


INBOUND_GAP_WARN_SECONDS = 1.0  # carriers send caller audio every 20 ms, silence included


class CallStreamSession:
    """Handles one call stream (Vobiz WebSocket) connection."""

    def __init__(
        self,
        ws: web.WebSocketResponse,
        stream_sid: Optional[str] = None,
        call_sid: Optional[str] = None,
        from_phone: Optional[str] = None,
        to_phone: Optional[str] = None,
        direction: str = "inbound",
        api_client: Optional[ApiClient] = None,
        stt_provider: Optional[Any] = None,
        llm_provider: Optional[Any] = None,
        tts_provider: Optional[Any] = None,
        vad_provider: Optional[Any] = None,
        url_params: Optional[dict[str, str]] = None,
        capacity_rejected: bool = False,
        protocol: Optional[StreamProtocol] = None,
    ) -> None:
        self.ws = ws
        self.stream_sid = stream_sid or ""
        self.call_sid = call_sid or ""
        self.raw_from_phone = from_phone or ""
        self.to_phone = to_phone or ""
        self.direction = direction
        self.url_params = dict(url_params or {})
        self.custom_parameters: dict[str, str] = {}
        self.capacity_rejected = capacity_rejected
        # Carrier message format and audio encoding (Vobiz); the session itself is carrier-neutral.
        self.protocol: StreamProtocol = protocol or VobizProtocol()
        # R10: delay from the end of each caller turn to the first agent audio frame
        self._caller_turn_ended_at: Optional[float] = None
        self._turn_delays_ms: list[int] = []
        self._last_caller_audio_at: Optional[float] = None  # inbound gap diagnostics (handle_media_pcm)
        self.reject_reason: Optional[str] = None
        self.api_client = api_client or ApiClient()
        self._custom_stt_provider = stt_provider
        self._custom_llm_provider = llm_provider
        self._custom_tts_provider = tts_provider
        self._custom_vad_provider = vad_provider

        self.t_start = time.time()
        self.t_answered: Optional[float] = None
        self._talk_seconds: Optional[int] = None
        self.call_id: Optional[str] = None
        self.lead_id: Optional[str] = None
        self.context: dict[str, Any] = {}
        self.is_dnc = False

        self.audio_input: Optional[StreamAudioInput] = None
        self.audio_output: Optional[StreamAudioOutput] = None
        self.agent_session: Optional[AgentSession] = None
        self.agent: Optional[TeluguVoiceAgent] = None
        self.safety_manager: Optional[CallSafetyManager] = None
        self.metrics_tracker: Optional[TurnMetricsTracker] = None
        self.echo_guard: Optional[EchoGuard] = None
        self.tools = None

        self._finalized = False
        self._is_greeting_playing = True
        self._session_task: Optional[asyncio.Task[None]] = None
        self._greeting_task: Optional[asyncio.Task[None]] = None
        self._reject_task: Optional[asyncio.Task[None]] = None
        self._reject_mark_name: Optional[str] = None
        self._reject_mark_event = asyncio.Event()
        self._running = True
        self._closed = False
        self._last_filler_played_at: float = 0.0
        self._micro_ack_task: Optional[asyncio.Task[None]] = None
        self._reply_watch: Optional[asyncio.Task[None]] = None
        self._assistant_spoke_in_current_turn: bool = False
        self._has_pending_user_turn: bool = False
        self._greeting_finished_wall: Optional[float] = None

        # Live transcript and recording (shared by every carrier protocol)
        self.transcript_writer: Optional[TranscriptWriter] = None
        self.recorder: Optional[CallRecorder] = None
        self.recording_notice_played = False
        self._tts_unavailable = False
        self._call_t0_wall: Optional[float] = None
        self._spoken_parts: list[str] = []

    async def send_media_chunk(self, pcm_bytes: bytes) -> None:
        """Sends an 8 kHz 16-bit mono PCM chunk to the carrier (encoded by the protocol)."""
        if not self._running or self.ws.closed:
            return
        pcm_bytes = strip_wav_header(pcm_bytes)
        if not pcm_bytes:
            return

        if self._caller_turn_ended_at is not None:
            delay_ms = int((time.monotonic() - self._caller_turn_ended_at) * 1000)
            self._caller_turn_ended_at = None
            self._turn_delays_ms.append(delay_ms)
            logger.info(
                "[Latency] call=%s turn=%d caller_end_to_first_agent_audio_ms=%d",
                self.call_id,
                len(self._turn_delays_ms),
                delay_ms,
            )
        if self.recorder is not None:
            self.recorder.write(AGENT, pcm_bytes)
        await self.ws.send_str(self.protocol.media_message(self.stream_sid, pcm_bytes))

    async def send_mark(self, mark_name: str) -> None:
        """Sends a mark event to the carrier."""
        if not self._running or self.ws.closed:
            return
        await self.ws.send_str(self.protocol.mark_message(self.stream_sid, mark_name))

    async def send_clear(self) -> None:
        """Sends a clear event to the carrier for barge-in / interruption."""
        if not self._running or self.ws.closed:
            return
        await self.ws.send_str(self.protocol.clear_message(self.stream_sid))

    async def _close_stream(self, code: int = 1000, message: bytes = b"") -> None:
        """Server-initiated end of the stream: the protocol's stop message (Vobiz), then the close."""
        if self.ws.closed:
            return
        stop = self.protocol.stop_message(self.stream_sid)
        if stop:
            try:
                await self.ws.send_str(stop)
            except Exception as e:  # noqa: BLE001
                logger.debug("[CallStreamSession] stop message not sent: %s", e)
        await self.ws.close(code=code, message=message)

    def latency_summary(self) -> dict[str, Any]:
        """R10: per-turn delays (ms) from the end of the caller's speech to the first agent audio frame."""
        values = list(self._turn_delays_ms)
        return {
            "turns": len(values),
            "values_ms": values,
            "median_ms": int(statistics.median(values)) if values else None,
            "max_ms": max(values) if values else None,
        }

    def _cancel_reply_watch(self) -> None:
        if self._reply_watch and not self._reply_watch.done():
            self._reply_watch.cancel()
        self._reply_watch = None

    async def _recover_missing_reply(self, delay: float = 5.0) -> None:
        """One recovery per committed caller turn, without repeating any tool actions."""
        await asyncio.sleep(delay)
        session = self.agent_session
        if (not self._running or self._finalized or self.ws.closed or not session
                or not self._has_pending_user_turn or self._is_greeting_playing
                or session.user_state == "speaking" or session.agent_state == "speaking"):
            return
        lang = self._language().lower()
        if not lang.startswith(("te", "en")):
            return
        ctx = self.tools.context
        saved = ctx.callback_state
        line = saved.get("confirmation") if saved.get("turn") == ctx.current_turn_number else None
        if not line:
            line = ("క్షమించండి, మళ్ళీ చెప్తారా అండి?" if lang.startswith("te")
                    else "Sorry, could you repeat that, please?")
        try:
            # Stop an outstanding generation before queueing a recovery behind it.
            if session.current_speech:
                session.interrupt()
            session.say(line, allow_interruptions=True)
        except RuntimeError:
            logger.warning("Could not recover speech on a closing session")

    def _schedule_micro_ack(self) -> None:
        """Speak a brief non-factual acknowledgement if a grounded reply is taking time."""
        if (os.environ.get("ENABLE_MICRO_ACK") or "true").strip().lower() not in ("1", "true", "yes"):
            return
        if self._is_greeting_playing or self._finalized or not self._running or not self._has_pending_user_turn:
            return
        turn_id = len(self._turn_delays_ms) + 1

        if self._micro_ack_task is not None and not self._micro_ack_task.done():
            return

        async def _delayed_filler() -> None:
            await asyncio.sleep(0.6)
            if (
                self._running
                and not self.ws.closed
                and self._has_pending_user_turn
                and not self._assistant_spoke_in_current_turn
                and self._caller_turn_ended_at is not None
                and self.agent_session is not None
                and self.agent_session.user_state != "speaking"
                and self.agent_session.agent_state != "speaking"
                and not (self.safety_manager and self.safety_manager.is_caller_speaking)
            ):
                lang = str(self._language() or "te-IN").lower()
                filler = (
                    "సరే అండి..."
                    if lang.startswith("te")
                    else ("जी..." if lang.startswith("hi") else "Sure...")
                )
                try:
                    if self.agent_session and hasattr(self.agent_session, "say"):
                        self._assistant_spoke_in_current_turn = True
                        self.agent_session.say(filler, allow_interruptions=True, add_to_chat_ctx=False)
                except Exception as e:
                    logger.debug("[CallStreamSession] micro-ack skipped: %s", e)

        self._micro_ack_task = asyncio.create_task(_delayed_filler(), name=f"micro_ack_{turn_id}")

    def _cancel_micro_ack(self) -> None:
        task = self._micro_ack_task
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()
        self._micro_ack_task = None

    async def handle_start(self, start_data: dict[str, Any]) -> None:
        """Processes the stream start event: registers the stream with the API, then either
        starts the agent (action 'accept') or plays a fixed apology line and closes.

        Start event fields used (websocket-protocol page): stream_sid, call_sid, account_sid,
        from, to, custom_parameters, media_format. A 'direction' field is not part of the
        protocol; the direction comes from the API (call row linked by call_sid, else inbound).
        """
        if self.t_answered is None:
            self.t_answered = time.monotonic()
        self.stream_sid = start_data.get("stream_sid") or self.stream_sid
        self.call_sid = start_data.get("call_sid") or self.call_sid
        self.raw_from_phone = start_data.get("from") or self.raw_from_phone
        self.to_phone = start_data.get("to") or self.to_phone

        params = dict(self.url_params)
        params.update(parse_custom_parameters(start_data.get("custom_parameters")))
        self.custom_parameters = params

        media_format = start_data.get("media_format") or {}
        sample_rate = str(media_format.get("sample_rate", "8000"))
        if sample_rate != "8000":
            logger.warning(
                "[CallStreamSession] call_sid=%s media_format.sample_rate=%s; this server expects 8000",
                self.call_sid,
                sample_rate,
            )

        logger.info(
            "[CallStreamSession] start call_sid=%s from=%s to=%s",
            self.call_sid,
            mask_phone(self.raw_from_phone),
            mask_phone(self.to_phone),
        )

        # Local capacity guard (stream server MAX_CONCURRENT_CALLS): apology and close.
        if self.capacity_rejected:
            logger.warning("[CallStreamSession] call_sid=%s rejected: stream server at capacity", self.call_sid)
            self._start_rejection("busy", "capacity")
            return

        # 1. Check if context was already pre-warmed during Vobiz 'Ring' webhook
        lookup_key = self.call_sid or params.get("call_id") or self.call_id
        prewarmed = _PREWARMED_CALL_CONTEXTS.pop(lookup_key, None) if lookup_key else None
        if not prewarmed and params.get("call_id"):
            prewarmed = _PREWARMED_CALL_CONTEXTS.pop(params["call_id"], None)

        if prewarmed and prewarmed.get("context"):
            res = prewarmed
            # Fire-and-forget stream_sid binding in background so audio starts in 0ms
            asyncio.create_task(
                self.api_client.stream_start(
                    call_sid=self.call_sid,
                    stream_sid=self.stream_sid,
                    from_phone=self.raw_from_phone,
                    to_phone=self.to_phone,
                    custom_parameters=params,
                    link_wait_seconds=0.5,
                )
            )
        else:
            try:
                # Cap link_wait_seconds at 1.0s instead of 5.0s so pickup never stalls
                res = await self.api_client.stream_start(
                    call_sid=self.call_sid,
                    stream_sid=self.stream_sid,
                    from_phone=self.raw_from_phone,
                    to_phone=self.to_phone,
                    custom_parameters=params,
                    link_wait_seconds=float(os.environ.get("STREAM_LINK_WAIT_SECONDS") or "1.0"),
                )
            except StreamStartError as e:
                logger.error("[CallStreamSession] call_sid=%s stream-start failed: %s", self.call_sid, e)
                self._finalized = True
                await self.aclose()
                code = 1008 if 400 <= getattr(e, "status", 0) < 500 else 1011
                await self._close_stream(code=code, message=b"Stream start rejected")
                return
            except Exception as e:
                logger.error("[CallStreamSession] call_sid=%s failed to initialize call: %s", self.call_sid, e)
                self._finalized = True
                await self.aclose()
                await self._close_stream(code=1011, message=b"Internal server error")
                return

        self.call_id = res.get("call_id")
        self.lead_id = res.get("lead_id")
        self.context = res.get("context") or {}
        self.is_dnc = bool(res.get("is_dnc", False))
        action = res.get("action") or ("reject_dnc" if self.is_dnc else "accept")
        self.direction = res.get("direction") or self.direction
        if self.context:
            self.context["direction"] = self.direction

        if action == "reject_unknown_number":
            logger.warning(
                "[CallStreamSession] call_sid=%s unknown inbound number %s: apology and close",
                self.call_sid,
                mask_phone(self.to_phone),
            )
            self._start_rejection("unknown_number", "unknown_number")
            return
        if action == "reject_dnc":
            logger.info("[CallStreamSession] call=%s caller is on DNC: apology and close", self.call_id)
            self._start_rejection("dnc", "dnc")
            return
        if action == "reject_busy":
            logger.warning("[CallStreamSession] call=%s concurrency full: apology and close", self.call_id)
            self._start_rejection("busy", "concurrency_full")
            return
        if action == "reject_no_profile":
            logger.warning("[CallStreamSession] call=%s no active business profile: apology and close", self.call_id)
            self._start_rejection("no_profile", "no_business_profile")
            return
        if action != "accept":
            logger.warning("[CallStreamSession] call=%s stream not accepted (%s); closing", self.call_id, action)
            self._finalized = True
            await self.aclose()
            await self._close_stream(code=1000, message=b"Call already ended")
            return

        self._start_call_records()

        # Initialize LiveKit AgentSession with TeluguVoiceAgent (Design A)
        await self._init_agent_session()

    def _start_call_records(self) -> None:
        """Starts the live transcript and (RECORD_CALLS=true) the recording at the call start."""
        self._call_t0_wall = time.time()
        if not self.call_id:
            return
        self.transcript_writer = TranscriptWriter(self.call_id, self.api_client, t0_wall=self._call_t0_wall)
        if recording_enabled():
            try:
                self.recorder = CallRecorder(name=self.call_id)
            except Exception as e:  # noqa: BLE001
                logger.warning("[CallStreamSession] call=%s recording not started: %s", self.call_id, type(e).__name__)
                self.recorder = None

    def _start_rejection(self, kind: str, reason: str) -> None:
        """Plays a short apology in the background (so mark/stop events keep flowing) and closes. The words are
        the LLM's, in the caller's language (spoken_lines.REJECTION_INSTRUCTIONS[kind]); no fixed line.
        The API has already recorded the outcome; the session counts as finalized."""
        self.reject_reason = reason
        self._finalized = True
        self._is_greeting_playing = False
        self._reject_task = asyncio.create_task(self._play_apology_and_close(kind, reason), name="stream_apology")

    async def _rejection_words(self, kind: str, language: str) -> str:
        """The LLM's sentence for a refused call; empty when no LLM answers (the caller then hears silence)."""
        provider = self._custom_llm_provider
        if provider is None:
            if self._custom_tts_provider is not None:
                return ""  # fake/test providers without an LLM: no network call
            provider = SarvamLLMProvider()
        try:
            llm_inst = provider.create_llm() if hasattr(provider, "create_llm") else provider
            ctx = llm.ChatContext()
            ctx.add_message(role="system", content="You speak for a business on a phone call.")
            ctx.add_message(role="system", content=rejection_prompt(kind, language))

            async def _collect() -> str:
                words = ""
                async with llm_inst.chat(chat_ctx=ctx) as stream:
                    async for chunk in stream:
                        delta = getattr(chunk, "delta", None)
                        if delta is not None and delta.content:
                            words += delta.content
                return words.strip()

            return await asyncio.wait_for(_collect(), timeout=6.0)
        except Exception as err:  # noqa: BLE001
            logger.warning("[CallStreamSession] rejection words not generated (%s): silence", type(err).__name__)
            return ""

    async def _synthesize_apology(self, kind: str) -> bytes:
        language = normalize_tts_language(self.context.get("language_mode") or os.environ.get("TTS_LANGUAGE"))
        words = await self._rejection_words(kind, language)
        pcm = b""
        if words:
            logger.info("[CallStreamSession] call_sid=%s rejection (%s): LLM apology, %d chars", self.call_sid, kind, len(words))
            api_key = os.environ.get("SARVAM_API_KEY", "")
            try:
                if self._custom_tts_provider is not None:
                    async for ev in self._custom_tts_provider.synthesize(words):
                        pcm += bytes(ev.frame.data if hasattr(ev, "frame") else ev.data)
                elif api_key and not api_key.startswith("fake_"):
                    voice = str(self.context.get("voice") or os.environ.get("TTS_VOICE") or "")
                    tts_inst = get_tts_provider(language=language).create_tts(
                        voice=voice or None,
                        sample_rate=8000,
                        output_audio_codec=os.environ.get("TTS_OUTPUT_AUDIO_CODEC", "linear16"),
                        language=language,
                    )
                    async for ev in tts_inst.synthesize(words):
                        pcm += bytes(ev.frame.data if hasattr(ev, "frame") else ev.data)
            except Exception as synth_err:
                logger.warning("[CallStreamSession] apology synthesis failed, sending silence: %s", synth_err)
        return pcm or b"\x00\x00" * 1600

    async def _play_apology_and_close(self, kind: str, reason: str) -> None:
        try:
            apology_pcm = await self._synthesize_apology(kind)
            t0 = time.monotonic()
            sent = 0
            offset = 0
            while offset < len(apology_pcm) and self._running and not self.ws.closed:
                step = self.protocol.apology_chunk_bytes
                chunk = self.protocol.pad_chunk(apology_pcm[offset : offset + step])
                offset += step
                # Pace at most 200 ms ahead of real time
                ahead = (sent / BYTES_PER_SECOND) - (time.monotonic() - t0)
                if ahead > 0.2:
                    await asyncio.sleep(ahead - 0.2)
                await self.send_media_chunk(chunk)
                sent += len(chunk)

            # Wait until the carrier confirms the mark (playback reached the end) before closing.
            self._reject_mark_name = f"apology_{reason}_end"
            await self.send_mark(self._reject_mark_name)
            remaining = max(0.0, sent / BYTES_PER_SECOND - (time.monotonic() - t0))
            try:
                await asyncio.wait_for(self._reject_mark_event.wait(), timeout=remaining + 3.0)
            except asyncio.TimeoutError:
                logger.warning("[CallStreamSession] call_sid=%s apology mark not echoed", self.call_sid)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error("[CallStreamSession] call_sid=%s apology playback error: %s", self.call_sid, e)
        finally:
            if not self.ws.closed:
                await self._close_stream(code=1000, message=b"Call rejected: " + reason.encode("ascii"))

    async def _init_agent_session(self) -> None:
        """Sets up AgentSession, audio input/output, providers, tools, and greeting."""
        self.audio_input = StreamAudioInput(sample_rate=8000)
        self.audio_output = StreamAudioOutput(
            send_media_fn=self.send_media_chunk,
            send_mark_fn=self.send_mark,
            send_clear_fn=self.send_clear,
            on_interruption_fn=self._on_barge_in,
            chunk_bytes=self.protocol.chunk_bytes,
            min_chunk_bytes=self.protocol.min_chunk_bytes,
            pad_fn=self.protocol.pad_chunk,
            mark_timeout_after_playback=self.protocol.mark_timeout_after_playback,
        )

        stt_provider = self._custom_stt_provider or SarvamSTTProvider()
        llm_provider = self._custom_llm_provider or SarvamLLMProvider()

        if not self._custom_tts_provider:
            self.context = local_speaker_context(self.context)
        default_voice = os.environ.get("TTS_VOICE") or "kavitha_te_conversation"
        raw_voice = self.context.get("voice") or default_voice
        if raw_voice in ("bulbul-v3", "bulbul:v3", "bulbul:v4", "bulbul:v4-flash", "default", "", None):
            raw_voice = default_voice
        voice_name = raw_voice if self._custom_tts_provider else call_voice(self.context, raw_voice)
        pace = call_pace(self.context.get("language_mode", "te-IN"), 0.92)
        temperature = float(os.environ.get("TTS_TEMPERATURE", "0.65"))
        language_mode = self.context.get("language_mode", "te-IN")
        # Bound in this call's task context before the session starts, so its TTS text transforms share it
        self._speech_language = {"lang": normalize_tts_language(language_mode)}
        bind_speech_language(self._speech_language)
        # Company / agent / project names in Telugu script, so a Telugu reply never switches the voice to an
        # English accent mid-sentence ("Demo Builders" -> "డెమో బిల్డర్స్"); also told to the LLM below
        # The spelling lookup can take over a second. The caller is already waiting, so do not hold the greeting for it.
        self._name_spellings = await spoken_name_spellings(self.context, timeout=0.35)
        bind_call_names(self._name_spellings)
        # Lock speech-to-text to this call's language. Auto-detect (STT_AUTO_DETECT=true) guesses
        # again on every short phone turn and is what mixes Telugu and English into the wrong words.
        auto_detect = os.environ.get("STT_AUTO_DETECT", "false").strip().lower() not in ("0", "false", "no")
        stt_lang = os.environ.get("STT_LANGUAGE") or (
            "auto" if auto_detect else normalize_tts_language(language_mode)
        )
        tts_provider = self._custom_tts_provider or get_tts_provider(language=language_mode)

        if hasattr(stt_provider, "create_stt"):
            stt_instance = stt_provider.create_stt(language=stt_lang, sample_rate=8000)
        else:
            stt_instance = stt_provider

        if hasattr(llm_provider, "create_llm"):
            primary_llm = llm_provider.create_llm()
            fallback_llm = getattr(llm_provider, "create_fallback_llm", lambda: None)()
            if fallback_llm:
                timeout_sec = float(os.environ.get("LLM_TIMEOUT_MS", "4000")) / 1000.0
                llm_instance = FallbackAdapter([primary_llm, fallback_llm], attempt_timeout=timeout_sec)
            else:
                llm_instance = primary_llm
        else:
            llm_instance = llm_provider

        if hasattr(tts_provider, "create_tts"):
            tts_instance = tts_provider.create_tts(
                voice=voice_name,
                sample_rate=8000,
                output_audio_codec=os.environ.get("TTS_OUTPUT_AUDIO_CODEC", "linear16"),
                pace=pace,
                temperature=temperature,
                language=language_mode,
            )
        else:
            tts_instance = tts_provider


        if self._custom_vad_provider is False:
            vad_instance = None
        else:
            vad_instance = self._custom_vad_provider or silero.VAD.load(
                min_silence_duration=float((os.environ.get("VAD_MIN_SILENCE_DURATION") or "").strip() or "0.55"),
            )

        vh_cfg = self.context.get("visit_hours", {}) if isinstance(self.context.get("visit_hours"), dict) else {}
        start_vh = vh_cfg.get("start", os.environ.get("SITE_VISIT_START_HOUR", "06:00"))
        end_vh = vh_cfg.get("end", os.environ.get("SITE_VISIT_END_HOUR", "21:00"))

        async def _on_tool_started(tool_name: str) -> None:
            if tool_name == "request_callback" and self._language().lower().startswith(("te", "en")):
                return  # Direct saved-time confirmation replaces the queued tool filler.
            if self.metrics_tracker:
                self.metrics_tracker.on_tool_called()

            # Safeguard: Spoken fillers only for slow external action tools,
            # never for silent state tools (update_lead_profile, end_call, mark_not_interested, add_to_dnc)
            lang = str(self._language() or "te-IN").lower()
            if lang.startswith("hi"):
                action_fillers = {
                    "book_site_visit": "जी, एक सेकंड, मैं स्लॉट चेक कर रही हूँ...",
                    "book_appointment": "जी, एक सेकंड, मैं स्लॉट चेक कर रही हूँ...",
                    "check_catalog_or_eligibility": "जी, डिटेल्स चेक कर रही हूँ...",
                    "transfer_to_human": "मैं सीनियर मैनेजर से कनेक्ट कर रही हूँ, एक मिनट रुकिए...",
                    "schedule_auto_retry": "जी, मैं टाइमिंग नोट कर रही हूँ...",
                    "request_callback": "जी, मैं टाइमिंग नोट कर रही हूँ...",
                    "send_on_whatsapp": "जी, मैं व्हाट्सएप डिटेल्स भेज रही हूँ...",
                }
            elif lang.startswith("en"):
                action_fillers = {
                    "book_site_visit": "One moment please, checking the available slot...",
                    "book_appointment": "One moment please, checking the appointment slot...",
                    "check_catalog_or_eligibility": "Checking the details for you right now...",
                    "transfer_to_human": "Checking transfer availability for you, please stay on the line...",
                    "schedule_auto_retry": "Sure, noting down your preferred time...",
                    "request_callback": "Sure, noting down your callback time...",
                    "send_on_whatsapp": "Sure, preparing the WhatsApp details for you...",
                }
            else:
                action_fillers = {
                    "book_site_visit": "ఒక్క నిమిషం అండి, ఆ టైమ్ స్లాట్ చెక్ చేస్తున్నాను...",
                    "book_appointment": "ఒక్క నిమిషం అండి, ఆ టైమ్ స్లాట్ చెక్ చేస్తున్నాను...",
                    "check_catalog_or_eligibility": "చూస్తున్నాను సార్, వివరాలు చెక్ చేస్తున్నాను...",
                    "transfer_to_human": "లైవ్ ట్రాన్స్‌ఫర్ చెక్ చేస్తున్నాను అండి, ఒక్క నిమిషం...",
                    "schedule_auto_retry": "సరే అండి, టైమింగ్ నోట్ చేసుకుంటున్నాను...",
                    "request_callback": "సరే అండి, టైమింగ్ నోట్ చేసుకుంటున్నాను...",
                    "send_on_whatsapp": "షూర్ అండి, వాట్సాప్ డీటెయిల్స్ రెడీ చేస్తున్నాను...",
                }
            if tool_name == "transfer_to_human":
                tx_spec = parse_training_spec(self.context)
                if not tx_spec.human_transfer_enabled or not re.match(
                    r"^\+[1-9]\d{6,14}$", (tx_spec.human_transfer_number or "").strip()
                ):
                    return
            if tool_name not in action_fillers:
                return

            now = time.monotonic()
            # Guard against double-speaking:
            # 1. Don't speak filler if assistant already spoke or streamed text in this turn
            # 2. Add cooldown (min 3.0s) so back-to-back tool calls in same turn don't stack fillers
            if self._assistant_spoke_in_current_turn:
                return
            if (now - self._last_filler_played_at) < 3.0:
                return

            self._last_filler_played_at = now
            filler_text = action_fillers[tool_name]
            try:
                if self.agent_session and hasattr(self.agent_session, "say"):
                    self._assistant_spoke_in_current_turn = True
                    self.agent_session.say(filler_text, allow_interruptions=False, add_to_chat_ctx=False)
            except Exception as e:
                logger.debug("[CallStreamSession] filler trigger skipped: %s", e)

        def _sync_end_call(reason: str) -> None:
            asyncio.create_task(self._end_call_from_tool(reason))

        self.tools = create_call_tools(
            call_id=self.call_id or "",
            api_client=self.api_client,
            on_end_call_requested=_sync_end_call,
            on_tool_started=_on_tool_started,
            visit_hours=(start_vh, end_vh),
            language_fn=self._language,
            project_context=self.context,
        )

        async def _safety_say(instruction: str) -> None:
            session = self.agent_session
            if not session or session.user_state == "speaking" or self.safety_manager.is_caller_speaking:
                return
            await session.generate_reply(instructions=instruction, tool_choice="none", allow_interruptions=True)

        async def _safety_end(outcome: str) -> None:
            await self.finalize_call(outcome=outcome)
            await self._close_stream(code=1000)

        self._timing_config = TimingConfig.from_env()
        self.safety_manager = create_call_safety_manager(
            call_id=self.call_id or "",
            say_fnc=_safety_say,
            end_call_fnc=_safety_end,
            timing_config=self._timing_config,
        )

        turn_handling, min_interruption_words, min_interruption_dur = build_turn_handling_options("0.65", "1.6")
        self.turn_handling = turn_handling

        self.echo_guard = EchoGuard(
            min_interruption_words=min_interruption_words,
            min_interruption_duration=min_interruption_dur,
        )

        llm_model_name = usable_llm_model(os.environ.get("LLM_MODEL"))
        stt_info = f"sarvam:saaras:fast:{language_mode}"
        self.metrics_tracker = TurnMetricsTracker(
            call_id=self.call_id or "",
            api_client=self.api_client,
            stt_info=stt_info,
            llm_model=llm_model_name,
            tts_voice=str(getattr(getattr(tts_instance, "_opts", None), "speaker", None) or voice_name),
            tts_pace=pace,
            is_telephony=True,
        )

        # Greeting & shared runtime agent factory (parity with LiveKit entrypoint)
        greeting_text = get_greeting_text(self.context)
        self._opener, self._intro = split_greeting_text(greeting_text, self.context)
        self.agent = build_voice_agent(
            self.context,
            call_id=self.call_id or "",
            api_client=self.api_client,
            echo_guard=self.echo_guard,
            tracker=self.metrics_tracker,
            safety_manager=self.safety_manager,
            session_ref=lambda: self.agent_session,
            tools=self.tools,
            recorded=self.recorder is not None,
            name_spellings=self._name_spellings,
            voice=voice_name,
            speech_language=self._speech_language,
            bind_language_ctx=False,
        )
        self.agent.stream_session = self

        session = AgentSession(
            stt=stt_instance,
            llm=llm_instance,
            tts=tts_instance,
            vad=vad_instance,
            tools=self.tools,
            turn_handling=turn_handling,
            tts_text_transforms=["filter_markdown", "filter_emoji", live_speech_transform],
            aec_warmup_duration=0.0,
        )
        session.input.audio = self.audio_input
        session.output.audio = self.audio_output
        self.agent_session = session

        def _on_user_item() -> None:
            self._cancel_micro_ack()
            self._cancel_reply_watch()
            if not self._is_greeting_playing:
                self._reply_watch = asyncio.create_task(self._recover_missing_reply())
            self._assistant_spoke_in_current_turn = False
            self._has_pending_user_turn = True
            self._spoken_parts.clear()
            if self.agent is not None and not self.agent.call_state_machine.greeting_triggered:
                self.agent.call_state_machine.caller_spoke_before_greeting = True

        def _resolve_assistant_text(raw_str: str) -> str:
            self._cancel_micro_ack()
            self._cancel_reply_watch()
            self._assistant_spoke_in_current_turn = True
            self._has_pending_user_turn = False
            return self._take_spoken_agent_text() or raw_str

        def _mark_user_turn_ended() -> None:
            if not self._is_greeting_playing:
                self._caller_turn_ended_at = time.monotonic()
            self._schedule_micro_ack()

        attach_session_event_handlers(
            session,
            safety_manager=self.safety_manager,
            tracker=self.metrics_tracker,
            echo_guard=self.echo_guard,
            get_tools=lambda: self.tools,
            get_agent=lambda: self.agent,
            is_greeting_playing=lambda: self._is_greeting_playing,
            on_user_item=_on_user_item,
            format_customer_transcript=lambda txt: (txt or "").strip(),
            resolve_assistant_text=_resolve_assistant_text,
            on_transcript_turn=lambda speaker, text, item: self._add_transcript_turn(
                CUSTOMER if speaker == "customer" else AGENT, text, item
            ),
            on_agent_listening=self._confirm_recording_notice,
            on_user_turn_ended=_mark_user_turn_ended,
        )

        session.on("error", self._provider_error)

        # Start agent session (Design A: no LiveKit room)
        await session.start(agent=self.agent)
        self.safety_manager.start()

        logger.info("[CallStreamSession] call=%s opening %s call (LLM greeting)", self.call_id, self.direction)

        # Greeting task waits ~1s for media stabilization, avoids duplicate greetings, and yields if caller speaks first
        async def _speak_greeting() -> None:
            try:
                if self.agent is not None and not self.agent.call_state_machine.try_claim_greeting():
                    logger.info("[CallStreamSession] call=%s duplicate greeting suppressed", self.call_id)
                    return

                stab_delay = max(0.0, float(getattr(self._timing_config, "greeting_stabilization_s", 1.0)))
                if stab_delay > 0:
                    await asyncio.sleep(stab_delay)
                if not self._running or self._finalized:
                    return

                # If caller already spoke before greeting started, listen and answer instead of speaking over them
                if (
                    (self.agent is not None and self.agent.call_state_machine.caller_spoke_before_greeting)
                    or self.safety_manager.is_caller_speaking
                    or self.safety_manager.caller_engaged
                    or self._has_pending_user_turn
                ):
                    logger.info("[CallStreamSession] call=%s caller spoke before greeting; yielding floor", self.call_id)
                    if self.agent is not None:
                        self.agent.call_state_machine.transition(CallState.LISTENING, "caller_spoke_first")
                    return

                # R5: the greeting opener is non-interruptible
                allow_int = os.environ.get("GREETING_ALLOW_INTERRUPTIONS", "0").lower() in ("1", "true")
                opener_text = (self._opener or "").strip()
                call_lang = str(self.context.get("language_mode") or "te-IN").lower()
                # Never speak an ASCII-only English greeting directly via a non-English TTS voice:
                # let the LLM translate/deliver it naturally in the configured call language.
                script_mismatch = bool(opener_text and opener_text.isascii() and not call_lang.startswith("en"))

                if opener_text and self._custom_llm_provider is None and not script_mismatch:
                    # Fix fused Telugu lead name pronunciation (e.g. సైగగన్ -> సాయి గగన్)
                    opener_text = opener_text.replace("సైగగన్", "సాయి గగన్")
                    if self.recorder is not None and not mentions_recording_notice(opener_text):
                        notice = {
                            "te": "ఈ కాల్ రికార్డ్ అవుతోంది అండి.",
                            "en": "This call is being recorded.",
                        }.get(call_lang[:2])
                        if notice:
                            opener_text = f"{notice} {opener_text}"
                    if self.recorder is not None and mentions_recording_notice(opener_text):
                        self._recording_notice_pending = True
                    # Speak directly via TTS instead of waiting for an initial LLM round-trip
                    speech = session.say(
                        opener_text,
                        allow_interruptions=allow_int,
                        add_to_chat_ctx=True,
                    )
                else:
                    speech = session.generate_reply(
                        instructions=greeting_instruction(
                            self._opener,
                            asks_for_lead=bool(self._intro),
                            recorded=self.recorder is not None,
                            language=str(self.context.get("language_mode") or "te-IN"),
                        ),
                        allow_interruptions=allow_int,
                    )

                await speech.wait_for_playout()
                if not speech.interrupted:
                    self._confirm_recording_notice()  # the greeting (with the notice) has played out
                if self.agent is not None:
                    self.agent.conversation_memory.record_agent_response(
                        opener_text or "greeting", is_greeting=True, completed=not speech.interrupted
                    )
                    self.agent.call_state_machine.greeting_completed = True
                    self.agent.call_state_machine.transition(CallState.LISTENING, "greeting_finished")
            except Exception as e:
                logger.warning("[CallStreamSession] Greeting playback finished/interrupted (%s)", type(e).__name__)
            finally:
                self._is_greeting_playing = False
                self._greeting_finished_wall = time.time()

        self._greeting_task = asyncio.create_task(_speak_greeting(), name="stream_greeting_task")

    def note_agent_speech(self, text: str) -> None:
        """Every spoken agent sentence passes here: the recording notice is the LLM's words, so it is found
        in them (the recording's notice_played flag and the call event). The same words are the transcript,
        so the line matches the recording instead of a second rewrite of the reply."""
        clean = (text or "").strip()
        if clean:
            self._spoken_parts.append(clean)
        if self.recorder is not None and not self.recording_notice_played and mentions_recording_notice(text):
            self._recording_notice_pending = True  # counts once that speech has played out (see _on_agent_state)

    def _take_spoken_agent_text(self) -> str:
        parts = self._spoken_parts
        self._spoken_parts = []
        return " ".join(parts).strip()

    def _provider_error(self, event: Any) -> None:
        err = event.error
        status = getattr(err.error, "status_code", None)
        logger.warning("Voice provider error type=%s class=%s recoverable=%s status=%s",
                       err.type, type(err.error).__name__, err.recoverable, status)
        if (err.type == "tts_error" and status in (401, 402, 403) and not err.recoverable
                and self._running and not self._finalized and not self._tts_unavailable):
            self._tts_unavailable = True
            self._recording_notice_pending = False
            self._cancel_reply_watch()
            asyncio.create_task(self._end_unavailable_voice(status))

    async def _end_unavailable_voice(self, status: int) -> None:
        try:
            if self.call_id:
                await self.api_client.log_call_event(self.call_id, "tts_unavailable", {"status": status})
        finally:
            try:
                await self.finalize_call(outcome="tts_unavailable")
            finally:
                await self._close_stream(code=1000)

    def _confirm_recording_notice(self) -> None:
        if self._tts_unavailable:
            return
        if not getattr(self, "_recording_notice_pending", False) or not self._running or self._finalized:
            return
        self._recording_notice_pending = False
        self.recording_notice_played = True
        if self.call_id:
            asyncio.create_task(self.api_client.log_call_event(self.call_id, "recording_notice_played", {}))

    async def _end_call_from_tool(self, outcome: str) -> None:
        """Ends call triggered by tool (e.g. end_call, dnc) without double-goodbye."""
        if self._finalized:
            return

        # 1. If the agent is currently speaking a response in the same turn as the tool call,
        # wait for that speech playout to complete first so we don't talk over ourselves
        if self.agent_session and getattr(self.agent_session, "current_speech", None):
            try:
                await self.agent_session.current_speech.wait_for_playout()
            except Exception:
                pass

        # 2. Check recent assistant messages in chat_ctx first, then fallback to metrics_tracker
        already_said_goodbye = False
        if self.agent_session and hasattr(self.agent_session, "chat_ctx"):
            for msg in reversed(self.agent_session.chat_ctx.messages):
                if getattr(msg, "role", None) == "assistant" and getattr(msg, "content", None):
                    content = str(msg.content)
                    if has_said_goodbye(content):
                        already_said_goodbye = True
                        break
        if not already_said_goodbye and self.metrics_tracker:
            already_said_goodbye = has_said_goodbye(self.metrics_tracker.get_last_agent_text() or "")

        # 3. Only generate a closing line if the agent hasn't already said goodbye in Telugu/English
        if not already_said_goodbye and self.agent_session:
            try:
                speech = self.agent_session.generate_reply(
                    instructions=GOODBYE_INSTRUCTION,
                    allow_interruptions=False,
                )
                await speech.wait_for_playout()
            except Exception as e:
                logger.warning("[CallStreamSession] Error playing closing line: %s", e)

        await self.finalize_call(outcome=outcome)
        await self._close_stream(code=1000)

    def _language(self) -> str:
        """The language the agent is speaking now (follows an in-call switch), else the call's language."""
        if self.agent is not None:
            return self.agent.current_language()
        return str(self.context.get("language_mode") or "te-IN")

    def _on_barge_in(self) -> None:
        """Called when StreamAudioOutput triggers barge-in clear."""
        if self.agent is not None:
            self.agent.call_state_machine.invalidate_turn("barge_in_clear_buffer")
        if self.metrics_tracker:
            self.metrics_tracker.on_interruption_started()

    def handle_media_pcm(self, pcm_bytes: bytes) -> None:
        """Caller audio already decoded to 8 kHz PCM16 by the protocol."""
        now = time.monotonic()
        if self._last_caller_audio_at is not None and now - self._last_caller_audio_at > INBOUND_GAP_WARN_SECONDS:
            # The carrier stopped sending caller audio: voice detection cannot see the caller stop talking until
            # it resumes, so the agent's reply waits (call 5321fdef: a "Hello" turn held open for 9 s).
            logger.warning(
                "[CallStreamSession] call=%s no caller audio from the carrier for %d ms",
                self.call_id,
                int((now - self._last_caller_audio_at) * 1000),
            )
        self._last_caller_audio_at = now
        if self.recorder is not None:
            self.recorder.write(CUSTOMER, pcm_bytes)
        if self.audio_input:
            self.audio_input.push_chunk(pcm_bytes)

    def handle_mark(self, mark_data: dict[str, Any]) -> None:
        """Processes an incoming mark (checkpoint) confirmation from the carrier."""
        mark_name = mark_data.get("name", "")
        if mark_name and mark_name == self._reject_mark_name:
            self._reject_mark_event.set()
        if self.audio_output and mark_name:
            self.audio_output.handle_mark(mark_name)

    async def handle_dtmf(self, dtmf_data: dict[str, Any]) -> None:
        """Logs DTMF digit received from caller."""
        digit = dtmf_data.get("digit", "")
        logger.info("[CallStreamSession] DTMF digit received: %s", digit)
        if self.call_id:
            await self.api_client.log_call_event(self.call_id, "dtmf", {"digit": digit})

    async def handle_stop(self, stop_data: dict[str, Any]) -> None:
        """Handles the stop event from the carrier."""
        reason = stop_data.get("reason", "callended")
        outcome = "caller_hung_up" if reason == "callended" else "completed"
        logger.info("[CallStreamSession] call=%s stop received (reason=%s -> outcome=%s)", self.call_id, reason, outcome)
        await self.finalize_call(outcome=outcome)
        await self.ws.close(code=1000)

    async def finalize_call(self, outcome: str = "completed") -> None:
        """Finalizes call outcome, lead profile, score, metrics, and transcript."""
        if self._finalized:
            return
        self._finalized = True
        if self._talk_seconds is None:
            if self.t_answered is not None:
                self._talk_seconds = max(0, int(round(time.monotonic() - self.t_answered)))
            else:
                self._talk_seconds = max(0, int(round(time.time() - self.t_start)))

        if self._greeting_task and not self._greeting_task.done():
            self._greeting_task.cancel()
            try:
                await self._greeting_task
            except (asyncio.CancelledError, Exception):
                pass

        if self.safety_manager:
            self.safety_manager.stop()

        await self._finish_call_records()

        if self._turn_delays_ms:
            lat = self.latency_summary()
            logger.info(
                "[Latency] call=%s turns=%d median_ms=%s max_ms=%s",
                self.call_id,
                lat["turns"],
                lat["median_ms"],
                lat["max_ms"],
            )

        duration_seconds = self._talk_seconds or 0
        profile_payload = None

        if self.tools is not None and self.call_id:
            ctx_profile = getattr(self.tools.context, "lead_profile", {})
            b_state = getattr(self.tools.context, "booking_state", {})
            c_state = getattr(self.tools.context, "callback_state", {})
            marked_ni = getattr(self.tools.context, "marked_not_interested", False)
            added_dnc = getattr(self.tools.context, "added_to_dnc", False)
            turns = getattr(self.metrics_tracker, "transcript", []) if self.metrics_tracker else []
            caller_text = " ".join(
                str(turn.get("text") or "")
                for turn in turns
                if str(turn.get("role") or "") == "user"
            )
            heard = caller_intent(caller_text)
            scheduled_callback = bool(
                c_state.get("datetime") or (c_state.get("date") and c_state.get("time"))
            )
            if b_state.get("has_booked") or heard == "appointment_booked" or (
                scheduled_callback and heard != "not_interested"
            ):
                outcome = "appointment_booked"
            elif c_state.get("has_callback") or heard == "callback_requested":
                outcome = "callback_requested"
            elif added_dnc:
                outcome = "dnc"
            elif marked_ni or heard == "not_interested":
                outcome = "not_interested"
            score, score_reasons = compute_lead_score(
                profile=ctx_profile,
                has_booked=b_state.get("has_booked", False),
                marked_not_interested=marked_ni,
                added_to_dnc=added_dnc,
                outcome=outcome,
                duration_seconds=duration_seconds,
            )
            summary = build_sales_lead_summary(
                name=self.context.get("lead_name"),
                score=score,
                profile=ctx_profile,
                booking_state=b_state,
                callback_state=c_state,
                duration_seconds=duration_seconds,
                outcome=outcome,
            )
            profile_payload = {
                "profile": ctx_profile,
                "score": score,
                "score_reasons": score_reasons,
                "last_summary": summary,
            }
            try:
                await self.api_client.save_lead_profile(self.call_id, profile_payload)
            except Exception as e:
                logger.error("[CallStreamSession] Error saving lead profile: %s", e)

        if self.metrics_tracker and not self.metrics_tracker.is_finalized:
            try:
                await self.metrics_tracker.finalize_call(
                    outcome,
                    profile_data=profile_payload,
                    duration_seconds=duration_seconds,
                )
            except Exception as e:
                logger.error("[CallStreamSession] metrics_tracker.finalize_call failed: %s", e)

        # Notify API of final outcome and duration
        if self.call_id:
            try:
                await self.api_client.update_call_outcome(
                    self.call_id,
                    {
                        "status": "completed",
                        "outcome": outcome,
                        "duration_seconds": duration_seconds,
                    },
                )
            except Exception as e:
                logger.error("[CallStreamSession] Error updating call outcome: %s", e)

        if self.call_id:
            # Transcript and recording are complete: the CRM may now take its final snapshot.
            await self.api_client.log_call_event(
                self.call_id,
                "session_finalized",
                {"turns": self.transcript_writer._seq if self.transcript_writer else 0},
            )

        await self.aclose()

    def _add_transcript_turn(self, speaker: str, text: str, item: Any) -> None:
        """Queues one completed turn for the live transcript (non-blocking)."""
        if self.transcript_writer is None or not text:
            return
        if getattr(self, "_last_turn_speaker", None) == speaker and getattr(self, "_last_turn_text", None) == text:
            return
        self._last_turn_speaker = speaker
        self._last_turn_text = text
        try:
            metrics = getattr(item, "metrics", None) or {}
            started = metrics.get("started_speaking_at") or getattr(item, "created_at", None)
            ended = metrics.get("stopped_speaking_at") or time.time()
            # Guard opening transcript alignment: if a caller response finishes after greeting
            # playout ended, never backdate started_at before the greeting finished.
            if (
                speaker == CUSTOMER
                and not self._is_greeting_playing
                and self._greeting_finished_wall is not None
                and self.transcript_writer._seq >= 1
                and started is not None
                and started < self._greeting_finished_wall
            ):
                started = self._greeting_finished_wall
            if ended is not None and started is not None and ended < started:
                ended = started
            self.transcript_writer.add_turn(
                speaker,
                text,
                started_at=started,
                ended_at=ended,
                interrupted=bool(getattr(item, "interrupted", False)),
            )
        except Exception as e:  # noqa: BLE001
            logger.warning("[Transcript] call=%s turn not queued: %s", self.call_id, type(e).__name__)

    async def _interrupt_current_speech(self, timeout: float = 1.0) -> None:
        """Stops agent speech in progress so its interrupted turn reaches the transcript."""
        speech = getattr(self.agent_session, "current_speech", None) if self.agent_session else None
        if speech is None or speech.done():
            return
        try:
            speech.interrupt(force=True)
        except Exception:  # noqa: BLE001
            return
        deadline = time.monotonic() + timeout
        while not speech.done() and time.monotonic() < deadline:
            await asyncio.sleep(0.02)
        await asyncio.sleep(0)

    async def _finish_call_records(self) -> None:
        """Flushes the live transcript and saves (or deletes) the recording. Never raises."""
        try:
            if self.transcript_writer is not None:
                await self._interrupt_current_speech()
                await self.transcript_writer.aclose(timeout=3.0)
        except Exception as e:  # noqa: BLE001
            logger.warning("[Transcript] call=%s flush error: %s", self.call_id, type(e).__name__)

        recorder, self.recorder = self.recorder, None
        if recorder is None or not self.call_id:
            return
        try:
            meta: Optional[dict[str, Any]] = None
            if self.recording_notice_played:
                meta = await asyncio.to_thread(recorder.finish)
                if not meta:
                    logger.warning("[Recorder] call=%s recorder.finish returned no metadata", self.call_id)
                else:
                    logger.info(
                        "[Recorder] call=%s recording successfully finalized: %s (%d bytes)",
                        self.call_id,
                        meta.get("path"),
                        meta.get("size_bytes", 0),
                    )
            else:
                # No notice, no recording.
                await asyncio.to_thread(recorder.discard)
                logger.info("[Recorder] call=%s recording notice not played: recording deleted", self.call_id)
            payload = {
                "path": meta["path"] if meta else None,
                "format": meta["format"] if meta else None,
                "duration_ms": meta["duration_ms"] if meta else None,
                "size_bytes": meta["size_bytes"] if meta else None,
                "channels": meta["channels"] if meta else None,
                "notice_played": bool(self.recording_notice_played and meta),
            }
            await self.api_client.save_call_recording(self.call_id, payload)
        except Exception as e:  # noqa: BLE001
            logger.warning("[Recorder] call=%s recording not saved: %s", self.call_id, type(e).__name__)

    async def aclose(self) -> None:
        """Asynchronously cleans up audio I/O, pending speech tasks, and agent session."""
        if not self._running and self._closed:
            return
        self._running = False
        self._closed = True
        self._cancel_reply_watch()
        self._cancel_micro_ack()

        # 0. Unexpected disconnect without finalize_call: record 'disconnected' cleanly before saving records
        if not self._finalized and self.call_id and self.agent_session is not None:
            try:
                if self.agent is not None:
                    self.agent.call_state_machine.invalidate_turn("unexpected_disconnect")
                    self.agent.call_state_machine.transition(CallState.CALL_FAILED, "unexpected_disconnect")
                await self.finalize_call(outcome="disconnected")
            except Exception as err:
                logger.debug("[CallStreamSession] unexpected disconnect finalize skipped: %s", err)

        # A session closed without finalize: finish recording so audio is preserved
        if self.recorder is not None:
            try:
                if self.call_id:
                    await self._finish_call_records()
                else:
                    self.recorder.discard()
                    self.recorder = None
            except Exception:
                pass
        if self.transcript_writer is not None:
            await self.transcript_writer.aclose(timeout=1.0)

        # 1. Cancel and await greeting / apology tasks if still in flight
        if self._reject_task and not self._reject_task.done() and self._reject_task is not asyncio.current_task():
            self._reject_task.cancel()
            try:
                await self._reject_task
            except (asyncio.CancelledError, Exception):
                pass
        if self._greeting_task and not self._greeting_task.done():
            self._greeting_task.cancel()
            try:
                await self._greeting_task
            except (asyncio.CancelledError, Exception):
                pass

        # 2. Stop safety manager
        if self.safety_manager:
            self.safety_manager.stop()

        # 3. Cleanly close agent session and cancel any speech tasks
        if self.agent_session:
            try:
                activity = getattr(self.agent_session, "_activity", None)
                if activity:
                    try:
                        activity.interrupt(force=True)
                    except Exception:
                        pass
                await self.agent_session.aclose()
            except Exception as e:
                logger.debug("[CallStreamSession] Error closing agent session: %s", e)

        # 4. Close audio I/O
        if self.audio_input:
            self.audio_input.close()
        if self.audio_output:
            await self.audio_output.aclose()

    def close(self) -> None:
        """Synchronous cleanup fallback; triggers aclose asynchronously if event loop is running."""
        self._running = False
        if not self._closed:
            self._closed = True
            if self._greeting_task and not self._greeting_task.done():
                self._greeting_task.cancel()
            if self._reject_task and not self._reject_task.done():
                self._reject_task.cancel()
            if self.safety_manager:
                self.safety_manager.stop()
            if self.audio_input:
                self.audio_input.close()
            if self.audio_output:
                self.audio_output.close()
            if self.agent_session:
                try:
                    loop = asyncio.get_running_loop()
                    loop.create_task(self.agent_session.aclose())
                except RuntimeError:
                    pass

"""Exotel Voicebot WebSocket stream session.

Manages call lifecycle, audio streaming, VAD, STT, LLM, TTS, safety timers,
and barge-in for a single phone call connected via Exotel Voicebot applet.
"""

import asyncio
import base64
import logging
import os
import re
import statistics
import time
from typing import Any, Optional
from urllib.parse import parse_qsl

from aiohttp import web
from livekit.agents import (
    AgentSession,
    PreemptiveGenerationOptions,
    TurnHandlingOptions,
)
from livekit.agents.llm import FallbackAdapter
from livekit.agents.metrics import (
    EOUMetrics,
    InterruptionMetrics,
    LLMMetrics,
    TTSMetrics,
)
from livekit.agents.voice.turn import EndpointingOptions, InterruptionOptions
from livekit.plugins import silero

try:
    from agent.api_client import ApiClient, StreamStartError
    from agent.audio_cache import set_ack_cache_allowed
    from agent.echo_guard import EchoGuard
    from agent.exotel_stream.audio_io import (
        BYTES_PER_SECOND,
        ExotelAudioInput,
        ExotelAudioOutput,
    )
    from agent.exotel_stream.protocols import ExotelProtocol, StreamProtocol
    from agent.exotel_stream.recorder import AGENT, CUSTOMER, CallRecorder, recording_enabled
    from agent.exotel_stream.transcript_writer import TranscriptWriter
    from agent.exotel_stream.tts_cache import (
        ack_cache_ready,
        default_greeting_cache,
        greeting_is_lead_independent,
        iter_frames,
        tts_cache_enabled,
    )
    from agent.lead_scoring import build_sales_lead_summary, compute_lead_score
    from agent.main import (
        TeluguVoiceAgent,
        format_system_prompt,
        get_greeting_text,
        split_greeting_text,
    )
    from agent.metrics_tracker import TurnMetricsTracker, clean_plain_text
    from agent.normalizer import (
        normalize_telugu_speech,
        normalizer_transform,
    )
    from agent.providers.sarvam import (
        SarvamLLMProvider,
        SarvamSTTProvider,
        SarvamTTSProvider,
    )
    from agent.safety import CallSafetyManager
    from agent.tools import create_call_tools
except ImportError:
    from api_client import ApiClient, StreamStartError
    from audio_cache import set_ack_cache_allowed
    from echo_guard import EchoGuard
    from exotel_stream.audio_io import (
        BYTES_PER_SECOND,
        ExotelAudioInput,
        ExotelAudioOutput,
    )
    from exotel_stream.protocols import ExotelProtocol, StreamProtocol
    from exotel_stream.recorder import AGENT, CUSTOMER, CallRecorder, recording_enabled
    from exotel_stream.transcript_writer import TranscriptWriter
    from exotel_stream.tts_cache import (
        ack_cache_ready,
        default_greeting_cache,
        greeting_is_lead_independent,
        iter_frames,
        tts_cache_enabled,
    )
    from lead_scoring import build_sales_lead_summary, compute_lead_score
    from main import (
        TeluguVoiceAgent,
        format_system_prompt,
        get_greeting_text,
        split_greeting_text,
    )
    from metrics_tracker import TurnMetricsTracker, clean_plain_text
    from normalizer import (
        normalize_telugu_speech,
        normalizer_transform,
    )
    from providers.sarvam import (
        SarvamLLMProvider,
        SarvamSTTProvider,
        SarvamTTSProvider,
    )
    from safety import CallSafetyManager
    from tools import create_call_tools

logger = logging.getLogger("voice_agent.exotel_stream.session")

DNC_APOLOGY_TEXT = "క్షమించండి, మీ నంబర్ మా కాల్ జాబితాలో లేదు. ధన్యవాదాలు."
# Fixed apology lines for rejected inbound streams (NEEDS NATIVE REVIEW).
UNKNOWN_NUMBER_APOLOGY_TEXT = "క్షమించండి, ఈ నంబర్ ప్రస్తుతం సేవలో లేదు. ధన్యవాదాలు."
BUSY_APOLOGY_TEXT = "క్షమించండి, ప్రస్తుతం మా లైన్లు బిజీగా ఉన్నాయి. దయచేసి కొద్దిసేపటి తర్వాత మళ్ళీ కాల్ చేయండి. ధన్యవాదాలు."
NO_PROFILE_APOLOGY_TEXT = "క్షమించండి, ప్రస్తుతం మా సిస్టమ్ అందుబాటులో లేదు. దయచేసి కాసేపటి తర్వాత ప్రయత్నించండి."

# Recording notices per language, spoken right after the AI disclosure when RECORD_CALLS is true.
RECORDING_NOTICES = {
    "te-IN": "ఈ కాల్ నాణ్యత కోసం రికార్డ్ చేయబడుతుంది అండి.",
    "kn-IN": "ಈ ಕರೆಯನ್ನು ಗುಣಮಟ್ಟದ ಪರಿಶೀಲನೆಗಾಗಿ ರೆಕಾರ್ಡ್ ಮಾಡಲಾಗುತ್ತದೆ.",
    "hi-IN": "यह कॉल गुणवत्ता के लिए रिकॉर्ड की जा रही है।",
    "ta-IN": "இந்த அழைப்பு தரத்திற்காக பதிவு செய்யப்படுகிறது.",
    "en-IN": "This call is being recorded for quality purposes.",
}

AI_DISCLOSURE_ENDS = {
    "te-IN": "అసిస్టెంట్ని.",
    "kn-IN": "ಅಸಿಸ್ಟೆಂಟ್.",
    "hi-IN": "असिस्टेंट हूँ।",
    "ta-IN": "உதவியாளர்.",
    "en-IN": "AI assistant.",
}

RECORDING_NOTICE_TEXT = RECORDING_NOTICES["te-IN"]
_AI_DISCLOSURE_END = AI_DISCLOSURE_ENDS["te-IN"]


def insert_recording_notice(greeting: str, language_mode: str = "te-IN") -> str:
    """Puts the recording notice right after the AI disclosure sentence of the greeting."""
    norm_lang = "te-IN"
    lang_lower = (language_mode or "").lower()
    for code in ("kn-IN", "hi-IN", "ta-IN", "en-IN", "te-IN"):
        if code.lower().startswith(lang_lower[:2]):
            norm_lang = code
            break

    notice = RECORDING_NOTICES.get(norm_lang, RECORDING_NOTICES["te-IN"])
    disc_end = AI_DISCLOSURE_ENDS.get(norm_lang, AI_DISCLOSURE_ENDS["te-IN"])

    idx = greeting.find(disc_end)
    if idx >= 0:
        cut = idx + len(disc_end)
    else:
        ends = [i for i in (greeting.find(ch) for ch in (".", "?", "!", "।", "|")) if i >= 0]
        cut = min(ends) + 1 if ends else len(greeting)
    head, tail = greeting[:cut].rstrip(), greeting[cut:].lstrip()
    return f"{head} {notice}" + (f" {tail}" if tail else "")


# Synthesized apology audio, cached per (voice, text) so a rejection never waits on TTS twice.
_APOLOGY_PCM_CACHE: dict[tuple[str, str], bytes] = {}


def mask_phone(phone: Optional[str]) -> str:
    """Last 4 digits only, for logs."""
    digits = re.sub(r"\D", "", phone or "")
    return f"***{digits[-4:]}" if len(digits) >= 4 else "***"


def parse_custom_parameters(raw: Any) -> dict[str, str]:
    """start.custom_parameters is an object per the protocol page; one Exotel sample sends 'k=v&k2=v2'."""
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


class ExotelStreamSession:
    """Handles one incoming Exotel Voicebot WebSocket stream connection."""

    def __init__(
        self,
        ws: web.WebSocketResponse,
        stream_sid: Optional[str] = None,
        call_sid: Optional[str] = None,
        from_phone: Optional[str] = None,
        to_phone: Optional[str] = None,
        direction: str = "inbound",
        custom_field: Optional[str] = None,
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
        self.custom_field = custom_field
        self.url_params = dict(url_params or {})
        self.custom_parameters: dict[str, str] = {}
        self.capacity_rejected = capacity_rejected
        # Carrier message format and audio encoding (Exotel by default); the session itself is carrier-neutral.
        self.protocol: StreamProtocol = protocol or ExotelProtocol()
        # R10: delay from the end of each caller turn to the first agent audio frame
        self._caller_turn_ended_at: Optional[float] = None
        self._turn_delays_ms: list[int] = []
        self.reject_reason: Optional[str] = None
        self.api_client = api_client or ApiClient()
        self._custom_stt_provider = stt_provider
        self._custom_llm_provider = llm_provider
        self._custom_tts_provider = tts_provider
        self._custom_vad_provider = vad_provider

        self.t_start = time.time()
        self.call_id: Optional[str] = None
        self.lead_id: Optional[str] = None
        self.context: dict[str, Any] = {}
        self.is_dnc = False

        self.audio_input: Optional[ExotelAudioInput] = None
        self.audio_output: Optional[ExotelAudioOutput] = None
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

        # Live transcript and recording (shared by every carrier protocol)
        self.transcript_writer: Optional[TranscriptWriter] = None
        self.recorder: Optional[CallRecorder] = None
        self.recording_notice_played = False
        self._call_t0_wall: Optional[float] = None

    async def send_media_chunk(self, pcm_bytes: bytes) -> None:
        """Sends an 8 kHz 16-bit mono PCM chunk to the carrier (encoded by the protocol)."""
        if not self._running or self.ws.closed:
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
                logger.debug("[ExotelStreamSession] stop message not sent: %s", e)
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

    async def handle_start(self, start_data: dict[str, Any]) -> None:
        """Processes the Exotel start event: registers the stream with the API, then either
        starts the agent (action 'accept') or plays a fixed apology line and closes.

        Start event fields used (websocket-protocol page): stream_sid, call_sid, account_sid,
        from, to, custom_parameters, media_format. A 'direction' field is not part of the
        protocol; the direction comes from the API (call row linked by call_sid, else inbound).
        """
        self.stream_sid = start_data.get("stream_sid") or self.stream_sid
        self.call_sid = start_data.get("call_sid") or self.call_sid
        self.raw_from_phone = start_data.get("from") or self.raw_from_phone
        self.to_phone = start_data.get("to") or self.to_phone

        params = dict(self.url_params)
        params.update(parse_custom_parameters(start_data.get("custom_parameters")))
        self.custom_parameters = params
        if "custom_field" in start_data and start_data.get("custom_field") is not None:
            self.custom_field = start_data.get("custom_field")
        else:
            self.custom_field = params.get("CustomField") or params.get("custom_field") or self.custom_field

        media_format = start_data.get("media_format") or {}
        sample_rate = str(media_format.get("sample_rate", "8000"))
        if sample_rate != "8000":
            logger.warning(
                "[ExotelStreamSession] call_sid=%s media_format.sample_rate=%s; this server expects 8000",
                self.call_sid,
                sample_rate,
            )

        logger.info(
            "[ExotelStreamSession] start call_sid=%s from=%s to=%s",
            self.call_sid,
            mask_phone(self.raw_from_phone),
            mask_phone(self.to_phone),
        )

        # Local capacity guard (stream server MAX_CONCURRENT_CALLS): apology and close.
        if self.capacity_rejected:
            logger.warning("[ExotelStreamSession] call_sid=%s rejected: stream server at capacity", self.call_sid)
            self._start_rejection(BUSY_APOLOGY_TEXT, "capacity")
            return

        try:
            res = await self.api_client.stream_start(
                call_sid=self.call_sid,
                stream_sid=self.stream_sid,
                from_phone=self.raw_from_phone,
                to_phone=self.to_phone,
                custom_parameters=params,
                link_wait_seconds=float(os.environ.get("EXOTEL_LINK_WAIT_SECONDS") or "5"),
            )
        except StreamStartError as e:
            logger.error("[ExotelStreamSession] call_sid=%s stream-start failed: %s", self.call_sid, e)
            self._finalized = True
            await self.aclose()
            code = 1008 if 400 <= getattr(e, "status", 0) < 500 else 1011
            await self._close_stream(code=code, message=b"Stream start rejected")
            return
        except Exception as e:
            logger.error("[ExotelStreamSession] call_sid=%s failed to initialize call: %s", self.call_sid, e)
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
                "[ExotelStreamSession] call_sid=%s unknown inbound number %s: apology and close",
                self.call_sid,
                mask_phone(self.to_phone),
            )
            self._start_rejection(UNKNOWN_NUMBER_APOLOGY_TEXT, "unknown_number")
            return
        if action == "reject_dnc":
            logger.info("[ExotelStreamSession] call=%s caller is on DNC: apology and close", self.call_id)
            self._start_rejection(DNC_APOLOGY_TEXT, "dnc")
            return
        if action == "reject_busy":
            logger.warning("[ExotelStreamSession] call=%s concurrency full: apology and close", self.call_id)
            self._start_rejection(BUSY_APOLOGY_TEXT, "concurrency_full")
            return
        if action == "reject_no_profile":
            logger.warning("[ExotelStreamSession] call=%s no active business profile: apology and close", self.call_id)
            self._start_rejection(NO_PROFILE_APOLOGY_TEXT, "no_business_profile")
            return
        if action != "accept":
            logger.warning("[ExotelStreamSession] call=%s stream not accepted (%s); closing", self.call_id, action)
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
                logger.warning("[ExotelStreamSession] call=%s recording not started: %s", self.call_id, type(e).__name__)
                self.recorder = None

    def _start_rejection(self, text: str, reason: str) -> None:
        """Plays a fixed apology in the background (so mark/stop events keep flowing) and closes.
        The API has already recorded the outcome; the session counts as finalized."""
        self.reject_reason = reason
        self._finalized = True
        self._is_greeting_playing = False
        self._reject_task = asyncio.create_task(self._play_apology_and_close(text, reason), name="exotel_apology")

    async def _synthesize_apology(self, text: str) -> bytes:
        tts_model = os.environ.get("TTS_MODEL", "bulbul:v4-flash")
        default_voice = os.environ.get("TTS_VOICE") or ("pooja_te_conversation" if "v4" in tts_model else "kavitha")
        voice = str(self.context.get("voice") or default_voice)
        cache_key = (voice, text)
        if self._custom_tts_provider is None and cache_key in _APOLOGY_PCM_CACHE:
            return _APOLOGY_PCM_CACHE[cache_key]
        pcm = b""
        api_key = os.environ.get("SARVAM_API_KEY", "")
        try:
            if self._custom_tts_provider is not None:
                async for ev in self._custom_tts_provider.synthesize(text):
                    pcm += bytes(ev.frame.data if hasattr(ev, "frame") else ev.data)
            elif api_key and not api_key.startswith("fake_"):
                tts_inst = SarvamTTSProvider().create_tts(voice=voice, sample_rate=8000)
                async for ev in tts_inst.synthesize(text):
                    pcm += bytes(ev.frame.data if hasattr(ev, "frame") else ev.data)
                _APOLOGY_PCM_CACHE[cache_key] = pcm
        except Exception as synth_err:
            logger.warning("[ExotelStreamSession] apology synthesis failed, sending silence: %s", synth_err)
        return pcm or b"\x00\x00" * 1600

    async def _play_apology_and_close(self, text: str, reason: str) -> None:
        try:
            apology_pcm = await self._synthesize_apology(text)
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

            # Wait until Exotel echoes the mark (playback reached the end) before closing.
            self._reject_mark_name = f"apology_{reason}_end"
            await self.send_mark(self._reject_mark_name)
            remaining = max(0.0, sent / BYTES_PER_SECOND - (time.monotonic() - t0))
            try:
                await asyncio.wait_for(self._reject_mark_event.wait(), timeout=remaining + 3.0)
            except asyncio.TimeoutError:
                logger.warning("[ExotelStreamSession] call_sid=%s apology mark not echoed", self.call_sid)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error("[ExotelStreamSession] call_sid=%s apology playback error: %s", self.call_sid, e)
        finally:
            if not self.ws.closed:
                await self._close_stream(code=1000, message=b"Call rejected: " + reason.encode("ascii"))

    async def _handle_dnc_and_close(self) -> None:
        """Plays the DNC apology line and closes with 1000 (kept for callers of the old API)."""
        self._start_rejection(DNC_APOLOGY_TEXT, "dnc")
        if self._reject_task:
            await self._reject_task

    async def _init_agent_session(self) -> None:
        """Sets up AgentSession, audio input/output, providers, tools, and greeting."""
        self.audio_input = ExotelAudioInput(sample_rate=8000)
        self.audio_output = ExotelAudioOutput(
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
        tts_provider = self._custom_tts_provider or SarvamTTSProvider()
        llm_provider = self._custom_llm_provider or SarvamLLMProvider()

        tts_model = os.environ.get("TTS_MODEL", "bulbul:v3")
        default_voice = os.environ.get("TTS_VOICE") or ("kavitha_te_conversation" if "v4" in tts_model else "roopa")
        raw_voice = self.context.get("voice") or default_voice
        if raw_voice in ("bulbul-v3", "bulbul:v3", "bulbul:v4", "bulbul:v4-flash", "default", "", None):
            raw_voice = default_voice
        voice_name = raw_voice
        pace = float(os.environ.get("TTS_PACE", "1.0"))
        temperature = float(os.environ.get("TTS_TEMPERATURE", "0.6"))
        language_mode = self.context.get("language_mode", "te-IN")
        stt_lang = os.environ.get("STT_LANGUAGE", "auto")

        if hasattr(stt_provider, "create_stt"):
            stt_instance = stt_provider.create_stt(language=stt_lang, sample_rate=8000)
        else:
            stt_instance = stt_provider

        if hasattr(llm_provider, "create_llm"):
            primary_llm = llm_provider.create_llm()
            fallback_llm = getattr(llm_provider, "create_fallback_llm", lambda: None)()
            if fallback_llm:
                timeout_sec = float(os.environ.get("LLM_TIMEOUT_MS", "2500")) / 1000.0
                llm_instance = FallbackAdapter([primary_llm, fallback_llm], attempt_timeout=timeout_sec)
            else:
                llm_instance = primary_llm
        else:
            llm_instance = llm_provider

        if hasattr(tts_provider, "create_tts"):
            tts_instance = tts_provider.create_tts(
                voice=voice_name,
                sample_rate=8000,
                pace=pace,
                temperature=temperature,
                language=language_mode,
            )
        else:
            tts_instance = tts_provider

        # Pre-rendered 8 kHz audio (cost): cached acknowledgements only when the warmed clips match
        # this call's voice and pace; set before the AgentSession starts so its tasks inherit it.
        self._tts_cache_on = tts_cache_enabled() and self._custom_tts_provider is None
        set_ack_cache_allowed(self._tts_cache_on and ack_cache_ready(voice_name, pace))
        self._tts_voice, self._tts_pace, self._tts_temperature = voice_name, pace, temperature

        if self._custom_vad_provider is False:
            vad_instance = None
        else:
            vad_instance = self._custom_vad_provider or silero.VAD.load(
                min_silence_duration=float(os.environ.get("VAD_MIN_SILENCE_DURATION", "0.4")),
            )

        vh_cfg = self.context.get("visit_hours", {}) if isinstance(self.context.get("visit_hours"), dict) else {}
        start_vh = vh_cfg.get("start", os.environ.get("SITE_VISIT_START_HOUR", "10:00"))
        end_vh = vh_cfg.get("end", os.environ.get("SITE_VISIT_END_HOUR", "18:00"))

        async def _on_tool_started(tool_name: str) -> None:
            if self.metrics_tracker:
                self.metrics_tracker.on_tool_called()
            if tool_name in ("book_site_visit", "request_callback") and self.agent_session:
                tool_ack = "ఒక్క నిమిషం అండి."
                if self.echo_guard:
                    self.echo_guard.record_agent_speech(tool_ack)
                await self.agent_session.say(tool_ack)

        def _sync_end_call(reason: str) -> None:
            asyncio.create_task(self._end_call_from_tool(reason))

        self.tools = create_call_tools(
            call_id=self.call_id or "",
            api_client=self.api_client,
            on_end_call_requested=_sync_end_call,
            on_tool_started=_on_tool_started,
            visit_hours=(start_vh, end_vh),
        )

        async def _safety_say(text: str) -> None:
            if self.agent_session:
                if self.echo_guard:
                    self.echo_guard.record_agent_speech(text)
                await self.agent_session.say(text)

        async def _safety_end(outcome: str) -> None:
            await self.finalize_call(outcome=outcome)
            await self._close_stream(code=1000)

        self.safety_manager = CallSafetyManager(
            call_id=self.call_id or "",
            say_fnc=_safety_say,
            end_call_fnc=_safety_end,
        )

        min_endpointing = float(os.environ.get("MIN_ENDPOINTING_DELAY", "0.7"))
        max_endpointing = float(os.environ.get("MAX_ENDPOINTING_DELAY", "1.5"))
        min_interruption_words = int(os.environ.get("MIN_INTERRUPTION_WORDS", "2"))
        if self._custom_stt_provider is not None and "MIN_INTERRUPTION_WORDS" not in os.environ:
            min_interruption_words = 0
        min_interruption_dur = float(os.environ.get("MIN_INTERRUPTION_DURATION", "0.6"))

        # Without an explicit value LiveKit uses its cloud TurnDetector, which does not support Telugu and
        # holds every turn for max_delay. "vad" ends the turn min_delay after the caller stops speaking.
        turn_detection = os.environ.get("TURN_DETECTION", "vad")
        turn_handling = TurnHandlingOptions(
            turn_detection=turn_detection,
            endpointing=EndpointingOptions(
                min_delay=min_endpointing,
                max_delay=max_endpointing,
            ),
            interruption=InterruptionOptions(
                enabled=True,
                min_duration=min_interruption_dur,
                min_words=min_interruption_words,
                resume_false_interruption=True,
            ),
            preemptive_generation=PreemptiveGenerationOptions(
                enabled=True,
            ),
        )
        self.turn_handling = turn_handling

        self.echo_guard = EchoGuard(
            min_interruption_words=min_interruption_words,
            min_interruption_duration=min_interruption_dur,
        )

        llm_model_name = os.environ.get("LLM_MODEL", "sarvam-105b-conversations")
        stt_info = f"sarvam:saaras:fast:{language_mode}"
        self.metrics_tracker = TurnMetricsTracker(
            call_id=self.call_id or "",
            api_client=self.api_client,
            stt_info=stt_info,
            llm_model=llm_model_name,
            tts_voice=voice_name,
            tts_pace=pace,
            is_telephony=True,
        )

        formatted_prompt = format_system_prompt(self.context)
        self.agent = TeluguVoiceAgent(
            instructions=formatted_prompt,
            call_id=self.call_id or "",
            api_client=self.api_client,
            echo_guard=self.echo_guard,
            tracker=self.metrics_tracker,
            safety_manager=self.safety_manager,
            session_ref=lambda: self.agent_session,
            tools=self.tools,
        )
        self.agent.exotel_stream_session = self

        session = AgentSession(
            stt=stt_instance,
            llm=llm_instance,
            tts=tts_instance,
            vad=vad_instance,
            tools=self.tools,
            turn_handling=turn_handling,
            tts_text_transforms=["filter_markdown", "filter_emoji", normalizer_transform],
            aec_warmup_duration=0.0,
        )
        session.input.audio = self.audio_input
        session.output.audio = self.audio_output
        self.agent_session = session

        # Event Listeners matching main.py
        @session.on("metrics_collected")
        def _on_metrics_collected(ev: Any) -> None:
            m = getattr(ev, "metrics", ev)
            if isinstance(m, EOUMetrics):
                self.metrics_tracker.on_eou_metrics(m)
            elif isinstance(m, LLMMetrics):
                self.metrics_tracker.on_llm_metrics(m)
            elif isinstance(m, TTSMetrics):
                self.metrics_tracker.on_tts_metrics(m)
            elif isinstance(m, InterruptionMetrics):
                asyncio.create_task(self.metrics_tracker.on_interruption_stopped())

        @session.on("user_input_transcribed")
        def _on_transcribed(ev: Any) -> None:
            if self._is_greeting_playing:
                return
            transcript = getattr(ev, "transcript", "")
            is_final = getattr(ev, "is_final", True)
            if transcript and is_final:
                self.safety_manager.on_transcript_received()
                self.safety_manager.on_turn_processing_started()
                self.metrics_tracker.on_stt_final_transcript(transcript)
                if self.tools:
                    self.tools.reset_turn(transcript)

        @session.on("conversation_item_added")
        def _on_conversation_item(ev: Any) -> None:
            item = getattr(ev, "item", None)
            if not item:
                return
            role = getattr(item, "role", "")
            content = getattr(item, "content", "")
            if role == "user":
                if not self._is_greeting_playing:
                    self.safety_manager.on_transcript_received()
                    self.safety_manager.on_turn_processing_started()
                    if content:
                        clean_caller = clean_plain_text(content)
                        if self.tools:
                            self.tools.reset_turn(clean_caller)
                        self.metrics_tracker.on_stt_final_transcript(clean_caller)
                if content:
                    self._add_transcript_turn(CUSTOMER, clean_plain_text(content), item)
            elif role == "assistant" and content:
                raw_str = clean_plain_text(content)
                normalized_str = normalize_telugu_speech(raw_str)
                self.metrics_tracker.on_tts_text(normalized_str)
                self.echo_guard.record_agent_speech(normalized_str)
                self.metrics_tracker.spawn_complete_turn()
                # Telugu text as sent to the voice; an interrupted reply is marked
                self._add_transcript_turn(AGENT, normalized_str, item)

        @session.on("agent_state_changed")
        def _on_agent_state(ev: Any) -> None:
            new_state = getattr(ev, "new_state", None) or getattr(ev, "state", None) or str(ev)
            state_str = str(new_state).lower()
            if state_str == "speaking":
                self.safety_manager.on_turn_processing_finished()
                self.safety_manager.on_agent_speech_started()
                self.echo_guard.on_agent_speech_started()
                self.metrics_tracker.on_agent_speaking_started()
            elif state_str in ("listening", "idle", "thinking"):
                self.safety_manager.on_agent_speech_finished()
                self.safety_manager.on_turn_processing_finished()
                self.echo_guard.on_agent_speech_stopped()

        @session.on("user_state_changed")
        def _on_user_state(ev: Any) -> None:
            new_state = getattr(ev, "new_state", None) or getattr(ev, "state", None) or str(ev)
            state_str = str(new_state).lower()
            if state_str == "speaking":
                if not self._is_greeting_playing:
                    self.safety_manager.on_caller_speech_started()
                    agent_speaking_now = bool(session and str(session.agent_state).lower() == "speaking")
                    if self.agent:
                        self.agent.caller_started_while_agent_speaking = agent_speaking_now
                    self.metrics_tracker.on_user_speech_started(agent_speaking=agent_speaking_now)
                    if agent_speaking_now:
                        self.metrics_tracker.on_interruption_started()
            elif state_str in ("listening", "idle"):
                if not self._is_greeting_playing:
                    self._caller_turn_ended_at = time.monotonic()
                self.safety_manager.on_caller_speech_ended()
                self.metrics_tracker.on_user_speech_ended()
                if self.agent:
                    self.agent.flush_stt()

        # Start agent session (Design A: no LiveKit room)
        await session.start(agent=self.agent)
        self.safety_manager.start()

        # Speak initial greeting: if outbound with lead name, split into opener question + intro
        greeting_text = get_greeting_text(self.context)
        opener, intro = split_greeting_text(greeting_text, self.context)

        if intro:
            # Outbound call with lead name:
            # Step 1: Speak ONLY the name inquiry opener so agent pauses naturally to let caller confirm!
            initial_greeting = opener
            intro_with_rec = (
                insert_recording_notice(intro, language_mode=self.context.get("language_mode", "te-IN"))
                if self.recorder is not None
                else intro
            )
            if self.agent and hasattr(self.agent, "set_pending_intro"):
                self.agent.set_pending_intro(
                    intro=intro_with_rec,
                    lead_name=self.context.get("lead_name", ""),
                    company_name=self.context.get("company_name", ""),
                    agent_name=self.context.get("agent_name", ""),
                    language_mode=self.context.get("language_mode", "te-IN"),
                    has_recording=self.recorder is not None,
                )
        else:
            if self.recorder is not None:
                greeting_text = insert_recording_notice(greeting_text, language_mode=self.context.get("language_mode", "te-IN"))
            initial_greeting = greeting_text

        self.echo_guard.record_agent_speech(initial_greeting)
        self.metrics_tracker.record_initial_greeting(initial_greeting)
        logger.info("[ExotelStreamSession] call=%s speaking %s initial greeting: '%s'", self.call_id, self.direction, initial_greeting)

        cached_greeting = self._cached_greeting_frames(initial_greeting)

        async def _speak_greeting() -> None:
            try:
                # R5: the greeting opener is non-interruptible
                allow_int = os.environ.get("EXOTEL_GREETING_ALLOW_INTERRUPTIONS", "0").lower() in ("1", "true")
                if cached_greeting:
                    # Same words, pre-rendered audio: no Sarvam TTS request
                    self.metrics_tracker.on_cached_tts(initial_greeting)
                    speech = session.say(
                        initial_greeting, audio=iter_frames(cached_greeting), allow_interruptions=allow_int
                    )
                else:
                    speech = session.say(initial_greeting, allow_interruptions=allow_int)
                await speech.wait_for_playout()
                if not intro and self.recorder is not None and self._running:
                    self.recording_notice_played = True
                    if self.call_id:
                        await self.api_client.log_call_event(self.call_id, "recording_notice_played", {})
            except Exception as e:
                logger.warning("[ExotelStreamSession] Greeting playback finished/interrupted: %s", e)
            finally:
                self._is_greeting_playing = False

        self._greeting_task = asyncio.create_task(_speak_greeting(), name="exotel_greeting_task")

    def _cached_greeting_frames(self, greeting_text: str) -> Optional[list[Any]]:
        """Pre-rendered greeting audio when the greeting does not depend on the lead.

        A miss starts one background render so the next call with the same greeting is served
        from cache. Greetings with the lead's name are never cached.
        """
        if not getattr(self, "_tts_cache_on", False):
            return None
        try:
            if not greeting_is_lead_independent(self.context):
                return None
            spoken = normalize_telugu_speech(greeting_text)
            frames = default_greeting_cache.get_frames(spoken, self._tts_voice, self._tts_pace, self._tts_temperature)
            if frames:
                logger.info("[ExotelStreamSession] call=%s greeting served from cache", self.call_id)
                return frames
            default_greeting_cache.render_in_background(spoken, self._tts_voice, self._tts_pace, self._tts_temperature)
        except Exception as e:
            logger.warning("[ExotelStreamSession] greeting cache lookup failed: %s", e)
        return None

    async def _end_call_from_tool(self, outcome: str) -> None:
        """Ends call triggered by tool (e.g. end_call, dnc)."""
        if self._finalized:
            return
        closing_line = "సరే అండి, ధన్యవాదాలు. మంచి రోజు గడపండి."
        last_speech = self.metrics_tracker.get_last_agent_text() if self.metrics_tracker else ""
        farewell_keywords = ("ధన్యవాదాలు", "మంచి రోజు", "థాంక్యూ", "బై", "ఉంటానండి", "నమస్కారం")
        has_spoken_goodbye = any(kw in last_speech for kw in farewell_keywords)
        if not has_spoken_goodbye and self.agent_session:
            try:
                if self.echo_guard:
                    self.echo_guard.record_agent_speech(closing_line)
                speech = self.agent_session.say(closing_line, allow_interruptions=False)
                await speech.wait_for_playout()
            except Exception as e:
                logger.warning("[ExotelStreamSession] Error playing closing line: %s", e)
        await self.finalize_call(outcome=outcome)
        await self._close_stream(code=1000)

    def _on_barge_in(self) -> None:
        """Called when ExotelAudioOutput triggers barge-in clear."""
        if self.metrics_tracker:
            self.metrics_tracker.on_interruption_started()

    async def handle_media(self, media_data: dict[str, Any]) -> None:
        """Processes incoming caller audio chunk."""
        payload_b64 = media_data.get("payload", "")
        if not payload_b64:
            return

        try:
            pcm_bytes = base64.b64decode(payload_b64)
        except Exception as e:
            logger.warning("[ExotelStreamSession] Failed to b64decode audio: %s", e)
            return

        self.handle_media_pcm(pcm_bytes)

    def handle_media_pcm(self, pcm_bytes: bytes) -> None:
        """Caller audio already decoded to 8 kHz PCM16 by the protocol."""
        if self.recorder is not None:
            self.recorder.write(CUSTOMER, pcm_bytes)
        if self.audio_input:
            self.audio_input.push_chunk(pcm_bytes)

    def handle_mark(self, mark_data: dict[str, Any]) -> None:
        """Processes incoming mark confirmation from Exotel."""
        mark_name = mark_data.get("name", "")
        if mark_name and mark_name == self._reject_mark_name:
            self._reject_mark_event.set()
        if self.audio_output and mark_name:
            self.audio_output.handle_mark(mark_name)

    async def handle_dtmf(self, dtmf_data: dict[str, Any]) -> None:
        """Logs DTMF digit received from caller."""
        digit = dtmf_data.get("digit", "")
        logger.info("[ExotelStreamSession] DTMF digit received: %s", digit)
        if self.call_id:
            await self.api_client.log_call_event(self.call_id, "dtmf", {"digit": digit})

    async def handle_stop(self, stop_data: dict[str, Any]) -> None:
        """Handles stop event from Exotel."""
        reason = stop_data.get("reason", "callended")
        outcome = "caller_hung_up" if reason == "callended" else "completed"
        logger.info("[ExotelStreamSession] call=%s stop received (reason=%s -> outcome=%s)", self.call_id, reason, outcome)
        await self.finalize_call(outcome=outcome)
        await self.ws.close(code=1000)

    async def finalize_call(self, outcome: str = "completed") -> None:
        """Finalizes call outcome, lead profile, score, metrics, and transcript."""
        if self._finalized:
            return
        self._finalized = True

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

        duration_seconds = max(1, int(time.time() - self.t_start))
        profile_payload = None

        if self.tools is not None and self.call_id:
            ctx_profile = getattr(self.tools.context, "lead_profile", {})
            b_state = getattr(self.tools.context, "booking_state", {})
            c_state = getattr(self.tools.context, "callback_state", {})
            marked_ni = getattr(self.tools.context, "marked_not_interested", False)
            added_dnc = getattr(self.tools.context, "added_to_dnc", False)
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
                logger.error("[ExotelStreamSession] Error saving lead profile: %s", e)

        if self.metrics_tracker and not self.metrics_tracker.is_finalized:
            await self.metrics_tracker.finalize_call(outcome, profile_data=profile_payload)

        # Update call outcome on backend if not already done by metrics_tracker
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
                logger.error("[ExotelStreamSession] Error updating call outcome: %s", e)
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
        try:
            metrics = getattr(item, "metrics", None) or {}
            started = metrics.get("started_speaking_at") or getattr(item, "created_at", None)
            ended = metrics.get("stopped_speaking_at") or time.time()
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

        # 0. A session closed without finalize: finish recording so audio is preserved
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
                logger.debug("[ExotelStreamSession] Error closing agent session: %s", e)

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

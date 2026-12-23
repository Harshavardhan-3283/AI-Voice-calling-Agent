"""Sarvam AI Provider Implementations for STT, LLM, and TTS.

Uses official livekit-plugins-sarvam for low-latency streaming STT (Saaras realtime)
and TTS (Bulbul v3), and livekit-plugins-openai connected to Sarvam's OpenAI-compatible
chat completions endpoint (with reasoning OFF).
"""

import difflib
import logging
import os
import re
from typing import Any, Optional

from livekit.agents import llm, stt, tokenize, tts
from livekit.plugins import openai, sarvam

from .base import LLMProvider, STTProvider, TTSProvider

logger = logging.getLogger("voice_agent.providers.sarvam")

# Allowed LLM models for Sarvam AI
ALLOWED_LLM_MODELS = {
    "sarvam-105b-conversations",
    "sarvam-2b-conversations",
    "sarvam-105b",
    "sarvam-30b",
    "sarvam-30b-chat",
    "sarvam-2b",
}
# Sarvam rejects these on live calls. A configured 30B model is spoken with the conversational 105B.
_RETIRED_LLM_MODELS = {
    "sarvam-30b",
    "sarvam-30b-chat",
    "sarvam-2b",
    "sarvam-2b-conversations",
}


def usable_llm_model(model: Optional[str]) -> str:
    """The model Sarvam still accepts. Retired names map to sarvam-105b-conversations."""
    chosen = (model or os.environ.get("LLM_MODEL") or "sarvam-105b-conversations").strip()
    if chosen in _RETIRED_LLM_MODELS:
        logger.warning("[Sarvam LLM] %s is retired; using sarvam-105b-conversations", chosen)
        return "sarvam-105b-conversations"
    return chosen


def validate_model_configuration() -> None:
    """Validates LLM_MODEL and LLM_FALLBACK_MODEL against allowed models list at startup."""
    model = os.environ.get("LLM_MODEL", "sarvam-105b-conversations")
    if model not in ALLOWED_LLM_MODELS:
        raise ValueError(
            f"Startup validation failed: LLM_MODEL '{model}' is not allowed. "
            f"Allowed models: {sorted(ALLOWED_LLM_MODELS)}"
        )
    fallback = os.environ.get("LLM_FALLBACK_MODEL")
    if fallback and fallback not in ALLOWED_LLM_MODELS:
        raise ValueError(
            f"Startup validation failed: LLM_FALLBACK_MODEL '{fallback}' is not allowed. "
            f"Allowed models: {sorted(ALLOWED_LLM_MODELS)}"
        )


class SarvamSTTProvider(STTProvider):
    """Sarvam AI Streaming Speech-to-Text provider supporting multilingual Indian languages with code-switching.

    SDK note (livekit-plugins-sarvam==1.8.3):
      - `saaras:v4` sets `supports_prompt=False` in MODEL_CONFIGS and does not transmit WS prompt hints.
      - Project vocabulary keyterms are therefore applied post-STT per project via
        `apply_project_vocabulary()` without cross-project contamination.
      - `supports_mode=True` (`transcribe`, `codemix`, ...), `supports_language=True`, `supports_vad_params=True`.
    """

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("SARVAM_API_KEY")

    def create_stt(self, language: Optional[str] = None, sample_rate: int = 16000) -> stt.STT:
        vad_min_silence_ms = int(os.environ.get("STT_VAD_MIN_SILENCE_MS", "700"))
        vad_min_speech_ms = int(os.environ.get("STT_VAD_MIN_SPEECH_MS", "200"))
        # Sarvam Saaras realtime streaming STT strictly requires sample_rate to be 8000 or 16000
        stt_sample_rate = sample_rate if sample_rate in (8000, 16000) else (8000 if sample_rate == 8000 else 16000)
        env_lang = os.environ.get("STT_LANGUAGE")
        stt_lang = env_lang if env_lang else (language if language is not None else "te-IN")
        # saaras:v4 is the more accurate phone model. STT_ENGINE=realtime keeps saaras:v3.
        engine = os.environ.get("STT_ENGINE", "v4").strip().lower() or "v4"
        # codemix on a locked language writes Telugu in English letters and sometimes another script.
        # transcribe keeps the call language. codemix stays when language is auto/unknown or explicitly on realtime v3.
        requested_mode = os.environ.get("STT_MODE", "").strip().lower()
        locked_language = stt_lang not in ("auto", "unknown", "")
        if not locked_language:
            stt_mode = requested_mode or "codemix"
        elif requested_mode in ("verbatim", "translit", "translate", "transcribe") or (
            requested_mode == "codemix" and engine != "v4"
        ):
            stt_mode = requested_mode
        else:
            stt_mode = "transcribe"
        # sarvam.STTRealtime (saaras:v3-realtime) expects "auto" for language detection,
        # whereas sarvam.STT (saaras:v4) expects "unknown".
        if engine == "v4" and stt_lang == "auto":
            stt_lang = "unknown"
        elif engine != "v4" and stt_lang == "unknown":
            stt_lang = "auto"
        # "vad": Sarvam ends the utterance after its own silence timer (STT_VAD_MIN_SILENCE_MS). "manual": our
        # Silero VAD ends it; the agent's flush_stt() then sends speech_end and the final transcript comes back
        # at once instead of after Sarvam's timer.
        endpointing = os.environ.get("STT_ENDPOINTING", "vad").strip().lower() or "vad"
        if engine == "v4":
            # saaras:v4 streaming: high VAD sensitivity for noisy phone lines; flush_signal makes our flush
            # finalize the transcript (same effect as manual endpointing)
            logger.info(
                "[Sarvam STT] Initializing saaras:v4 (language=%s, mode=%s, sample_rate=%d)",
                stt_lang,
                stt_mode,
                stt_sample_rate,
            )
            return sarvam.STT(
                language=stt_lang,
                model="saaras:v4",
                mode=stt_mode,
                sample_rate=stt_sample_rate,
                high_vad_sensitivity=True,
                flush_signal=True,
                api_key=self.api_key,
            )
        if endpointing not in ("vad", "manual"):
            raise ValueError(f"STT_ENDPOINTING must be 'vad' or 'manual', not '{endpointing}'")
        logger.info(
            "[Sarvam STT] Initializing STTRealtime (language=%s, mode=%s, sample_rate=%d, endpointing=%s, vad_min_silence=%dms)",
            stt_lang,
            stt_mode,
            stt_sample_rate,
            endpointing,
            vad_min_silence_ms,
        )
        kwargs: dict[str, Any] = {
            "language": stt_lang,
            "stream_type": "fast",
            "mode": stt_mode,
            "endpointing": endpointing,
            "sample_rate": stt_sample_rate,
            "api_key": self.api_key,
        }
        if endpointing == "vad":  # Sarvam's VAD settings apply to its own endpointing only
            kwargs["vad_min_silence_ms"] = vad_min_silence_ms
            kwargs["vad_min_speech_ms"] = vad_min_speech_ms
        return sarvam.STTRealtime(**kwargs)


_CRITICAL_VALUE_RE = re.compile(
    r"(?:\d[\d,.\s\-]{1,}|@|\.\s*(?:com|in|org)|rupees?|lakhs?|crores?|thousand|lakh|crore|లక్ష|కోట్లు|రూపాయ|लाख|करोड़)",
    re.IGNORECASE,
)


def switch_stt_language(stt_obj: Any, language: Optional[str]) -> bool:
    """Update STT instance options for a new active call language and report whether it changed."""
    if stt_obj is None or not language:
        return False
    target = str(language).strip()
    opts = getattr(stt_obj, "_opts", None)
    current = getattr(opts, "language", None)
    if current == target:
        return False
    if hasattr(stt_obj, "update_options"):
        try:
            stt_obj.update_options(language=target)
            return True
        except Exception as err:
            logger.debug("[Sarvam STT] update_options failed (%s); falling back to _opts mutation", err)
    if opts is not None and hasattr(opts, "language"):
        opts.language = target
        return True
    return False


def is_low_confidence_critical_turn(
    transcript: str,
    confidence: float,
    *,
    threshold: Optional[float] = None,
) -> bool:
    """Return True when STT confidence is below threshold on a turn carrying critical values."""
    if not transcript or not transcript.strip():
        return False
    if confidence <= 0.0:
        # Provider did not emit a confidence metric for this chunk
        return False
    limit = threshold if threshold is not None else float(os.environ.get("STT_MIN_CONFIDENCE", "0.45"))
    if confidence >= limit:
        return False
    return bool(_CRITICAL_VALUE_RE.search(transcript))


def apply_project_vocabulary(transcript: str, vocab_terms: list[str]) -> str:
    """Normalize phonetic ASR drift against this project's isolated Training Room vocabulary."""
    text = (transcript or "").strip()
    if not text or not vocab_terms:
        return text
    ascii_terms = [t.strip() for t in vocab_terms if t and re.search(r"[A-Za-z0-9]", t) and len(t.strip()) >= 4]
    if not ascii_terms:
        return text

    words = text.split(" ")
    corrected: list[str] = []
    for tok in words:
        stripped = tok.strip(".,?!;:\"'()")
        if len(stripped) < 4 or not re.match(r"^[A-Za-z0-9\-]+$", stripped):
            corrected.append(tok)
            continue
        best_term = None
        best_ratio = 0.0
        low_tok = stripped.lower()
        for term in ascii_terms:
            # Match single-word vocab terms cleanly; multi-word terms handled by phrase pass below
            if " " in term:
                continue
            ratio = difflib.SequenceMatcher(None, low_tok, term.lower()).ratio()
            if ratio >= 0.84 and ratio > best_ratio:
                best_ratio = ratio
                best_term = term
        if best_term and low_tok != best_term.lower():
            corrected.append(tok.replace(stripped, best_term))
        else:
            corrected.append(tok)
    return " ".join(corrected)


class SarvamLLMProvider(LLMProvider):
    """Sarvam AI LLM provider using OpenAI-compatible chat completions with reasoning OFF."""

    def __init__(self, api_key: Optional[str] = None, base_url: str = "https://api.sarvam.ai/v1"):
        self.api_key = api_key or os.environ.get("SARVAM_API_KEY")
        self.base_url = os.environ.get("SARVAM_LLM_BASE_URL", base_url).rstrip("/")

    def create_llm(self, model: Optional[str] = None) -> llm.LLM:
        env_model = usable_llm_model(model or os.environ.get("LLM_MODEL", "sarvam-105b-conversations"))
        if env_model not in ALLOWED_LLM_MODELS:
            raise ValueError(
                f"Configured LLM_MODEL '{env_model}' is not in allowed models list: {sorted(ALLOWED_LLM_MODELS)}"
            )

        timeout_ms = float(os.environ.get("LLM_TIMEOUT_MS", "4000"))
        max_tokens = int(os.environ.get("LLM_MAX_COMPLETION_TOKENS", "250"))

        logger.info(
            "[Sarvam LLM] Initializing LLM (model=%s, base_url=%s, timeout_ms=%.0f, max_tokens=%d)",
            env_model,
            self.base_url,
            timeout_ms,
            max_tokens,
        )

        return openai.LLM(
            model=env_model,
            base_url=self.base_url,
            api_key=self.api_key,
            timeout=timeout_ms / 1000.0,
            parallel_tool_calls=False,
            max_completion_tokens=max_tokens,
        )

    def create_fallback_llm(self) -> Optional[llm.LLM]:
        """Creates fallback LLM if LLM_FALLBACK_MODEL is configured."""
        fallback_model = os.environ.get("LLM_FALLBACK_MODEL")
        if not fallback_model:
            return None
        fallback_model = usable_llm_model(fallback_model)
        if fallback_model not in ALLOWED_LLM_MODELS:
            raise ValueError(
                f"Configured LLM_FALLBACK_MODEL '{fallback_model}' is not in allowed models list: {sorted(ALLOWED_LLM_MODELS)}"
            )
        max_tokens = int(os.environ.get("LLM_MAX_COMPLETION_TOKENS", "250"))
        logger.info("[Sarvam LLM] Initializing fallback LLM: %s", fallback_model)
        return openai.LLM(
            model=fallback_model,
            base_url=self.base_url,
            api_key=self.api_key,
            # LiveKit may use httpx2 internally. Its client rejects httpx.Timeout
            # instances, whereas both clients accept (connect, read, write, pool).
            timeout=(2.0, 3.0, 3.0, 3.0),
            parallel_tool_calls=False,
            max_completion_tokens=max_tokens,
        )


# One voice per call language: (model, speaker). Each was synthesized on the Sarvam account on 2026-10-31.
# v4-flash conversational personas where Sarvam has one for the language; Malayalam and Odia have none yet,
# Tamil only narration/advertising ones, so those stay on v3. Telugu follows TTS_MODEL / TTS_VOICE (the
# owner's choice by ear: bulbul:v3 kavitha). TTS_VOICE_<LANG> (e.g. TTS_VOICE_HI=ritu_hi_customer_warm)
# overrides one language; a name with "_" is a v4-flash persona, any other a v3 speaker.
LANGUAGE_VOICES: dict[str, tuple[str, str]] = {
    "te-IN": ("bulbul:v4-flash", "kavitha_te_conversation"),
    "hi-IN": ("bulbul:v4-flash", "aparna_hi_customer"),
    "kn-IN": ("bulbul:v4-flash", "chaitra_kn_conversation"),
    "ta-IN": ("bulbul:v3", "ishita"),
    "ml-IN": ("bulbul:v3", "pooja"),
    "mr-IN": ("bulbul:v4-flash", "ishita_mr_conversational"),
    "bn-IN": ("bulbul:v4-flash", "roopa_bn_conversational"),
    "gu-IN": ("bulbul:v4-flash", "pooja_gu_conversational"),
    "pa-IN": ("bulbul:v3", "roopa"),
    "od-IN": ("bulbul:v3", "ritu"),
    "en-IN": ("bulbul:v4-flash", "aparna_en_companion"),
}

V4_MODEL = "bulbul:v4-flash"

INVALID_SPEAKER_NAMES = frozenset({
    "bulbul-v3",
    "bulbul:v3",
    "bulbul:v4",
    "bulbul:v4-flash",
    "bulbul",
    "default",
    "none",
    "",
})

_LANGUAGE_NAMES = {
    "telugu": "te-IN", "hindi": "hi-IN", "kannada": "kn-IN", "tamil": "ta-IN", "malayalam": "ml-IN",
    "marathi": "mr-IN", "bengali": "bn-IN", "gujarati": "gu-IN", "punjabi": "pa-IN", "odia": "od-IN",
    "oriya": "od-IN", "english": "en-IN",
}


def normalize_tts_language(language: Optional[str]) -> str:
    """'hi-IN', 'Hindi (हिन्दी)', 'or-IN' -> Sarvam's code ('hi-IN', 'hi-IN', 'od-IN'); Telugu when unknown."""
    raw = (language or "").strip().lower()
    for name, code in _LANGUAGE_NAMES.items():
        if raw.startswith(name):
            return code
    prefix = "od" if raw[:2] == "or" else raw[:2]
    return next((code for code in LANGUAGE_VOICES if code[:2] == prefix), "te-IN")


def _fit_telugu_voice(raw_voice: str, model: str) -> str:
    """Maps a configured Telugu voice to one the model accepts (v3 names <-> v4 personas)."""
    if "v4" in model:
        if raw_voice in ("kavitha", "roopa"):
            return "kavitha_te_conversation"
        if raw_voice == "pooja":
            return "pooja_te_conversation"
        return raw_voice if "_te_" in raw_voice else "kavitha_te_conversation"
    if raw_voice in ("kavitha_te_conversation", "kavitha_te_narration"):
        return "kavitha"
    if raw_voice in ("pooja_te_conversation", "roopa_te_conversational", "roopa_hi_companion"):
        return "roopa"
    return raw_voice if "_" not in raw_voice else "kavitha"


def voice_for_language(language: Optional[str], telugu_voice: Optional[str] = None) -> tuple[str, str]:
    """(model, speaker) for the call language. telugu_voice (the tenant's voice) applies to Telugu only:
    it was chosen for Telugu, and a Telugu persona reading Hindi sounds foreign."""
    lang = normalize_tts_language(language)
    override = os.environ.get(f"TTS_VOICE_{lang[:2].upper()}", "").strip()
    if override:
        return (V4_MODEL if "_" in override else "bulbul:v3"), override
    if lang == "te-IN":
        raw = telugu_voice if telugu_voice and telugu_voice not in INVALID_SPEAKER_NAMES else None
        raw = raw or os.environ.get("TTS_VOICE_TE") or os.environ.get("TTS_VOICE") or LANGUAGE_VOICES["te-IN"][1]
        model = os.environ.get("TTS_MODEL", V4_MODEL)
        if "_" in raw or "v4" in model:
            model = V4_MODEL
        return model, _fit_telugu_voice(raw, model)
    return LANGUAGE_VOICES[lang]


def switch_tts_language(tts_instance: Any, language: str, telugu_voice: Optional[str] = None) -> bool:
    """In-call language switch: language, model and speaker of live Sarvam or Cartesia TTS. Returns True when
    something changed. A model change drops the pooled WebSocket (its URL carries the model)."""
    opts = getattr(tts_instance, "_opts", None)
    if opts is None:
        return False

    # Cartesia TTS handling. Sarvam uses a speaker, so a shared update_options method must not take this path.
    provider_name = getattr(tts_instance, "provider", "") or ""
    is_cartesia = provider_name == "Cartesia" or (
        "sarvam" not in provider_name.lower() and hasattr(opts, "voice") and hasattr(tts_instance, "update_options")
    )
    if is_cartesia:
        try:
            from agent.providers.cartesia import (
                LANGUAGE_MAP,
                cartesia_output,
                cartesia_speaks,
                preserve_cartesia_locale,
            )
        except ImportError:
            from providers.cartesia import LANGUAGE_MAP, cartesia_output, cartesia_speaks, preserve_cartesia_locale

        raw = (language or "te").strip().lower()
        target_lang = LANGUAGE_MAP.get(raw, raw[:2] if len(raw) >= 2 else "te")
        if not cartesia_speaks(target_lang):
            return False
        target_lang, target_voice = cartesia_output(target_lang, telugu_voice)

        current_lang = getattr(getattr(opts, "language", None), "language", None) or str(getattr(opts, "language", "") or "")
        current_voice = getattr(opts, "voice", None)
        if current_lang != target_lang or current_voice != target_voice:
            tts_instance.update_options(language=target_lang, voice=target_voice)
            preserve_cartesia_locale(tts_instance, target_lang)
            return True
        return False

    lang = normalize_tts_language(language)
    current_model = str(getattr(opts, "model", "") or "")
    if current_model.startswith("bulbul:v3"):
        # v3 speakers speak every language: keep the voice the caller already knows, change the language only
        model, speaker = current_model, getattr(opts, "speaker", None)
    else:
        model, speaker = voice_for_language(lang, telugu_voice)  # v4 personas are tied to one language
    changed = False
    if getattr(opts, "target_language_code", None) != lang:
        opts.target_language_code = lang
        changed = True
    if getattr(opts, "model", None) != model:
        opts.model = model
        pool = getattr(tts_instance, "_pool", None)
        if pool is not None:
            pool.invalidate()
        changed = True
    if getattr(opts, "speaker", None) != speaker:
        opts.speaker = speaker
        changed = True
    return changed


def validate_tts_pace(pace: float) -> float:
    """Validates that TTS pace is within Bulbul supported range [0.5, 2.0]."""
    if not (0.5 <= pace <= 2.0):
        raise ValueError(f"Configured TTS_PACE {pace} is outside allowed range for Bulbul [0.5, 2.0]")
    return pace


class SarvamTTSProvider(TTSProvider):
    """Sarvam AI Streaming Text-to-Speech provider (Bulbul v3 / v4-flash)."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("SARVAM_API_KEY")

    def create_tts(
        self,
        voice: Optional[str] = None,
        sample_rate: Optional[int] = None,
        pace: Optional[float] = None,
        temperature: Optional[float] = None,
        language: Optional[str] = None,
        output_audio_codec: Optional[str] = None,
        enable_preprocessing: Optional[bool] = None,
    ) -> tts.TTS:
        target_lang = normalize_tts_language(language or os.environ.get("TTS_LANGUAGE", "te-IN"))
        selected_model, selected_voice = voice_for_language(target_lang, telugu_voice=voice)
        is_v4 = "v4" in selected_model

        sr = sample_rate if sample_rate is not None else int(os.environ.get("TTS_SAMPLE_RATE", "8000"))
        env_pace = float(os.environ.get("TTS_PACE", "0.98"))
        selected_pace = pace if pace is not None else env_pace
        validate_tts_pace(selected_pace)

        selected_temp = temperature if temperature is not None else float(os.environ.get("TTS_TEMPERATURE", "0.65"))

        # Determine output_audio_codec:
        # LiveKit's internal rtc.AudioFrame requires 16-bit linear PCM (linear16).
        # Using linear16 activates the fast _is_raw_pcm path in AudioEmitter (zero PyAV/FFmpeg overhead)
        # for both 8000 Hz telephony and 24000 Hz browser/WebRTC. Our telephony transport layer
        # (audio_io.py / g711.py) converts 8000 Hz linear16 PCM directly into G.711 mulaw.
        codec = output_audio_codec or os.environ.get("TTS_OUTPUT_AUDIO_CODEC", "linear16")

        # Determine enable_preprocessing:
        # Default to True. Our pre-TTS normalizer converts "3 BHK" and English terms into phonetic Telugu
        # ("త్రీ బీహెచ్కే") beforehand, while enable_preprocessing ensures any remaining numbers
        # are spoken smoothly by Bulbul.
        if enable_preprocessing is not None:
            preproc = enable_preprocessing
        elif "TTS_ENABLE_PREPROCESSING" in os.environ:
            preproc = os.environ.get("TTS_ENABLE_PREPROCESSING", "true").lower() in ("true", "1", "yes")
        else:
            preproc = True

        logger.info(
            "[Sarvam TTS] Initializing %s (speaker=%s, language=%s, sample_rate=%d, codec=%s, pace=%.2f, temp=%.2f, preproc=%s)",
            selected_model,
            selected_voice,
            target_lang,
            sr,
            codec,
            selected_pace,
            selected_temp if not is_v4 else 0.0,
            preproc,
        )
        kwargs: dict = {
            "target_language_code": target_lang,
            "model": selected_model,
            "speaker": selected_voice,
            "speech_sample_rate": sr,
            "output_audio_codec": codec,
            "pace": selected_pace,
            # Sarvam starts synthesizing once 30 characters are buffered (the lowest it accepts) and splits
            # at 120 (plugin default 150): smaller chunks reach the caller sooner and a barge-in discards less.
            "min_buffer_size": int(os.environ.get("TTS_MIN_BUFFER_SIZE", "30")),
            "max_chunk_length": int(os.environ.get("TTS_MAX_CHUNK_LENGTH", "120")),
            "enable_preprocessing": preproc,
            "api_key": self.api_key,
        }
        if selected_model in ("bulbul:v3", "bulbul:v3-beta"):
            kwargs["temperature"] = selected_temp

        instance = sarvam.TTS(**kwargs)
        # Configure sentence tokenizer with min_sentence_len=1 so opening acknowledgements
        # are never merged into subsequent sentences by LiveKit's tokenizer
        instance._opts.word_tokenizer = tokenize.basic.SentenceTokenizer(min_sentence_len=1)
        return instance

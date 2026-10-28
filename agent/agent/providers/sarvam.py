"""Sarvam AI Provider Implementations for STT, LLM, and TTS.

Uses official livekit-plugins-sarvam for low-latency streaming STT (Saaras realtime)
and TTS (Bulbul v3), and livekit-plugins-openai connected to Sarvam's OpenAI-compatible
chat completions endpoint (with reasoning OFF).
"""

import logging
import os
from typing import Optional

import httpx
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
    """Sarvam AI Streaming Speech-to-Text provider supporting multilingual Indian languages with code-switching."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("SARVAM_API_KEY")

    def create_stt(self, language: Optional[str] = None, sample_rate: int = 16000) -> stt.STT:
        vad_min_silence_ms = int(os.environ.get("STT_VAD_MIN_SILENCE_MS", "250"))
        vad_min_speech_ms = int(os.environ.get("STT_VAD_MIN_SPEECH_MS", "100"))
        # Sarvam Saaras realtime streaming STT strictly requires sample_rate to be 8000 or 16000
        stt_sample_rate = sample_rate if sample_rate in (8000, 16000) else (8000 if sample_rate == 8000 else 16000)
        env_lang = os.environ.get("STT_LANGUAGE")
        stt_lang = env_lang if env_lang else (language if language is not None else "auto")
        logger.info(
            "[Sarvam STT] Initializing STTStreaming (language=%s, sample_rate=%d, vad_min_silence=%dms)",
            stt_lang,
            stt_sample_rate,
            vad_min_silence_ms,
        )
        return sarvam.STTStreaming(
            language=stt_lang,
            stream_type="fast",
            mode="codemix",
            endpointing="vad",
            sample_rate=stt_sample_rate,
            vad_min_silence_ms=vad_min_silence_ms,
            vad_min_speech_ms=vad_min_speech_ms,
            api_key=self.api_key,
        )


class SarvamLLMProvider(LLMProvider):
    """Sarvam AI LLM provider using OpenAI-compatible chat completions with reasoning OFF."""

    def __init__(self, api_key: Optional[str] = None, base_url: str = "https://api.sarvam.ai/v1"):
        self.api_key = api_key or os.environ.get("SARVAM_API_KEY")
        self.base_url = os.environ.get("SARVAM_LLM_BASE_URL", base_url).rstrip("/")

    def create_llm(self, model: Optional[str] = None) -> llm.LLM:
        env_model = model or os.environ.get("LLM_MODEL", "sarvam-105b-conversations")
        if env_model not in ALLOWED_LLM_MODELS:
            raise ValueError(
                f"Configured LLM_MODEL '{env_model}' is not in allowed models list: {sorted(ALLOWED_LLM_MODELS)}"
            )

        timeout_ms = float(os.environ.get("LLM_TIMEOUT_MS", "2500"))
        max_tokens = int(os.environ.get("LLM_MAX_COMPLETION_TOKENS", "150"))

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
            timeout=httpx.Timeout(timeout_ms / 1000.0, connect=2.0),
            parallel_tool_calls=False,
            max_completion_tokens=max_tokens,
        )

    def create_fallback_llm(self) -> Optional[llm.LLM]:
        """Creates fallback LLM if LLM_FALLBACK_MODEL is configured."""
        fallback_model = os.environ.get("LLM_FALLBACK_MODEL")
        if not fallback_model:
            return None
        if fallback_model not in ALLOWED_LLM_MODELS:
            raise ValueError(
                f"Configured LLM_FALLBACK_MODEL '{fallback_model}' is not in allowed models list: {sorted(ALLOWED_LLM_MODELS)}"
            )
        max_tokens = int(os.environ.get("LLM_MAX_COMPLETION_TOKENS", "150"))
        logger.info("[Sarvam LLM] Initializing fallback LLM: %s", fallback_model)
        return openai.LLM(
            model=fallback_model,
            base_url=self.base_url,
            api_key=self.api_key,
            timeout=httpx.Timeout(3.0, connect=2.0),
            parallel_tool_calls=False,
            max_completion_tokens=max_tokens,
        )


DEFAULT_LANGUAGE_SPEAKERS_V3: dict[str, str] = {
    "te-IN": "roopa",
    "kn-IN": "kavitha",
    "hi-IN": "shreya",
    "ta-IN": "kavitha",
    "en-IN": "amelia",
    "mr-IN": "shreya",
    "bn-IN": "roopa",
    "ml-IN": "kavitha",
}

DEFAULT_LANGUAGE_SPEAKERS_V4: dict[str, str] = {
    "te-IN": "kavitha_te_conversation",
    "kn-IN": "chaitra_kn_conversation",
    "hi-IN": "ritu_hi_conversation",
    "ta-IN": "gokul_ta_narration",
    "en-IN": "simran_en_conversation",
    "mr-IN": "ishita_mr_conversational",
    "bn-IN": "arnab_bn_conversation",
}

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


def get_language_appropriate_speaker(
    language: str,
    current_speaker: Optional[str] = None,
    model: str = "bulbul:v3",
) -> str:
    """Returns a natural, high-fidelity conversational speaker for the target language and model."""
    is_v4 = "v4" in (model or "")
    speaker_map = DEFAULT_LANGUAGE_SPEAKERS_V4 if is_v4 else DEFAULT_LANGUAGE_SPEAKERS_V3
    norm_lang = "te-IN"
    lang_lower = (language or "").lower()
    for code in ("kn-IN", "hi-IN", "ta-IN", "en-IN", "mr-IN", "bn-IN", "ml-IN", "te-IN"):
        if code.lower().startswith(lang_lower[:2]):
            norm_lang = code
            break

    # If current speaker is valid and explicitly compatible, retain it
    if current_speaker and current_speaker not in INVALID_SPEAKER_NAMES:
        if not is_v4 and current_speaker in ("roopa", "kavitha", "priya", "shreya", "aditya"):
            return current_speaker
        if is_v4:
            # Check if speaker matches language prefix
            lang_prefix = norm_lang[:2].lower()
            if f"_{lang_prefix}_" in current_speaker:
                return current_speaker

    return speaker_map.get(norm_lang, "roopa" if not is_v4 else "kavitha_te_conversation")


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
        sample_rate: int = 16000,
        pace: Optional[float] = None,
        temperature: Optional[float] = None,
        language: Optional[str] = None,
    ) -> tts.TTS:
        selected_model = os.environ.get("TTS_MODEL", "bulbul:v3")
        target_lang = language or os.environ.get("TTS_LANGUAGE", "te-IN")
        is_v4 = "v4" in selected_model

        # Determine appropriate speaker
        if voice and voice not in INVALID_SPEAKER_NAMES:
            raw_voice = voice
        elif target_lang.startswith("te"):
            raw_voice = os.environ.get("TTS_VOICE") or get_language_appropriate_speaker(target_lang, model=selected_model)
        else:
            raw_voice = get_language_appropriate_speaker(target_lang, model=selected_model)

        if is_v4:
            if raw_voice in ("kavitha", "roopa"):
                selected_voice = "kavitha_te_conversation"
            elif raw_voice == "pooja":
                selected_voice = "pooja_te_conversation"
            elif raw_voice:
                selected_voice = raw_voice
            else:
                selected_voice = get_language_appropriate_speaker(target_lang, model=selected_model)
        else:
            if raw_voice in ("kavitha_te_conversation", "kavitha_te_narration"):
                selected_voice = "kavitha"
            elif raw_voice in ("pooja_te_conversation", "roopa_te_conversational", "roopa_hi_companion"):
                selected_voice = "roopa"
            elif raw_voice in ("chaitra_kn_conversation", "chetan_kn_conversation", "suchitra_kn_narration"):
                selected_voice = "kavitha"
            elif raw_voice in ("ritu_hi_conversation", "ritu_hi_customer", "aditya_hi_conversational", "simran_hi_conversation"):
                selected_voice = "shreya"
            elif raw_voice in ("simran_en_conversation", "dev_en_conversational", "amelia_en_conversational"):
                selected_voice = "amelia"
            elif raw_voice:
                selected_voice = raw_voice
            else:
                selected_voice = get_language_appropriate_speaker(target_lang, model=selected_model)

        sr = sample_rate or int(os.environ.get("TTS_SAMPLE_RATE", "8000"))
        env_pace = float(os.environ.get("TTS_PACE", "1.0"))
        selected_pace = pace if pace is not None else env_pace
        validate_tts_pace(selected_pace)

        selected_temp = temperature if temperature is not None else float(os.environ.get("TTS_TEMPERATURE", "0.6"))

        logger.info(
            "[Sarvam TTS] Initializing %s (speaker=%s, language=%s, sample_rate=%d, pace=%.2f, temp=%.2f)",
            selected_model,
            selected_voice,
            target_lang,
            sr,
            selected_pace,
            selected_temp if not is_v4 else 0.0,
        )
        kwargs: dict = {
            "target_language_code": target_lang,
            "model": selected_model,
            "speaker": selected_voice,
            "speech_sample_rate": sr,
            "pace": selected_pace,
            "min_buffer_size": 30,
            "api_key": self.api_key,
        }
        if selected_model in ("bulbul:v3", "bulbul:v3-beta"):
            kwargs["temperature"] = selected_temp

        instance = sarvam.TTS(**kwargs)
        # Configure sentence tokenizer with min_sentence_len=1 so opening acknowledgements
        # are never merged into subsequent sentences by LiveKit's tokenizer
        instance._opts.word_tokenizer = tokenize.basic.SentenceTokenizer(min_sentence_len=1)
        return instance

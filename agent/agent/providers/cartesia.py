"""Cartesia Sonic Streaming Text-to-Speech provider for ultra-low latency voice synthesis.

Supports Telugu ('te'), Hindi ('hi'), and Indian English ('en') with emotional dynamics.
Integrates with LiveKit Agents via livekit-plugins-cartesia.
"""

import asyncio
import logging
import os
import re
from typing import Optional

import aiohttp
from livekit.agents import tokenize, tts, utils
from livekit.agents.language import LanguageCode
from livekit.plugins import cartesia

from .base import TTSProvider

logger = logging.getLogger(__name__)

# Map common language codes to Cartesia 2-letter ISO codes
LANGUAGE_MAP: dict[str, str] = {
    "te-in": "te",
    "telugu": "te",
    "te": "te",
    "hi-in": "hi",
    "hindi": "hi",
    "hi": "hi",
    "en-in": "en",
    "english": "en",
    "en": "en",
    "ta-in": "ta",
    "tamil": "ta",
    "ta": "ta",
    "kn-in": "kn",
    "kannada": "kn",
    "kn": "kn",
    "ml-in": "ml",
    "malayalam": "ml",
    "ml": "ml",
    "mr-in": "mr",
    "marathi": "mr",
    "mr": "mr",
    "bn-in": "bn",
    "bengali": "bn",
    "bn": "bn",
    "gu-in": "gu",
    "gujarati": "gu",
    "gu": "gu",
    "pa-in": "pa",
    "punjabi": "pa",
    "pa": "pa",
}

# Native voices from Cartesia's catalog
# Kavitha (Telugu). Override with CARTESIA_VOICE. Never put the API key in this file.
KAVITHA_VOICE_ID = "01d7796d-ac10-4ea3-8df0-3cc04f2d25ff"

DEFAULT_CARTESIA_VOICES: dict[str, str] = {
    "te": KAVITHA_VOICE_ID,
    "hi": "ce45ddca-5f4b-4047-ada3-3fce2bc78acd",  # Kavya - Clear Briefing (Hindi, feminine)
    "en": KAVITHA_VOICE_ID,  # Keep the multilingual speaker across switches unless explicitly configured.
}

# Friendly name aliases for Cartesia voices
CARTESIA_VOICE_ALIASES: dict[str, str] = {
    "vennela_te": "03d50989-32d3-43e8-a1b5-623316649d29",  # Public Telugu voice from the provider test fixture.
    "deepthi": "062c17da-6ab6-4ecc-9f8a-d2a3dace8003",
    "pavan": "ebecd063-10f4-422e-a8ff-556ce5c4d4e4",
    "divya": "292708e4-1200-4214-a3b7-f522a88c7284",
    "kavitha": KAVITHA_VOICE_ID,
    "ramya": "cf061d8b-a752-4865-81a2-57570a6e0565",
    "shanti": "4418bb06-8329-49a1-bb11-53bb64ca0547",
    "vidya": "3a8e6fea-81e5-4d4d-8755-86093146cdb8",
    "bhavani": "76961778-5ce4-4aa9-9cdf-66a029d61a8f",
    "sarika": "330c4fa0-1da3-4c55-8e97-951bfd724e20",
    "charan": "82c2afc8-ebbc-4802-8ccf-036dc0fa1e3b",
    "vikram": "38bded0a-3ab4-42d1-8e47-2e0b6b10ced9",
    "kavya": "ce45ddca-5f4b-4047-ada3-3fce2bc78acd",
    "kiara": "f8f5f1b2-f02d-4d8e-a40d-fd850a487b3d",
}

DEFAULT_CARTESIA_VOICE = DEFAULT_CARTESIA_VOICES["te"]
# Public Telugu catalog entry "Sindhu - Conversational Partner".
SINDHU_VOICE_ID = "07bc462a-c644-49f1-baf7-82d5599131be"
CARTESIA_VOICE_ALIASES["sindhu"] = SINDHU_VOICE_ID
# Languages whose Cartesia voice can be swapped in-call. Other languages stay on the current Cartesia voice.
CARTESIA_NATIVE_LANGUAGES = frozenset({"te", "hi", "en"})


def local_profile() -> bool:
    """Use one tested profile across projects on the development worker."""
    return os.getenv("NODE_ENV", "").strip().lower() == "development"


def call_pace(language: str, default: float) -> float:
    """Keep explicit deployment settings and non-Sindhu voices at their existing pace."""
    if (local_profile() and os.getenv("TTS_PROVIDER", "cartesia").lower() == "cartesia"
            and (language or "te").lower().startswith(("te", "en"))):
        default = 1.14
    return float(os.getenv("TTS_PACE") or default)


def local_speaker_context(context: dict) -> dict:
    """Align the local Sindhu introduction with the voice without editing CRM training."""
    if (not local_profile() or os.getenv("TTS_PROVIDER", "cartesia").lower() != "cartesia"
            or not str(context.get("language_mode") or "te-IN").lower().startswith(("te", "en"))):
        return context
    old = str(context.get("agent_name") or "").strip()
    if not old:
        return context
    name = "Sindhu"
    pattern = re.compile(r"(?<!\w)" + re.escape(old) + r"(?!\w)", re.I)
    def rename(value):
        return pattern.sub(name, value) if isinstance(value, str) else value

    result = dict(context, agent_name=name)
    if context.get("system_prompt"):
        result["system_prompt"] = rename(context["system_prompt"])
    if isinstance(context.get("greeting_templates"), dict):
        result["greeting_templates"] = {k: rename(v) for k, v in context["greeting_templates"].items()}
    if isinstance(context.get("training_spec"), dict):
        result["training_spec"] = dict(context["training_spec"], agent_name=name)
    return result


def call_voice(context: dict, voice: str) -> str:
    """Leave project settings intact. Local overrides apply at synthesis time."""
    if local_profile():
        return voice
    if (
        context.get("tenant_id") == "00000000-0000-0000-0000-000000000001"
        and context.get("company_name") == "ఆరుణ్య డెవలపర్స్"
        and context.get("project") == "వెన్నెల హైట్స్"
        and str(context.get("language_mode") or "te-IN").lower().startswith("te")
        and os.environ.get("TTS_PROVIDER", "cartesia").lower() == "cartesia"
        and voice in ("", "default", "kavitha_te_conversation")
        and not (os.environ.get("CARTESIA_VOICE_TE") or os.environ.get("CARTESIA_VOICE"))
    ):
        return "vennela_te"
    return voice


def cartesia_speaks(language: Optional[str]) -> bool:
    raw = (language or "te").strip().lower().replace("_", "-")
    target = LANGUAGE_MAP.get(raw, raw[:2] if len(raw) >= 2 else "te")
    return target in CARTESIA_NATIVE_LANGUAGES


class _CartesiaLocale(LanguageCode):
    """LiveKit's Cartesia serializer reads .language, which normally drops the region."""

    @property
    def language(self) -> str:
        return str(self)


def cartesia_output(language: str, voice: Optional[str]) -> tuple[str, str]:
    if local_profile() and language in ("te", "en"):
        return ("en-IN" if language == "en" else "te"), SINDHU_VOICE_ID
    return language, voice_for_cartesia_language(language, voice)


def preserve_cartesia_locale(instance: tts.TTS, language: str) -> None:
    if language == "en-IN":
        # Both HTTP and WebSocket requests serialize this instance's options.
        instance._opts.language = _CartesiaLocale(language)

_UUID_REGEX = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)


def is_valid_uuid(val: Optional[str]) -> bool:
    """Checks whether val is a valid UUID string required by Cartesia."""
    if not val or not isinstance(val, str):
        return False
    return bool(_UUID_REGEX.match(val.strip()))


def voice_for_cartesia_language(lang: str, custom_voice: Optional[str] = None) -> str:
    """Returns the Cartesia voice ID (UUID) for a given language.

    Validates that any custom or configured voice is a valid UUID or alias so Sarvam voice names
    (e.g. 'kavitha_te_conversation') never cause Cartesia API 400 errors.
    """
    raw = (lang or "te").strip().lower()
    target_lang = LANGUAGE_MAP.get(raw, raw[:2] if len(raw) >= 2 else "te")

    if custom_voice == "vennela_te" and target_lang != "te":
        custom_voice = None
    # 1. Custom voice passed as alias or valid UUID
    if custom_voice:
        clean = custom_voice.strip().lower()
        if clean in CARTESIA_VOICE_ALIASES:
            return CARTESIA_VOICE_ALIASES[clean]
        if is_valid_uuid(custom_voice):
            return custom_voice.strip()

    # 2. Language-specific environment variable override
    env_voice = None
    if target_lang == "te":
        env_voice = os.environ.get("CARTESIA_VOICE_TE")
    elif target_lang == "hi":
        env_voice = os.environ.get("CARTESIA_VOICE_HI")
    elif target_lang == "en":
        env_voice = os.environ.get("CARTESIA_VOICE_EN")

    if env_voice:
        clean_env = env_voice.strip().lower()
        if clean_env in CARTESIA_VOICE_ALIASES:
            return CARTESIA_VOICE_ALIASES[clean_env]
        if is_valid_uuid(env_voice):
            return env_voice.strip()

    # 3. Generic CARTESIA_VOICE env var
    generic_voice = os.environ.get("CARTESIA_VOICE")
    if generic_voice:
        clean_gen = generic_voice.strip().lower()
        if clean_gen in CARTESIA_VOICE_ALIASES:
            return CARTESIA_VOICE_ALIASES[clean_gen]
        if is_valid_uuid(generic_voice):
            return generic_voice.strip()

    # 4. Built-in defaults
    return DEFAULT_CARTESIA_VOICES.get(target_lang, DEFAULT_CARTESIA_VOICES["te"])


class CartesiaTTSProvider(TTSProvider):
    """Cartesia Sonic streaming TTS provider with sub-100ms first-byte latency."""

    def __init__(self, api_key: Optional[str] = None, http_session: Optional[aiohttp.ClientSession] = None):
        self.api_key = api_key or os.environ.get("CARTESIA_API_KEY")
        self._http_session = http_session

    def _get_http_session(self) -> Optional[aiohttp.ClientSession]:
        if self._http_session is not None and not self._http_session.closed:
            return self._http_session
        try:
            return utils.http_context.http_session()
        except RuntimeError:
            pass
        try:
            loop = asyncio.get_running_loop()
            self._http_session = aiohttp.ClientSession(loop=loop)
            return self._http_session
        except RuntimeError:
            return None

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
        # Bulbul-specific temperature, codec, and preprocessing flags do not apply to Cartesia.
        _ = (temperature, output_audio_codec, enable_preprocessing)
        model = (os.environ.get("CARTESIA_MODEL") or "sonic-3.6").strip()
        if local_profile() or voice == "vennela_te":
            model = "sonic-3.6"
        raw_lang = (language or os.environ.get("CARTESIA_LANGUAGE") or "te").strip().lower()
        target_lang = LANGUAGE_MAP.get(raw_lang, raw_lang[:2] if len(raw_lang) >= 2 else "te")

        # A Sarvam speaker name such as kavitha_te_conversation is not a Cartesia voice id.
        target_lang, selected_voice = cartesia_output(target_lang, voice)
        sr = sample_rate if sample_rate is not None else int(os.environ.get("TTS_SAMPLE_RATE", "8000"))
        session = self._get_http_session()

        # Cartesia Sonic 3.6 accepts speed in [0.6, 2.0].
        env_speed = os.environ.get("CARTESIA_SPEED")
        raw_speed = float(env_speed) if env_speed else (
            float(pace) if pace is not None else call_pace(target_lang, 1.0)
        )
        speed = max(0.6, min(2.0, raw_speed))
        pronunciation_dict_id = (os.environ.get("CARTESIA_PRONUNCIATION_DICT_ID") or "").strip() or None

        logger.info(
            "[Cartesia TTS] Initializing %s (voice=%s, language=%s, sample_rate=%d, speed=%.2f, dict=%s)",
            model,
            selected_voice,
            target_lang,
            sr,
            speed,
            "configured" if pronunciation_dict_id else "none",
        )

        kwargs: dict = {
            "api_key": self.api_key,
            "model": model,
            "language": target_lang,
            "encoding": "pcm_s16le",
            "voice": selected_voice,
            "sample_rate": sr,
            "word_timestamps": False,
            "tokenizer": tokenize.basic.SentenceTokenizer(min_sentence_len=1),
        }
        if model.startswith("sonic-3"):
            kwargs["speed"] = speed
        if pronunciation_dict_id:
            kwargs["pronunciation_dict_id"] = pronunciation_dict_id
        if session is not None:
            kwargs["http_session"] = session

        primary_tts = cartesia.TTS(**kwargs)
        preserve_cartesia_locale(primary_tts, target_lang)
        allow_fallback = os.environ.get("TTS_ALLOW_PROVIDER_FALLBACK", "false").strip().lower() in (
            "true",
            "1",
            "yes",
        )
        if not allow_fallback:
            return primary_tts

        from .fallback_tts import wrap_cartesia_with_sarvam

        return wrap_cartesia_with_sarvam(
            primary_tts,
            voice=voice,
            sample_rate=sr,
            pace=pace,
            temperature=temperature,
            language=language,
            output_audio_codec=output_audio_codec,
            enable_preprocessing=enable_preprocessing,
        )

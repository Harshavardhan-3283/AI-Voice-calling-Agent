import os
from typing import Optional

from .base import LLMProvider, STTProvider, TTSProvider
from .cartesia import CartesiaTTSProvider
from .sarvam import SarvamLLMProvider, SarvamSTTProvider, SarvamTTSProvider


def get_tts_provider(provider_name: Optional[str] = None, language: Optional[str] = None) -> TTSProvider:
    """Returns the configured TTSProvider ('cartesia' or 'sarvam').
    
    If TTS_PROVIDER is explicitly set to 'cartesia' or 'sarvam', honours the explicit choice.
    When PREFER_SARVAM_FOR_INDIC is true (default true) and the language is Indic
    (Telugu, Hindi, Tamil, Kannada, etc.), routes to Sarvam AI Bulbul (v4-flash) if SARVAM_API_KEY
    is set to natively pronounce mixed English/Indic words with authentic regional accents.
    """
    explicit = (provider_name or os.environ.get("TTS_PROVIDER") or "").strip().lower()
    if explicit == "cartesia":
        return CartesiaTTSProvider()
    if explicit == "sarvam":
        return SarvamTTSProvider()

    prefer_sarvam = os.environ.get("PREFER_SARVAM_FOR_INDIC", "true").strip().lower() in ("true", "1", "yes")
    lang_clean = (language or os.environ.get("TTS_LANGUAGE") or "te-in").strip().lower()
    is_indic = any(lang_clean.startswith(prefix) for prefix in ("te", "hi", "ta", "kn", "ml", "mr", "bn", "gu", "pa", "od"))

    if prefer_sarvam and is_indic and os.environ.get("SARVAM_API_KEY"):
        return SarvamTTSProvider()

    default = "cartesia" if os.environ.get("CARTESIA_API_KEY") else "sarvam"
    name = (explicit or default).strip().lower()
    if name == "cartesia":
        return CartesiaTTSProvider()
    return SarvamTTSProvider()


__all__ = [
    "STTProvider",
    "LLMProvider",
    "TTSProvider",
    "SarvamSTTProvider",
    "SarvamLLMProvider",
    "SarvamTTSProvider",
    "CartesiaTTSProvider",
    "get_tts_provider",
]

import os
from typing import Optional

from .base import LLMProvider, STTProvider, TTSProvider
from .cartesia import CartesiaTTSProvider
from .sarvam import SarvamLLMProvider, SarvamSTTProvider, SarvamTTSProvider


def get_tts_provider(provider_name: Optional[str] = None, language: Optional[str] = None) -> TTSProvider:
    """Cartesia speaks. Sarvam is used only when TTS_PROVIDER=sarvam.

    `language` is kept so existing callers can pass the call language. It does not
    select the engine: a Tamil turn must not fall back to Sarvam TTS.
    """
    del language
    name = (provider_name or os.environ.get("TTS_PROVIDER", "cartesia")).strip().lower()
    if name == "sarvam":
        return SarvamTTSProvider()
    return CartesiaTTSProvider()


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

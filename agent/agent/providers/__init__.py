import os
from typing import Optional

from .base import LLMProvider, STTProvider, TTSProvider
from .cartesia import CartesiaTTSProvider
from .sarvam import SarvamLLMProvider, SarvamSTTProvider, SarvamTTSProvider


def get_tts_provider(provider_name: Optional[str] = None) -> TTSProvider:
    """Returns the configured TTSProvider ('cartesia' or 'sarvam')."""
    name = (provider_name or os.environ.get("TTS_PROVIDER", "sarvam")).strip().lower()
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

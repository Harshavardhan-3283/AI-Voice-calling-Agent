import os
from typing import Optional

from .base import LLMProvider, STTProvider, TTSProvider
from .cartesia import CartesiaTTSProvider
from .sarvam import SarvamLLMProvider, SarvamSTTProvider, SarvamTTSProvider


def get_tts_provider(provider_name: Optional[str] = None, language: Optional[str] = None) -> TTSProvider:
    """Cartesia for Telugu, Hindi, and English. Sarvam's native speaker for the other Indian languages."""
    name = (provider_name or os.environ.get("TTS_PROVIDER", "sarvam")).strip().lower()
    if name == "cartesia":
        from .cartesia import cartesia_speaks

        if language is not None and not cartesia_speaks(language):
            return SarvamTTSProvider()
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

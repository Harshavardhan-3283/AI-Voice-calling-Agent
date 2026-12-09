"""Abstract base interfaces for Speech-to-Text, LLM, and Text-to-Speech providers.

These small interfaces ensure that any provider (Sarvam, Deepgram, Cartesia, OpenAI)
can be swapped or mocked in unit tests without touching the core voice pipeline logic.
"""

from abc import ABC, abstractmethod
from typing import Optional

from livekit.agents import llm, stt, tts


class STTProvider(ABC):
    """Abstract interface for Speech-to-Text providers."""

    @abstractmethod
    def create_stt(self, language: str = "te-IN", sample_rate: int = 16000) -> stt.STT:
        """Create a streaming STT instance."""
        pass


class LLMProvider(ABC):
    """Abstract interface for Large Language Model providers."""

    @abstractmethod
    def create_llm(self, model: Optional[str] = None) -> llm.LLM:
        """Create a streaming LLM instance with reasoning disabled."""
        pass


class TTSProvider(ABC):
    """Abstract interface for Text-to-Speech providers."""

    @abstractmethod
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
        """Create a streaming TTS instance with specified voice, sample rate, and pace."""
        pass

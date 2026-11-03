"""Unit tests for Cartesia Sonic TTS Provider integration."""

import os
from unittest.mock import MagicMock, patch
import pytest

from agent.providers import CartesiaTTSProvider, SarvamTTSProvider, get_tts_provider
from agent.providers.cartesia import (
    DEFAULT_CARTESIA_VOICE,
    DEFAULT_CARTESIA_VOICES,
    LANGUAGE_MAP,
    is_valid_uuid,
    voice_for_cartesia_language,
)
from agent.providers.sarvam import switch_tts_language


def test_uuid_validation():
    assert is_valid_uuid("292708e4-1200-4214-a3b7-f522a88c7284") is True
    assert is_valid_uuid("kavitha_te_conversation") is False
    assert is_valid_uuid("pooja_te_conversation") is False
    assert is_valid_uuid("") is False
    assert is_valid_uuid(None) is False


def test_voice_for_cartesia_language():
    # If custom_voice is valid UUID, use it
    assert voice_for_cartesia_language("te", "292708e4-1200-4214-a3b7-f522a88c7284") == "292708e4-1200-4214-a3b7-f522a88c7284"
    # Friendly alias resolution
    assert voice_for_cartesia_language("te", "deepthi") == "062c17da-6ab6-4ecc-9f8a-d2a3dace8003"
    assert voice_for_cartesia_language("te", "pavan") == "ebecd063-10f4-422e-a8ff-556ce5c4d4e4"
    # If custom_voice is Sarvam persona name, fallback to Cartesia Telugu default (Deepthi)
    assert voice_for_cartesia_language("te", "kavitha_te_conversation") == DEFAULT_CARTESIA_VOICES["te"]
    # Hindi default
    assert voice_for_cartesia_language("hi") == DEFAULT_CARTESIA_VOICES["hi"]
    # English default
    assert voice_for_cartesia_language("en") == DEFAULT_CARTESIA_VOICES["en"]


def test_language_map():
    assert LANGUAGE_MAP["te-in"] == "te"
    assert LANGUAGE_MAP["telugu"] == "te"
    assert LANGUAGE_MAP["hi-in"] == "hi"
    assert LANGUAGE_MAP["english"] == "en"


def test_get_tts_provider_factory(monkeypatch):
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    p1 = get_tts_provider()
    assert isinstance(p1, SarvamTTSProvider)

    monkeypatch.setenv("TTS_PROVIDER", "cartesia")
    p2 = get_tts_provider()
    assert isinstance(p2, CartesiaTTSProvider)

    p3 = get_tts_provider("sarvam")
    assert isinstance(p3, SarvamTTSProvider)

    p4 = get_tts_provider("cartesia")
    assert isinstance(p4, CartesiaTTSProvider)


@patch("agent.providers.cartesia.cartesia.TTS")
def test_cartesia_tts_creation(mock_tts, monkeypatch):
    monkeypatch.setenv("CARTESIA_API_KEY", "test_cartesia_key")
    monkeypatch.setenv("CARTESIA_MODEL", "sonic-3")
    monkeypatch.setenv("TTS_SAMPLE_RATE", "8000")

    provider = CartesiaTTSProvider(api_key="test_cartesia_key")
    inst = provider.create_tts(
        voice="292708e4-1200-4214-a3b7-f522a88c7284",
        language="te-IN",
        sample_rate=8000,
        pace=1.05,
    )

    mock_tts.assert_called_once()
    call_kwargs = mock_tts.call_args[1]
    assert call_kwargs["api_key"] == "test_cartesia_key"
    assert call_kwargs["model"] == "sonic-3"
    assert call_kwargs["language"] == "te"
    assert call_kwargs["encoding"] == "pcm_s16le"
    assert call_kwargs["voice"] == "292708e4-1200-4214-a3b7-f522a88c7284"
    assert call_kwargs["sample_rate"] == 8000
    assert call_kwargs["speed"] == 1.05
    assert call_kwargs["word_timestamps"] is False


@patch("agent.providers.cartesia.cartesia.TTS")
def test_cartesia_tts_fallback_for_sarvam_voice(mock_tts, monkeypatch):
    monkeypatch.setenv("CARTESIA_API_KEY", "test_cartesia_key")
    provider = CartesiaTTSProvider(api_key="test_cartesia_key")

    # When CRM passes Sarvam voice persona name, Cartesia provider falls back to Divya UUID
    provider.create_tts(
        voice="kavitha_te_conversation",
        language="te-IN",
        sample_rate=8000,
    )
    mock_tts.assert_called_once()
    assert mock_tts.call_args[1]["voice"] == DEFAULT_CARTESIA_VOICES["te"]


def test_cartesia_switch_tts_language():
    mock_inst = MagicMock()
    mock_inst.provider = "Cartesia"
    mock_inst._opts = MagicMock()
    mock_inst._opts.language = "te"
    mock_inst._opts.voice = DEFAULT_CARTESIA_VOICES["te"]

    # Switch to Hindi
    changed = switch_tts_language(mock_inst, "hi-IN")
    assert changed is True
    mock_inst.update_options.assert_called_once_with(
        language="hi",
        voice=DEFAULT_CARTESIA_VOICES["hi"],
    )

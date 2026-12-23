"""Unit tests for Cartesia Sonic TTS Provider integration."""

from unittest.mock import MagicMock, patch

import pytest
from agent.providers import CartesiaTTSProvider, SarvamTTSProvider, get_tts_provider
from agent.providers.cartesia import (
    DEFAULT_CARTESIA_VOICES,
    KAVITHA_VOICE_ID,
    LANGUAGE_MAP,
    SINDHU_VOICE_ID,
    is_valid_uuid,
    voice_for_cartesia_language,
)
from agent.providers.sarvam import switch_tts_language


@pytest.fixture(autouse=True)
def _clear_cartesia_voice_environment(monkeypatch):
    """Keep default voice and language-switch tests independent of the developer's .env file."""
    monkeypatch.delenv("NODE_ENV", raising=False)
    for name in (
        "CARTESIA_VOICE",
        "CARTESIA_VOICE_TE",
        "CARTESIA_VOICE_HI",
        "CARTESIA_VOICE_EN",
        "CARTESIA_LANGUAGE",
    ):
        monkeypatch.delenv(name, raising=False)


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
    # If custom_voice is a Sarvam speaker name, use the Telugu Cartesia default (Kavitha)
    assert voice_for_cartesia_language("te", "kavitha_te_conversation") == DEFAULT_CARTESIA_VOICES["te"]
    # Hindi default
    assert voice_for_cartesia_language("hi") == DEFAULT_CARTESIA_VOICES["hi"]
    # English default
    assert voice_for_cartesia_language("en") == DEFAULT_CARTESIA_VOICES["en"]


def test_language_specific_voice_does_not_override_other_languages(monkeypatch):
    monkeypatch.setenv("CARTESIA_VOICE_TE", "03d50989-32d3-43e8-a1b5-623316649d29")
    assert voice_for_cartesia_language("te-IN") == "03d50989-32d3-43e8-a1b5-623316649d29"
    assert voice_for_cartesia_language("hi-IN") == DEFAULT_CARTESIA_VOICES["hi"]
    assert voice_for_cartesia_language("en-IN") == DEFAULT_CARTESIA_VOICES["en"]


def test_language_map():
    assert LANGUAGE_MAP["te-in"] == "te"
    assert LANGUAGE_MAP["telugu"] == "te"
    assert LANGUAGE_MAP["hi-in"] == "hi"
    assert LANGUAGE_MAP["english"] == "en"


def test_get_tts_provider_factory(monkeypatch):
    monkeypatch.delenv("TTS_PROVIDER", raising=False)
    assert isinstance(get_tts_provider(), CartesiaTTSProvider)
    assert isinstance(get_tts_provider(language="ta-IN"), CartesiaTTSProvider)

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


_SARVAM_ONLY = {
    "pace",
    "temperature",
    "enable_preprocessing",
    "output_audio_codec",
    "min_buffer_size",
    "max_chunk_length",
    "speaker",
    "target_language_code",
}


@patch("agent.providers.cartesia.cartesia.TTS")
def test_cartesia_tts_creation(mock_tts, monkeypatch):
    monkeypatch.setenv("CARTESIA_API_KEY", "test_cartesia_key")
    monkeypatch.setenv("CARTESIA_MODEL", "sonic-3.6")
    monkeypatch.setenv("TTS_PACE", "0.98")
    monkeypatch.setenv("TTS_TEMPERATURE", "0.65")
    monkeypatch.setenv("TTS_ENABLE_PREPROCESSING", "true")
    monkeypatch.setenv("TTS_MIN_BUFFER_SIZE", "30")
    monkeypatch.setenv("TTS_MAX_CHUNK_LENGTH", "120")

    provider = CartesiaTTSProvider(api_key="test_cartesia_key")
    provider.create_tts(
        voice="292708e4-1200-4214-a3b7-f522a88c7284",
        language="te-IN",
        sample_rate=8000,
        pace=1.05,
        temperature=0.65,
        output_audio_codec="linear16",
        enable_preprocessing=True,
    )

    mock_tts.assert_called_once()
    call_kwargs = mock_tts.call_args[1]
    assert call_kwargs["api_key"] == "test_cartesia_key"
    assert call_kwargs["model"] == "sonic-3.6"
    assert call_kwargs["language"] == "te"
    assert call_kwargs["encoding"] == "pcm_s16le"
    assert call_kwargs["voice"] == "292708e4-1200-4214-a3b7-f522a88c7284"
    assert call_kwargs["sample_rate"] == 8000
    assert call_kwargs["word_timestamps"] is False
    assert call_kwargs["speed"] == 1.05
    assert _SARVAM_ONLY.isdisjoint(call_kwargs)


@patch("agent.providers.cartesia.cartesia.TTS")
def test_cartesia_phone_defaults_are_sonic_kavitha_telugu_8k(mock_tts, monkeypatch):
    monkeypatch.setenv("CARTESIA_API_KEY", "test_cartesia_key")
    monkeypatch.delenv("CARTESIA_MODEL", raising=False)
    monkeypatch.delenv("CARTESIA_VOICE", raising=False)
    monkeypatch.delenv("CARTESIA_LANGUAGE", raising=False)
    monkeypatch.setenv("TTS_PACE", "0.5")

    CartesiaTTSProvider(api_key="test_cartesia_key").create_tts(
        voice="kavitha_te_conversation",
        language="te-IN",
        sample_rate=8000,
        pace=0.98,
        temperature=0.65,
        enable_preprocessing=True,
    )

    call_kwargs = mock_tts.call_args[1]
    assert call_kwargs["model"] == "sonic-3.6"
    assert call_kwargs["language"] == "te"
    assert call_kwargs["voice"] == KAVITHA_VOICE_ID
    assert call_kwargs["sample_rate"] == 8000
    assert call_kwargs["encoding"] == "pcm_s16le"
    assert call_kwargs["speed"] == 0.98
    assert _SARVAM_ONLY.isdisjoint(call_kwargs)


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


@pytest.mark.asyncio
@pytest.mark.parametrize("project_voice", ["divya", "kavitha_te_conversation", None])
async def test_development_cartesia_wire_locale_and_switching(monkeypatch, project_voice):
    from livekit.plugins.cartesia.tts import _to_cartesia_options

    monkeypatch.setenv("NODE_ENV", "development")
    monkeypatch.setenv("TTS_PROVIDER", "cartesia")
    monkeypatch.delenv("TTS_PACE", raising=False)
    monkeypatch.delenv("CARTESIA_SPEED", raising=False)
    monkeypatch.setenv("CARTESIA_MODEL", "sonic-3")
    monkeypatch.setenv("CARTESIA_VOICE_EN", "kiara")
    monkeypatch.delenv("TTS_ALLOW_PROVIDER_FALLBACK", raising=False)
    voice = CartesiaTTSProvider(api_key="test").create_tts(voice=project_voice, language="en-IN")
    try:
        for lang, expected in [("en-IN", "en-IN"), ("te-IN", "te"), ("en-IN", "en-IN")]:
            switch_tts_language(voice, lang, telugu_voice=project_voice)
            for streaming in (True, False):
                payload = _to_cartesia_options(voice._opts, streaming=streaming)
                assert payload["language"] == expected
                assert payload["voice"]["id"] == SINDHU_VOICE_ID
                assert payload["model_id"] == "sonic-3.6"
                assert payload["generation_config"]["speed"] == 1.14
    finally:
        await voice.aclose()


def test_local_speed_respects_other_providers_and_config(monkeypatch):
    from agent.providers.cartesia import call_pace

    monkeypatch.setenv("NODE_ENV", "development")
    monkeypatch.delenv("TTS_PACE", raising=False)
    monkeypatch.setenv("TTS_PROVIDER", "cartesia")
    assert call_pace("te-IN", 0.92) == 1.14
    assert call_pace("hi-IN", 0.92) == 0.92
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    assert call_pace("te-IN", 0.92) == 0.92
    monkeypatch.setenv("TTS_PROVIDER", "cartesia")
    monkeypatch.setenv("NODE_ENV", "production")
    assert call_pace("te-IN", 0.92) == 0.92
    monkeypatch.setenv("NODE_ENV", "development")
    monkeypatch.setenv("TTS_PACE", "1.03")
    assert call_pace("te-IN", 0.92) == 1.03

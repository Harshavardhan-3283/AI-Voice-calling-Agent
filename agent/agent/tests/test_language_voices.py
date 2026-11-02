"""One natural voice per call language; Telugu keeps the owner's TTS_MODEL / TTS_VOICE choice."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from agent.providers.sarvam import (
    LANGUAGE_VOICES,
    normalize_tts_language,
    switch_tts_language,
    voice_for_language,
)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("TTS_MODEL", "bulbul:v3")
    monkeypatch.setenv("TTS_VOICE", "kavitha")
    for code in LANGUAGE_VOICES:
        monkeypatch.delenv(f"TTS_VOICE_{code[:2].upper()}", raising=False)


@pytest.mark.parametrize(
    ("given", "code"),
    [("hi-IN", "hi-IN"), ("Hindi (हिन्दी)", "hi-IN"), ("English", "en-IN"), ("or-IN", "od-IN"), ("", "te-IN"), (None, "te-IN")],
)
def test_language_codes(given, code):
    assert normalize_tts_language(given) == code


def test_each_language_has_its_own_voice():
    assert voice_for_language("hi-IN") == ("bulbul:v4-flash", "aparna_hi_customer")
    assert voice_for_language("ml-IN") == ("bulbul:v3", "pooja")
    assert voice_for_language("English") == ("bulbul:v4-flash", "aparna_en_companion")


def test_telugu_follows_the_configured_voice_and_the_tenant_voice_only_for_telugu():
    assert voice_for_language("te-IN") == ("bulbul:v3", "kavitha")
    assert voice_for_language("te-IN", telugu_voice="roopa") == ("bulbul:v3", "roopa")
    assert voice_for_language("hi-IN", telugu_voice="roopa") == ("bulbul:v4-flash", "aparna_hi_customer")


def test_language_override(monkeypatch):
    monkeypatch.setenv("TTS_VOICE_HI", "ritu_hi_customer_warm")
    assert voice_for_language("hi-IN") == ("bulbul:v4-flash", "ritu_hi_customer_warm")
    monkeypatch.setenv("TTS_VOICE_TA", "ritu")
    assert voice_for_language("ta-IN") == ("bulbul:v3", "ritu")


def test_switch_keeps_a_v3_voice_and_changes_only_the_language():
    tts = SimpleNamespace(_opts=SimpleNamespace(target_language_code="te-IN", model="bulbul:v3", speaker="kavitha"), _pool=MagicMock())
    assert switch_tts_language(tts, "hi-IN") is True
    assert (tts._opts.target_language_code, tts._opts.model, tts._opts.speaker) == ("hi-IN", "bulbul:v3", "kavitha")
    tts._pool.invalidate.assert_not_called()


def test_switch_from_a_v4_persona_takes_the_new_language_voice_and_drops_the_pooled_socket():
    tts = SimpleNamespace(
        _opts=SimpleNamespace(target_language_code="hi-IN", model="bulbul:v4-flash", speaker="aparna_hi_customer"),
        _pool=MagicMock(),
    )
    assert switch_tts_language(tts, "ml-IN") is True
    assert (tts._opts.target_language_code, tts._opts.model, tts._opts.speaker) == ("ml-IN", "bulbul:v3", "pooja")
    tts._pool.invalidate.assert_called_once()

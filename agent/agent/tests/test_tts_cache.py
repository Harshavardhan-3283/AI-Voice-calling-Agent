"""Phone-path TTS caching: 8 kHz acknowledgement clips and fixed greetings (cost tweak 1)."""

import contextvars
import io
import math
import struct
import wave
from pathlib import Path
from typing import Any

import pytest
from agent import audio_cache as audio_cache_mod
from agent.audio_cache import ACKNOWLEDGEMENT_GROUPS, LEGACY_ACKNOWLEDGEMENTS, AudioCache, set_ack_cache_allowed
from agent.exotel_stream import tts_cache
from agent.exotel_stream.session import ExotelStreamSession
from agent.exotel_stream.tts_cache import GreetingCache, greeting_is_lead_independent

INBOUND_CTX = {
    "direction": "inbound",
    "lead_source": "inbound",
    "lead_name": "ఇన్‌బౌండ్ కాలర్",
    "company_name": "ఆరుణ్య డెవలపర్స్",
    "agent_name": "మాయ",
    "project": "వెన్నెల హైట్స్",
}
OUTBOUND_CTX = {**INBOUND_CTX, "direction": "outbound", "lead_source": "website", "lead_name": "సురేష్"}


def tone_wav(seconds: float = 0.3, rate: int = 8000) -> bytes:
    n = int(seconds * rate)
    pcm = b"".join(struct.pack("<h", int(4000 * math.sin(2 * math.pi * 300 * i / rate))) for i in range(n))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return buf.getvalue()


class FakeWS:
    closed = False

    async def send_str(self, data: str) -> None:
        pass

    async def close(self, code: int = 1000, message: bytes = b"") -> None:
        self.closed = True


# --- greetings ------------------------------------------------------------------------------


def test_inbound_and_callback_greetings_are_cacheable_outbound_with_name_is_not():
    assert greeting_is_lead_independent(INBOUND_CTX) is True
    assert greeting_is_lead_independent({**OUTBOUND_CTX, "lead_source": "callback"}) is True
    assert greeting_is_lead_independent(OUTBOUND_CTX) is False


def test_greeting_cache_round_trip_and_key(tmp_path: Path):
    cache = GreetingCache(cache_dir=tmp_path)
    text = "నమస్తే అండి, నేను మాయ, ఏఐ అసిస్టెంట్ని."
    assert cache.get_frames(text, "roopa", 1.0, 0.6) is None
    cache.store(text, "roopa", 1.0, 0.6, tone_wav())
    frames = cache.get_frames(text, "roopa", 1.0, 0.6)
    assert frames and frames[0].sample_rate == 8000
    # different voice / temperature / text -> different clip
    assert cache.get_frames(text, "kavitha", 1.0, 0.6) is None
    assert cache.get_frames(text, "roopa", 1.0, 0.5) is None
    assert cache.key(text, "roopa", 1.0, 0.6) != cache.key(text + "!", "roopa", 1.0, 0.6)


def test_greeting_cache_rejects_wrong_sample_rate(tmp_path: Path):
    cache = GreetingCache(cache_dir=tmp_path)
    cache.store("x", "roopa", 1.0, 0.6, tone_wav(rate=16000))
    assert cache.get_frames("x", "roopa", 1.0, 0.6) is None


@pytest.mark.asyncio
async def test_greeting_render_needs_a_real_key(tmp_path: Path, monkeypatch):
    cache = GreetingCache(cache_dir=tmp_path)
    monkeypatch.setenv("SARVAM_API_KEY", "")
    assert await cache.render("x", "roopa", 1.0, 0.6) is False
    assert await cache.render("x", "roopa", 1.0, 0.6, api_key="fake_key") is False


@pytest.mark.asyncio
async def test_greeting_render_stores_clip_once(tmp_path: Path, monkeypatch):
    import base64
    import os

    calls: list[dict[str, Any]] = []

    class Resp:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {"audios": [base64.b64encode(tone_wav()).decode()]}

    class Client:
        def __init__(self, *a: Any, **k: Any) -> None:
            pass

        async def __aenter__(self) -> "Client":
            return self

        async def __aexit__(self, *a: Any) -> None:
            pass

        async def post(self, url: str, json: dict[str, Any], headers: dict[str, str]) -> Resp:
            calls.append(json)
            return Resp()

    monkeypatch.setattr(tts_cache.httpx, "AsyncClient", Client)
    monkeypatch.setenv("SARVAM_API_KEY", "test-not-fake")
    cache = GreetingCache(cache_dir=tmp_path)
    cache.render_in_background("గ్రీటింగ్", "roopa", 1.0, 0.6)
    cache.render_in_background("గ్రీటింగ్", "roopa", 1.0, 0.6)  # deduplicated while in flight
    await cache.aclose()
    assert len(calls) == 1
    expected_model = os.environ.get("TTS_MODEL", "bulbul:v3")
    assert calls[0]["speech_sample_rate"] == 8000 and calls[0]["model"] == expected_model
    assert cache.get_frames("గ్రీటింగ్", "roopa", 1.0, 0.6)


def _session_with_cache(monkeypatch, tmp_path: Path, context: dict[str, Any]) -> tuple[ExotelStreamSession, GreetingCache, list]:
    cache = GreetingCache(cache_dir=tmp_path)
    renders: list[str] = []
    monkeypatch.setattr(cache, "render_in_background", lambda text, *a: renders.append(text))
    monkeypatch.setattr("agent.exotel_stream.session.default_greeting_cache", cache)
    sess = ExotelStreamSession(ws=FakeWS())  # type: ignore[arg-type]
    sess.context = context
    sess._tts_cache_on = True
    sess._tts_voice, sess._tts_pace, sess._tts_temperature = "roopa", 1.0, 0.6
    return sess, cache, renders


def test_session_serves_fixed_greeting_from_cache_and_renders_on_miss(monkeypatch, tmp_path: Path):
    from agent.main import get_greeting_text
    from agent.normalizer import normalize_telugu_speech

    sess, cache, renders = _session_with_cache(monkeypatch, tmp_path, INBOUND_CTX)
    greeting = get_greeting_text(INBOUND_CTX)
    assert sess._cached_greeting_frames(greeting) is None  # miss -> one background render
    assert renders == [normalize_telugu_speech(greeting)]
    cache.store(normalize_telugu_speech(greeting), "roopa", 1.0, 0.6, tone_wav())
    assert sess._cached_greeting_frames(greeting)


def test_session_never_caches_greeting_with_lead_name(monkeypatch, tmp_path: Path):
    from agent.main import get_greeting_text

    sess, _cache, renders = _session_with_cache(monkeypatch, tmp_path, OUTBOUND_CTX)
    assert sess._cached_greeting_frames(get_greeting_text(OUTBOUND_CTX)) is None
    assert renders == []


def test_session_with_fake_tts_does_not_use_cache():
    sess = ExotelStreamSession(ws=FakeWS(), tts_provider=object())  # type: ignore[arg-type]
    assert sess._cached_greeting_frames("x") is None


# --- acknowledgement clips ------------------------------------------------------------------


def _all_phrases() -> list[str]:
    return [p for ps in ACKNOWLEDGEMENT_GROUPS.values() for p in ps] + list(LEGACY_ACKNOWLEDGEMENTS)


def _prefill_disk(cache: AudioCache, voice: str, pace: float, silent_one: bool = False) -> None:
    sub = cache.cache_dir / f"{voice}_pace{pace:.2f}_8000hz"
    sub.mkdir(parents=True, exist_ok=True)
    for i, phrase in enumerate(_all_phrases()):
        for temp in audio_cache_mod.TEMPERATURE_VARIANTS:
            data = audio_cache_mod.create_mock_wav_bytes(phrase, 8000) if (silent_one and i == 0) else tone_wav()
            (sub / f"{cache._get_clip_slug(phrase, temp)}.wav").write_bytes(data)


@pytest.mark.asyncio
async def test_warm_ack_cache_without_key_does_nothing(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(tts_cache, "default_audio_cache", AudioCache(cache_dir=tmp_path))
    monkeypatch.setenv("SARVAM_API_KEY", "")
    assert await tts_cache.warm_ack_cache("roopa", 1.0, 0.6) is False
    assert tts_cache.ack_cache_ready("roopa", 1.0) is False


@pytest.mark.asyncio
async def test_warm_ack_cache_from_disk_is_ready_only_when_all_clips_have_audio(monkeypatch, tmp_path: Path):
    cache = AudioCache(cache_dir=tmp_path)
    monkeypatch.setattr(tts_cache, "default_audio_cache", cache)
    _prefill_disk(cache, "roopa", 1.0)  # every clip on disk -> no Sarvam request
    assert await tts_cache.warm_ack_cache("roopa", 1.0, 0.6, api_key="test-not-fake") is True
    assert tts_cache.ack_cache_ready("roopa", 1.0) is True
    assert tts_cache.ack_cache_ready("kavitha", 1.0) is False  # other voice: never play these clips

    cache2 = AudioCache(cache_dir=tmp_path / "b")
    monkeypatch.setattr(tts_cache, "default_audio_cache", cache2)
    _prefill_disk(cache2, "roopa", 1.0, silent_one=True)
    assert await tts_cache.warm_ack_cache("roopa", 1.0, 0.6, api_key="test-not-fake") is False
    assert tts_cache.ack_cache_ready("roopa", 1.0) is False


def test_legacy_phrase_uses_rendered_clip_not_silence(tmp_path: Path):
    cache = AudioCache(cache_dir=tmp_path)
    _prefill_disk(cache, "roopa", 1.0)
    cache.ensure_cache(voice="roopa", pace=1.0, sample_rate=8000, api_key="test-not-fake")
    match = cache.get_acknowledgement_match("మంచిది అండి. వివరాలు పంపుతాను.")
    assert match is not None
    pcm = b"".join(bytes(f.data) for f in match[2])
    assert pcm.strip(b"\x00"), "legacy clip must be real audio"


def test_ack_cache_gate_is_per_context(tmp_path: Path):
    cache = AudioCache(cache_dir=tmp_path)
    cache.ensure_cache(voice="roopa", pace=1.0, sample_rate=8000, api_key="fake_offline")

    def blocked() -> Any:
        set_ack_cache_allowed(False)
        return cache.get_acknowledgement_match("సరే అండి. చెప్తాను."), cache.get_clip_for_group("neutral")

    assert contextvars.copy_context().run(blocked) == (None, None)
    # other contexts (e.g. the browser path) are unaffected
    assert contextvars.copy_context().run(lambda: cache.get_acknowledgement_match("సరే అండి. చెప్తాను.")) is not None

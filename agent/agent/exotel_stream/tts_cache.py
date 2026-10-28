"""Pre-rendered 8 kHz audio for the Exotel phone path (cuts Sarvam TTS characters per call).

Two caches:
- Acknowledgement clips ("సరే అండి." ...): the shared `default_audio_cache` from audio_cache.py,
  warmed once at 8 kHz when the stream server starts (rendered clips are kept on disk under
  agent/cache/audio/<voice>_pace<p>_8000hz/, so later starts make no Sarvam requests).
- Fixed greetings: a greeting whose text does not depend on the lead (e.g. the inbound and
  callback templates) is rendered once per (text, voice, pace, temperature) and then played from
  disk on every later call. Greetings that contain the lead's name are never cached.

Disable with EXOTEL_TTS_CACHE=0.
"""

import asyncio
import base64
import hashlib
import io
import logging
import os
import wave
from pathlib import Path
from typing import Any, AsyncIterator, Optional

import httpx
from livekit import rtc

try:
    from agent.audio_cache import DEFAULT_CACHE_DIR, default_audio_cache, wav_to_audio_frames
    from agent.main import get_greeting_text
except ImportError:
    from audio_cache import DEFAULT_CACHE_DIR, default_audio_cache, wav_to_audio_frames
    from main import get_greeting_text

logger = logging.getLogger("voice_agent.exotel_stream.tts_cache")

PHONE_SAMPLE_RATE = 8000
SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
GREETING_CACHE_DIR = DEFAULT_CACHE_DIR / "greetings"
# Two Telugu-script placeholders (no transliteration request) used to test name independence.
_NAME_PROBES = ("అ", "ఆ")


def tts_cache_enabled() -> bool:
    return (os.environ.get("EXOTEL_TTS_CACHE") or "1").lower() not in ("0", "false", "no")


def _usable_api_key(api_key: Optional[str] = None) -> str:
    key = api_key if api_key is not None else os.environ.get("SARVAM_API_KEY", "")
    return "" if not key or key.startswith("fake_") else key


# (voice, pace) pairs whose 8 kHz acknowledgement clips are all real audio (no silent fallbacks).
_ack_ready: set[tuple[str, float]] = set()


def ack_cache_ready(voice: str, pace: float) -> bool:
    """True when cached acknowledgements may be played on a call with this voice and pace."""
    return (voice, pace) in _ack_ready and default_audio_cache.matches(voice, pace, PHONE_SAMPLE_RATE)


def _all_clips_have_audio() -> bool:
    clips = [b for cid, b in default_audio_cache._cache.items() if "__t" in cid]
    if not clips:
        return False
    for wav_bytes in clips:
        try:
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                pcm = wf.readframes(wf.getnframes())
        except Exception:
            return False
        if not pcm or not pcm.strip(b"\x00"):
            return False
    return True


async def warm_ack_cache(voice: str, pace: float, temperature: float, api_key: Optional[str] = None) -> bool:
    """Warms the acknowledgement clips at 8 kHz in a worker thread (ensure_cache blocks on HTTP).

    Clips already on disk cost nothing; missing ones are rendered once with Sarvam.
    Without a usable SARVAM_API_KEY nothing is warmed (ensure_cache would fall back to silence).
    Returns True when every clip has real audio for these settings.
    """
    key = _usable_api_key(api_key)
    if not key:
        logger.info("[TTSCache] no SARVAM_API_KEY: acknowledgement clips not warmed")
        return False
    _ack_ready.discard((voice, pace))
    await asyncio.to_thread(
        default_audio_cache.ensure_cache,
        voice=voice,
        pace=pace,
        sample_rate=PHONE_SAMPLE_RATE,
        temperature=temperature,
        api_key=key,
    )
    ok = default_audio_cache.matches(voice, pace, PHONE_SAMPLE_RATE) and _all_clips_have_audio()
    if ok:
        _ack_ready.add((voice, pace))
    else:
        logger.warning("[TTSCache] some acknowledgement clips failed to render; cached acks stay off")
    logger.info("[TTSCache] acknowledgement clips at 8 kHz ready=%s (voice=%s)", ok, voice)
    return ok


def greeting_is_lead_independent(context: dict[str, Any]) -> bool:
    """True when the greeting text is the same whatever the lead's name is."""
    probes = [get_greeting_text({**context, "lead_name": probe}) for probe in _NAME_PROBES]
    return probes[0] == probes[1]


class GreetingCache:
    """Disk + memory cache of fixed greetings rendered at 8 kHz."""

    def __init__(self, cache_dir: Optional[Path] = None) -> None:
        self.cache_dir = cache_dir or GREETING_CACHE_DIR
        self._frames: dict[str, list[rtc.AudioFrame]] = {}
        self._rendering: dict[str, asyncio.Task[bool]] = {}

    @staticmethod
    def key(text: str, voice: str, pace: float, temperature: float) -> str:
        model = os.environ.get("TTS_MODEL", "bulbul:v3")
        raw = f"{model}|{voice}|{pace:.2f}|{temperature:.2f}|{PHONE_SAMPLE_RATE}|{text.strip()}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    def _path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.wav"

    def get_frames(self, text: str, voice: str, pace: float, temperature: float) -> Optional[list[rtc.AudioFrame]]:
        key = self.key(text, voice, pace, temperature)
        if key in self._frames:
            return self._frames[key]
        path = self._path(key)
        if not path.exists():
            return None
        try:
            wav_bytes = path.read_bytes()
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                if wf.getframerate() != PHONE_SAMPLE_RATE or wf.getnchannels() != 1 or wf.getsampwidth() != 2:
                    logger.warning("[TTSCache] ignoring greeting clip with unexpected format: %s", path.name)
                    return None
            frames = wav_to_audio_frames(wav_bytes, target_sample_rate=PHONE_SAMPLE_RATE)
        except Exception as e:
            logger.warning("[TTSCache] could not read greeting clip %s: %s", path.name, e)
            return None
        if frames:
            self._frames[key] = frames
        return frames or None

    def store(self, text: str, voice: str, pace: float, temperature: float, wav_bytes: bytes) -> None:
        key = self.key(text, voice, pace, temperature)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = self._path(key).with_suffix(".tmp")
        tmp.write_bytes(wav_bytes)
        tmp.replace(self._path(key))
        self._frames.pop(key, None)

    async def render(
        self, text: str, voice: str, pace: float, temperature: float, api_key: Optional[str] = None
    ) -> bool:
        """Renders one greeting with Sarvam (one TTS request) and stores it. Never raises."""
        key_str = _usable_api_key(api_key)
        if not key_str:
            return False
        model = os.environ.get("TTS_MODEL", "bulbul:v3")
        payload: dict[str, Any] = {
            "inputs": [text],
            "target_language_code": "te-IN",
            "speaker": voice,
            "pace": pace,
            "speech_sample_rate": PHONE_SAMPLE_RATE,
            "enable_preprocessing": False,
            "model": model,
        }
        if model in ("bulbul:v3", "bulbul:v3-beta"):
            payload["temperature"] = temperature
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    SARVAM_TTS_URL,
                    json=payload,
                    headers={"api-subscription-key": key_str, "Content-Type": "application/json"},
                )
            if resp.status_code != 200:
                logger.warning("[TTSCache] greeting render failed: HTTP %d", resp.status_code)
                return False
            audios = resp.json().get("audios", [])
            if not audios:
                return False
            self.store(text, voice, pace, temperature, base64.b64decode(audios[0]))
            logger.info("[TTSCache] greeting rendered and cached (%d chars, voice=%s)", len(text), voice)
            return True
        except Exception as e:
            logger.warning("[TTSCache] greeting render error: %s", e)
            return False

    def render_in_background(self, text: str, voice: str, pace: float, temperature: float) -> None:
        """Starts at most one render per greeting key; the task outlives the call that started it."""
        key = self.key(text, voice, pace, temperature)
        if key in self._rendering and not self._rendering[key].done():
            return
        task = asyncio.create_task(self.render(text, voice, pace, temperature), name=f"greeting_render_{key[:8]}")
        self._rendering[key] = task
        task.add_done_callback(lambda _t, k=key: self._rendering.pop(k, None))

    async def aclose(self) -> None:
        """Waits for in-flight renders (server shutdown)."""
        tasks = [t for t in self._rendering.values() if not t.done()]
        if tasks:
            await asyncio.wait(tasks, timeout=15.0)


async def iter_frames(frames: list[rtc.AudioFrame]) -> AsyncIterator[rtc.AudioFrame]:
    for frame in frames:
        yield frame


default_greeting_cache = GreetingCache()

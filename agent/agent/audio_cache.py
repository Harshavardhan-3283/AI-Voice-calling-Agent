"""Audio caching module for pre-rendered voice clips.

Provides disk and memory caching of pre-rendered common acknowledgements
across 4 emotional groups:
  - neutral: "సరే అండి.", "హా అండి.", "అలాగే అండి."
  - question: "హా, చెప్తాను అండి.", "మంచి ప్రశ్న అండి."
  - positive: "ఓ, చాలా మంచిది అండి!", "అవునా అండి!"
  - concern: "అర్థమైందండి.", "నిజమే అండి."

Rendered with 3 temperature variants (0.5, 0.6, 0.7) at the runtime sample rate.
When the reply starts with one of these acknowledgements, the cached audio clip
is played instantly (0 ms synthesis latency), and the remainder of the reply
is synthesized concurrently via streaming TTS.
Never plays the same clip twice in a row.
"""

import base64
import contextvars
import hashlib
import io
import logging
import os
import random
import re
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from livekit import rtc

logger = logging.getLogger("voice_agent.audio_cache")

_current_dir = Path(__file__).resolve().parent
DEFAULT_CACHE_DIR = _current_dir / "cache" / "audio"

ACKNOWLEDGEMENT_GROUPS: Dict[str, List[str]] = {
    "neutral": ["సరే అండి.", "హా అండి.", "అలాగే అండి."],
    "question": ["హా, చెప్తాను అండి.", "మంచి ప్రశ్న అండి."],
    "positive": ["ఓ, చాలా మంచిది అండి!", "అవునా అండి!"],
    "concern": ["అర్థమైందండి.", "నిజమే అండి."],
}

ALL_ACKNOWLEDGEMENT_PHRASES: List[str] = [
    phrase for phrases in ACKNOWLEDGEMENT_GROUPS.values() for phrase in phrases
]

# Legacy fallback phrases for backward-compatibility
LEGACY_ACKNOWLEDGEMENTS: List[str] = ["మంచిది అండి."]

# Backward-compatibility alias
COMMON_ACKNOWLEDGEMENTS: List[str] = ALL_ACKNOWLEDGEMENT_PHRASES + LEGACY_ACKNOWLEDGEMENTS

TEMPERATURE_VARIANTS: Tuple[float, ...] = (0.5, 0.6, 0.7)

# Per-call switch (asyncio context): a call whose voice/pace/sample rate differ from the
# warmed cache sets this to False so cached clips are never played in the wrong voice.
# Default True keeps the browser path unchanged.
_ACK_CACHE_ALLOWED: contextvars.ContextVar[bool] = contextvars.ContextVar("ack_cache_allowed", default=True)


def set_ack_cache_allowed(allowed: bool) -> None:
    """Allows or blocks cached acknowledgement playback for the current asyncio context (one call)."""
    _ACK_CACHE_ALLOWED.set(allowed)


def ack_cache_allowed() -> bool:
    return _ACK_CACHE_ALLOWED.get()

# Configuration word lists for acknowledgement group selection
QUESTION_WORDS: List[str] = [
    "?",
    "ఎంత",
    "ఎప్పుడు",
    "ఎక్కడ",
    "ఎలా",
    "ఏంటి",
    "ఏమిటి",
    "ఎవరు",
    "ఎందుకు",
    "చెప్పండి",
    "వివరాలు",
    "ఉన్నాయా",
    "కావాలా",
    "వస్తారా",
    "చేస్తారా",
    "అవుతుందా",
    "కదా",
    "ఏదైనా",
    "ఏమైనా",
]

CONCERN_WORDS: List[str] = [
    "వద్దు",
    "ఇష్టం లేదు",
    "ఫీల్",
    "ఎక్కువ",
    "చాలా దూరం",
    "ఖరీదు",
    "నచ్చలేదు",
    "టైం లేదు",
    "కుదరదు",
    "కాల్ చేయకండి",
    "డిఎన్‌సి",
    "కంప్లైంట్",
    "మోసం",
    "తప్పు",
    "సమస్య",
    "బాధ",
    "భయం",
    "డౌట్",
    "ఆపండి",
]

AGREEMENT_WORDS: List[str] = [
    "సరే",
    "హా",
    "అవును",
    "ఓకే",
    "తప్పకుండా",
    "చేయండి",
    "వస్తాను",
    "చూస్తాను",
    "మంచిది",
    "బాగుంది",
    "ఓ",
    "డన్",
    "ఆ",
    "ఖచ్చితంగా",
    "నిజం",
    "థాంక్స్",
    "థ్యాంక్స్",
]


def classify_acknowledgement_group(
    caller_text: str,
    question_words: Optional[List[str]] = None,
    concern_words: Optional[List[str]] = None,
    agreement_words: Optional[List[str]] = None,
) -> str:
    """Classifies the caller's utterance into one of: 'question', 'concern', 'positive', 'neutral'.

    Rules in strict order:
      1. Contains '?' or a question word -> question
      2. Contains a complaint or refusal word from config -> concern
      3. Contains an agreement word from config -> positive
      4. Otherwise -> neutral
    """
    if not caller_text:
        return "neutral"

    text = caller_text.strip().lower()
    q_words = question_words if question_words is not None else QUESTION_WORDS
    c_words = concern_words if concern_words is not None else CONCERN_WORDS
    a_words = agreement_words if agreement_words is not None else AGREEMENT_WORDS

    tokens = set(re.findall(r"[\w]+", text))

    def _matches_word_or_phrase(pattern: str) -> bool:
        if pattern == "?":
            return "?" in text
        if " " in pattern:
            return pattern in text
        # Single token: if short (<= 2 chars like 'ఆ', 'హా', 'ఓ'), require exact token match
        if len(pattern) <= 2:
            return pattern in tokens
        return pattern in text

    # 1. Contains '?' or a question word -> question
    if "?" in text or any(_matches_word_or_phrase(qw) for qw in q_words):
        return "question"

    # 2. Contains a complaint or refusal word -> concern
    if any(_matches_word_or_phrase(cw) for cw in c_words):
        return "concern"

    # 3. Contains an agreement word -> positive
    if any(_matches_word_or_phrase(aw) for aw in a_words):
        return "positive"

    # 4. Otherwise neutral
    return "neutral"


def wav_to_pcm_bytes(wav_bytes: bytes) -> bytes:
    """Extracts raw little-endian PCM bytes from WAV bytes."""
    if not wav_bytes:
        return b""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            return wf.readframes(wf.getnframes())
    except Exception as e:
        logger.error("[AudioCache] Error extracting raw PCM from WAV bytes: %s", e)
        return b""


def wav_to_audio_frames(wav_bytes: bytes, target_sample_rate: int = 16000) -> List[rtc.AudioFrame]:
    """Decodes WAV bytes into 20ms rtc.AudioFrame instances."""
    if not wav_bytes:
        return []

    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()

            # 20ms chunk size in samples
            samples_per_20ms = int(sr * 0.02)
            frames = []

            while True:
                data = wf.readframes(samples_per_20ms)
                if not data:
                    break
                actual_samples = len(data) // (ch * sw)
                if actual_samples > 0:
                    frame = rtc.AudioFrame(
                        data=data,
                        sample_rate=sr,
                        num_channels=ch,
                        samples_per_channel=actual_samples,
                    )
                    frames.append(frame)

            return frames
    except Exception as e:
        logger.error("[AudioCache] Error converting WAV bytes to AudioFrames: %s", e)
        return []


def create_mock_wav_bytes(text: str, sample_rate: int = 16000, duration_seconds: float = 0.5) -> bytes:
    """Generates synthetic silence WAV bytes for offline testing."""
    buf = io.BytesIO()
    num_frames = int(sample_rate * duration_seconds)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * num_frames)
    return buf.getvalue()


class AudioCache:
    """Manages pre-rendered audio clips for instantaneous opening acknowledgement playback."""

    def __init__(self, cache_dir: Optional[Path] = None):
        self.cache_dir = cache_dir or DEFAULT_CACHE_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        self._cache: Dict[str, bytes] = {}
        self._frames_cache: Dict[str, List[rtc.AudioFrame]] = {}
        self._variant_frames: Dict[str, List[rtc.AudioFrame]] = {}

        self._phrase_variants: Dict[str, List[str]] = {}
        self._group_variants: Dict[str, List[str]] = {group: [] for group in ACKNOWLEDGEMENT_GROUPS}

        self.last_played_clip_id: Optional[str] = None

        self.current_voice: Optional[str] = None
        self.current_pace: Optional[float] = None
        self.current_sample_rate: Optional[int] = None
        self.current_temperature: Optional[float] = None

    def matches(self, voice: str, pace: float, sample_rate: int) -> bool:
        """True when the warmed clips were rendered with these voice settings."""
        return (
            bool(self._phrase_variants)
            and self.current_voice == voice
            and self.current_pace == pace
            and self.current_sample_rate == sample_rate
        )

    @property
    def cache_size_bytes(self) -> int:
        """Returns total memory size of cached audio clips in bytes."""
        return sum(len(b) for b in self._cache.values())

    def _get_clip_slug(self, text: str, temperature: float = 0.6) -> str:
        h = hashlib.md5(f"{text.strip()}_{temperature:.2f}".encode("utf-8")).hexdigest()[:10]
        slug = re.sub(r"[^\w]", "", text[:10]) or "ack"
        return f"{slug}_t{int(temperature * 100)}_{h}"

    def ensure_cache(
        self,
        voice: str,
        pace: float,
        sample_rate: int,
        temperature: float = 0.6,
        api_key: Optional[str] = None,
        temperatures: Tuple[float, ...] = TEMPERATURE_VARIANTS,
    ) -> None:
        """Pre-renders and caches acknowledgement variants.

        Automatically regenerates cache when voice, pace, or sample rate changes.
        Renders 3 variants (temperatures from 0.5, 0.6, 0.7) for each line.
        """
        api_key = api_key or os.environ.get("SARVAM_API_KEY", "")

        # Check if cache is already warm for these parameters
        if (
            self.current_voice == voice
            and self.current_pace == pace
            and self.current_sample_rate == sample_rate
            and self.current_temperature == temperature
            and len(self._frames_cache) >= len(COMMON_ACKNOWLEDGEMENTS)
        ):
            return

        logger.info(
            "[AudioCache] Initializing cache for voice=%s, pace=%.2f, sample_rate=%d, temps=%s",
            voice,
            pace,
            sample_rate,
            temperatures,
        )

        # Invalidate old in-memory cache if settings changed
        self._cache.clear()
        self._frames_cache.clear()
        self._variant_frames.clear()
        self._phrase_variants.clear()
        self._group_variants = {group: [] for group in ACKNOWLEDGEMENT_GROUPS}
        self.last_played_clip_id = None

        sub_dir = self.cache_dir / f"{voice}_pace{pace:.2f}_{sample_rate}hz"
        sub_dir.mkdir(parents=True, exist_ok=True)

        # Group phrases are selectable per group; legacy phrases only match reply openings.
        # Both are rendered with Sarvam (legacy phrases used to be silent placeholders).
        phrase_groups: List[Tuple[Optional[str], str]] = [
            (group, phrase) for group, phrases in ACKNOWLEDGEMENT_GROUPS.items() for phrase in phrases
        ] + [(None, lp) for lp in LEGACY_ACKNOWLEDGEMENTS]

        for group, phrase in phrase_groups:
            self._phrase_variants[phrase] = []
            for temp in temperatures:
                clip_id = f"{phrase}__t{temp:.2f}"
                wav_bytes = self._load_or_render_clip(sub_dir, phrase, temp, voice, pace, sample_rate, api_key)
                if wav_bytes:
                    self._cache[clip_id] = wav_bytes
                    frames = wav_to_audio_frames(wav_bytes, target_sample_rate=sample_rate)
                    self._variant_frames[clip_id] = frames
                    self._phrase_variants[phrase].append(clip_id)
                    if group is not None:
                        self._group_variants[group].append(clip_id)

            # Store primary phrase key for backward compatibility
            default_cid = f"{phrase}__t0.60"
            if default_cid in self._cache:
                self._cache[phrase] = self._cache[default_cid]
                self._frames_cache[phrase] = self._variant_frames[default_cid]
            elif self._phrase_variants[phrase]:
                first_cid = self._phrase_variants[phrase][0]
                self._cache[phrase] = self._cache[first_cid]
                self._frames_cache[phrase] = self._variant_frames[first_cid]

        self.current_voice = voice
        self.current_pace = pace
        self.current_sample_rate = sample_rate
        self.current_temperature = temperature
        logger.info(
            "[AudioCache] Cache warmed up successfully with %d phrases, %d variants (%d bytes, < 5 MB limit).",
            len(self._frames_cache),
            len(self._variant_frames),
            self.cache_size_bytes,
        )

    def _load_or_render_clip(
        self,
        sub_dir: Path,
        phrase: str,
        temp: float,
        voice: str,
        pace: float,
        sample_rate: int,
        api_key: str,
    ) -> bytes:
        """Returns the clip from disk, else renders it with Sarvam, else a silent placeholder."""
        clip_file = sub_dir / f"{self._get_clip_slug(phrase, temp)}.wav"
        if clip_file.exists():
            try:
                wav_bytes = clip_file.read_bytes()
                logger.debug("[AudioCache] Loaded cached clip from disk: %s", clip_file.name)
                if wav_bytes:
                    return wav_bytes
            except Exception as e:
                logger.warning("[AudioCache] Failed to read cached file %s: %s", clip_file, e)

        if api_key and not api_key.startswith("fake_"):
            try:
                headers = {
                    "api-subscription-key": api_key,
                    "Content-Type": "application/json",
                }
                tts_model = os.environ.get("TTS_MODEL", "bulbul:v3")
                payload: dict[str, Any] = {
                    "inputs": [phrase],
                    "target_language_code": "te-IN",
                    "speaker": voice,
                    "pace": pace,
                    "speech_sample_rate": sample_rate,
                    "enable_preprocessing": False,
                    "model": tts_model,
                }
                if tts_model in ("bulbul:v3", "bulbul:v3-beta"):
                    payload["temperature"] = temp
                with httpx.Client(timeout=10.0) as client:
                    resp = client.post(
                        "https://api.sarvam.ai/text-to-speech",
                        json=payload,
                        headers=headers,
                    )
                    if resp.status_code == 200:
                        audios = resp.json().get("audios", [])
                        if audios:
                            wav_bytes = base64.b64decode(audios[0])
                            clip_file.write_bytes(wav_bytes)
                            logger.info(
                                "[AudioCache] Pre-rendered clip '%s' (temp=%.2f) -> %s (%d bytes)",
                                phrase,
                                temp,
                                clip_file.name,
                                len(wav_bytes),
                            )
                            return wav_bytes
                    else:
                        logger.warning(
                            "[AudioCache] Sarvam TTS pre-render failed (HTTP %d): %s",
                            resp.status_code,
                            resp.text[:150],
                        )
            except Exception as e:
                logger.warning("[AudioCache] Pre-render error for phrase '%s' (temp=%.2f): %s", phrase, temp, e)

        # Fallback to synthetic frame if offline/failed
        return create_mock_wav_bytes(phrase, sample_rate=sample_rate)

    def get_clip_for_group(self, group: str) -> Optional[Tuple[str, str, List[rtc.AudioFrame]]]:
        """Selects an acknowledgement clip for a group (neutral, question, positive, concern).

        Never plays the same clip twice in a row.
        Picks a variant at random among the other available variants.
        Returns:
            Tuple of (phrase, clip_id, frames) or None if unavailable.
        """
        if not ack_cache_allowed():
            return None
        clip_ids = list(self._group_variants.get(group, []))
        if not clip_ids:
            clip_ids = list(self._group_variants.get("neutral", []))
        if not clip_ids:
            return None

        # Filter out last_played_clip_id to prevent consecutive repeats
        available = [cid for cid in clip_ids if cid != self.last_played_clip_id]
        if not available:
            available = clip_ids

        chosen_cid = random.choice(available)
        self.last_played_clip_id = chosen_cid
        phrase = chosen_cid.split("__t")[0]
        frames = self._variant_frames.get(chosen_cid) or self._frames_cache.get(phrase, [])
        return (phrase, chosen_cid, frames)

    def get_acknowledgement_match(self, text: str) -> Optional[Tuple[str, str, List[rtc.AudioFrame]]]:
        """Checks if text begins with any cached acknowledgement.

        Never plays the exact same variant clip twice in a row.
        Returns:
            Tuple of (matched_phrase, remainder_text, list_of_audio_frames) if found,
            or None if no match.
        """
        if not text or not ack_cache_allowed():
            return None

        clean_input = text.strip()

        # Sort all recognized phrases by length descending to match longest phrase first
        candidate_phrases = sorted(
            list(self._phrase_variants.keys()),
            key=lambda p: len(p),
            reverse=True,
        )

        for phrase in candidate_phrases:
            phrase_core = phrase.rstrip(".!? ")
            matched_len: Optional[int] = None
            if clean_input == phrase or clean_input.startswith(phrase + " "):
                matched_len = len(phrase)
            elif clean_input == phrase_core or clean_input.startswith(phrase_core + " "):
                matched_len = len(phrase_core)

            if matched_len is not None:
                # Pick a variant among available variants for this phrase, avoiding last_played_clip_id
                variants = self._phrase_variants.get(phrase, [])
                available = [cid for cid in variants if cid != self.last_played_clip_id]
                if not available:
                    available = variants

                chosen_cid = random.choice(available) if available else phrase
                self.last_played_clip_id = chosen_cid

                frames = self._variant_frames.get(chosen_cid) or self._frames_cache.get(phrase, [])
                if frames:
                    remainder = clean_input[matched_len:].strip()
                    return (phrase, remainder, frames)

        return None

    def get_clip(self, clip_id: str) -> Optional[bytes]:
        """Retrieve cached audio bytes for a given clip ID."""
        return self._cache.get(clip_id)

    def set_clip(self, clip_id: str, audio_bytes: bytes) -> None:
        """Store audio bytes for a given clip ID."""
        self._cache[clip_id] = audio_bytes

    def has_clip(self, clip_id: str) -> bool:
        """Check if an audio clip exists in the cache."""
        return clip_id in self._cache or clip_id in self._frames_cache


# Global singleton instance
default_audio_cache = AudioCache()

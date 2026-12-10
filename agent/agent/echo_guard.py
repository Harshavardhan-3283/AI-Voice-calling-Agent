"""Echo guard and barge-in signal filtering for Telugu voice agent.

Protects against acoustic feedback / speaker echo where the agent's own voice
is picked up by the microphone and transcribed as caller speech.

Features:
- Maintains a rolling window of recent agent utterances (default 10 seconds).
- Configurable filler and politeness words list ignored during overlap calculation:
  (అండి, గారు, హా, హాఁ, ఆ, సరే, ఓకే, ok, అవును, కదా, ఏంటి, ఇంకా).
- Applies echo check only when caller has >= 4 content words OR speech started
  while agent was speaking or within 1.5s after agent stopped.
- Detects echo only when caller words appear IN ORDER as a run in the agent's
  recent speech (at least 3 consecutive words matching).
- Short answers given after the agent finished always pass.
- Filters empty, punctuation-only, or single filler turns (turn_ignored: empty).
- Requires stronger interruption signal while agent is speaking:
  at least 2 words AND 0.6s speech duration not matching recent agent words.
"""

import logging
import os
import string
import time
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger("voice_agent.echo_guard")

DEFAULT_ECHO_IGNORE_WORDS = {
    "అండి",
    "గారు",
    "హా",
    "హాఁ",
    "ఆ",
    "ఊ",
    "ఉం",
    "సరే",
    "ఓకే",
    "ok",
    "అవును",
    "కదా",
    "ఏంటి",
    "ఇంకా",
}

DEFAULT_SINGLE_FILLER_WORDS = {
    "ఆ",
    "ఊ",
    "ఉం",
    "హా",
    "హాఁ",
    "మ్",
    "హ్మ్",
    "uh",
    "um",
    "ah",
    "hmm",
}

NON_TELUGU_INDIC_BLOCKS = {
    "Devanagari": (0x0900, 0x097F),
    "Bengali": (0x0980, 0x09FF),
    "Gurmukhi": (0x0A00, 0x0A7F),
    "Gujarati": (0x0A80, 0x0AFF),
    "Odia": (0x0B00, 0x0B7F),
    "Tamil": (0x0B80, 0x0BFF),
    "Kannada": (0x0C80, 0x0CFF),
    "Malayalam": (0x0D00, 0x0D7F),
}


def get_non_telugu_indic_script(ch: str) -> Optional[str]:
    """Returns script name if ch is within non-Telugu Indic Unicode blocks, else None."""
    code = ord(ch)
    for script_name, (start, end) in NON_TELUGU_INDIC_BLOCKS.items():
        if start <= code <= end:
            return script_name
    return None


def keep_call_script(text: str, language: str = "te-IN") -> str:
    """Drop letters from another Indian script. A Telugu call was saving Tamil as the caller's words."""
    lang = (language or "te-IN").strip().lower()[:2]
    if lang == "en" or not text:
        return text
    kept: List[str] = []
    for ch in text:
        script = get_non_telugu_indic_script(ch)
        if script is None:
            kept.append(ch)
            continue
        if lang == "te":
            continue
        if lang == "hi" and script != "Devanagari":
            continue
        if lang == "ta" and script != "Tamil":
            continue
        if lang == "kn" and script != "Kannada":
            continue
        kept.append(ch)
    return "".join(kept).strip()


def detect_non_telugu_indic_scripts(text: str) -> List[str]:
    """Detects unique non-Telugu Indic scripts present in text, preserving encounter order."""
    if not text:
        return []
    scripts: List[str] = []
    seen: Set[str] = set()
    for ch in text:
        script = get_non_telugu_indic_script(ch)
        if script and script not in seen:
            seen.add(script)
            scripts.append(script)
    return scripts


def is_short_non_telugu_indic_filler(text: str) -> bool:
    """Checks if transcript has 3 or fewer characters and consists of non-Telugu Indic script."""
    clean = text.strip()
    if not clean or len(clean) > 3:
        return False
    # Must contain at least one non-Telugu Indic character
    has_non_telugu = any(get_non_telugu_indic_script(c) is not None for c in clean)
    if not has_non_telugu:
        return False
    # Every char must be non-Telugu Indic OR Indic combining mark/sign
    for c in clean:
        code = ord(c)
        if get_non_telugu_indic_script(c) is not None:
            continue
        # Telugu or general Indic combining marks/diacritics
        if 0x0C01 <= code <= 0x0C03 or 0x0C3E <= code <= 0x0C56:
            continue
        return False
    return True


def tokenize_words(text: str) -> List[str]:
    """Tokenizes Telugu and English text into normalized words preserving Unicode characters."""
    if not text:
        return []
    # Strip common punctuation while preserving Telugu script characters and accents
    puncts = set(string.punctuation + "–—’‘“”…।॥")
    cleaned = "".join(" " if c in puncts else c for c in text)
    return [w.strip().lower() for w in cleaned.split() if w.strip()]


def find_max_consecutive_run(caller_words: List[str], target_words: List[str]) -> int:
    """Finds the length of the longest contiguous in-order sub-array of caller_words present in target_words."""
    if not caller_words or not target_words:
        return 0
    m, n = len(caller_words), len(target_words)
    max_len = 0
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if caller_words[i - 1] == target_words[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
                if dp[i][j] > max_len:
                    max_len = dp[i][j]
            else:
                dp[i][j] = 0
    return max_len


class AgentSpeechRecord:
    def __init__(self, text: str, timestamp: float):
        self.text = text
        self.timestamp = timestamp
        self.words = tokenize_words(text)


class EchoGuard:
    """Detects and suppresses acoustic echo from agent speech output."""

    def __init__(
        self,
        window_seconds: Optional[float] = None,
        similarity_threshold: Optional[float] = None,
        min_interruption_words: Optional[int] = None,
        min_interruption_duration: Optional[float] = None,
        min_consecutive_words: Optional[int] = None,
        ignore_words: Optional[Set[str]] = None,
        single_filler_words: Optional[Set[str]] = None,
    ):
        self.window_seconds = (
            window_seconds if window_seconds is not None else float(os.environ.get("ECHO_WINDOW_SECONDS", "10.0"))
        )
        self.similarity_threshold = (
            similarity_threshold
            if similarity_threshold is not None
            else float(os.environ.get("ECHO_SIMILARITY_THRESHOLD", "0.6"))
        )
        self.min_interruption_words = (
            min_interruption_words
            if min_interruption_words is not None
            else int(os.environ.get("MIN_INTERRUPTION_WORDS", "2"))
        )
        self.min_interruption_duration = (
            min_interruption_duration
            if min_interruption_duration is not None
            else float(os.environ.get("MIN_INTERRUPTION_DURATION", "0.6"))
        )
        self.min_consecutive_words = (
            min_consecutive_words
            if min_consecutive_words is not None
            else int(os.environ.get("ECHO_MIN_CONSECUTIVE_WORDS", "3"))
        )

        # Configurable ignore words (filler/politeness words)
        if ignore_words is not None:
            self.ignore_words = set(ignore_words)
        else:
            env_ignore = os.environ.get("ECHO_IGNORE_WORDS")
            if env_ignore:
                self.ignore_words = {w.strip().lower() for w in env_ignore.split(",") if w.strip()}
            else:
                self.ignore_words = set(DEFAULT_ECHO_IGNORE_WORDS)

        # Configurable single filler words
        if single_filler_words is not None:
            self.single_filler_words = set(single_filler_words)
        else:
            env_fillers = os.environ.get("SINGLE_FILLER_WORDS")
            if env_fillers:
                self.single_filler_words = {w.strip().lower() for w in env_fillers.split(",") if w.strip()}
            else:
                self.single_filler_words = set(DEFAULT_SINGLE_FILLER_WORDS)

        self._history: List[AgentSpeechRecord] = []
        self.is_agent_speaking: bool = False
        self.last_agent_speech_stop_time: Optional[float] = None

    def on_agent_speech_started(self, timestamp: Optional[float] = None) -> None:
        """Mark that agent playback has started."""
        self.is_agent_speaking = True

    def on_agent_speech_stopped(self, timestamp: Optional[float] = None) -> None:
        """Mark that agent playback has stopped."""
        self.is_agent_speaking = False
        self.last_agent_speech_stop_time = timestamp if timestamp is not None else time.time()

    def record_agent_speech(self, text: str, timestamp: Optional[float] = None) -> None:
        """Records an agent utterance with timestamp into the rolling window."""
        clean = text.strip()
        if not clean:
            return
        ts = timestamp if timestamp is not None else time.time()
        self._history.append(AgentSpeechRecord(clean, ts))
        self._prune(ts)

    def _prune(self, current_time: float) -> None:
        """Removes records older than window_seconds."""
        cutoff = current_time - self.window_seconds
        self._history = [r for r in self._history if r.timestamp >= cutoff]

    def get_content_words(self, words: List[str]) -> List[str]:
        """Returns words excluding common filler/politeness words."""
        return [w for w in words if w not in self.ignore_words]

    def is_truly_empty(self, text: str) -> bool:
        """Returns True if text has no alphanumeric or Unicode words (empty or punctuation-only)."""
        return len(tokenize_words(text)) == 0

    def is_single_filler(self, text: str) -> Tuple[bool, str]:
        """Returns (True, filler_word) if text contains exactly one filler word or short non-Telugu Indic filler, else (False, "")."""
        words = tokenize_words(text)
        if len(words) == 1 and words[0] in self.single_filler_words:
            return True, words[0]
        clean = text.strip()
        if is_short_non_telugu_indic_filler(clean):
            return True, clean
        return False, ""

    def is_empty_or_single_filler(self, text: str, is_agent_speaking: Optional[bool] = None) -> Tuple[bool, str]:
        """Checks if a caller turn is empty or a single-filler backchannel.

        Rules:
        - Truly empty or punctuation-only transcripts are ALWAYS ignored.
        - While the agent is speaking: a single filler is a backchannel, so it is ignored.
        - After the agent has finished speaking: a single filler is an answer, so it is NOT ignored.
        """
        if self.is_truly_empty(text):
            return True, "empty_or_punctuation_only"

        is_filler, filler_word = self.is_single_filler(text)
        if not is_filler:
            return False, ""

        agent_speaking = self.is_agent_speaking if is_agent_speaking is None else is_agent_speaking
        if agent_speaking:
            return True, f"single_filler_backchannel_{filler_word}"

        # After agent finished speaking, single filler is a valid answer
        return False, ""

    def get_recent_agent_words(self, current_time: Optional[float] = None) -> Set[str]:
        """Returns set of all words spoken by the agent in the recent window."""
        ts = current_time if current_time is not None else time.time()
        self._prune(ts)
        words: Set[str] = set()
        for r in self._history:
            words.update(r.words)
        return words

    def get_recent_agent_text(self, current_time: Optional[float] = None) -> str:
        """Returns concatenated text spoken by the agent in the recent window."""
        ts = current_time if current_time is not None else time.time()
        self._prune(ts)
        return " ".join(r.text for r in self._history)

    def should_check_echo(
        self,
        caller_words: List[str],
        caller_speech_start_time: Optional[float] = None,
        is_agent_speaking: Optional[bool] = None,
        current_time: Optional[float] = None,
    ) -> Tuple[bool, str]:
        """Determines whether to apply the echo check according to timing and content word count.

        Rules:
        - Only apply echo check if caller transcript has >= 4 content words, OR
        - Speech started while agent was speaking, OR
        - Speech started within 1.5 seconds after agent stopped.
        - Short answers given after the agent finished must always pass.
        """
        content_words = self.get_content_words(caller_words)
        if len(content_words) >= 4:
            return True, "content_words_ge_4"

        now = current_time if current_time is not None else time.time()
        agent_speaking = self.is_agent_speaking if is_agent_speaking is None else is_agent_speaking
        if agent_speaking:
            return True, "started_while_agent_speaking"

        start_time = caller_speech_start_time if caller_speech_start_time is not None else now
        if self.last_agent_speech_stop_time is not None:
            time_since_stop = start_time - self.last_agent_speech_stop_time
            if 0 <= time_since_stop <= 1.5:
                return True, "started_within_1.5s_of_agent_stop"

        return False, "short_answer_after_agent_finished"

    def check_echo(
        self,
        caller_transcript: str,
        caller_speech_start_time: Optional[float] = None,
        is_agent_speaking: Optional[bool] = None,
        current_time: Optional[float] = None,
    ) -> Tuple[bool, float, Dict[str, Any]]:
        """Checks if the caller transcript is an acoustic echo of recent agent speech.

        Echo criteria:
        1. `should_check_echo` must be True (>= 4 content words, or speech during/within 1.5s of agent speech).
        2. Caller words must appear IN ORDER as a contiguous run of at least `min_consecutive_words`
           (default 3 words) in the agent's recent speech.
        3. Overlap ratio against recent agent speech must meet `similarity_threshold`.
        """
        caller_words = tokenize_words(caller_transcript)
        if not caller_words:
            return False, 0.0, {"reason": "empty_transcript", "is_echo": False}

        ts = current_time if current_time is not None else time.time()
        self._prune(ts)

        all_agent_words: List[str] = []
        for r in self._history:
            all_agent_words.extend(r.words)

        if not all_agent_words:
            return False, 0.0, {"reason": "no_recent_agent_speech", "is_echo": False}

        should_check, trigger_reason = self.should_check_echo(
            caller_words,
            caller_speech_start_time=caller_speech_start_time,
            is_agent_speaking=is_agent_speaking,
            current_time=ts,
        )
        if not should_check:
            return (
                False,
                0.0,
                {
                    "reason": trigger_reason,
                    "caller_words": caller_words,
                    "content_words": self.get_content_words(caller_words),
                    "is_echo": False,
                },
            )

        # Check consecutive in-order word run in recent agent speech
        max_consecutive_run = find_max_consecutive_run(caller_words, all_agent_words)

        # Content-word overlap (excluding ignore_words)
        content_caller_words = self.get_content_words(caller_words)
        content_agent_words = self.get_content_words(all_agent_words)
        matching_content = [w for w in content_caller_words if w in content_agent_words]

        if content_caller_words:
            overlap_ratio = len(matching_content) / float(len(content_caller_words))
        else:
            matching_all = [w for w in caller_words if w in all_agent_words]
            overlap_ratio = len(matching_all) / float(len(caller_words)) if caller_words else 0.0

        # Echo requires words to appear in order as a run of at least min_consecutive_words (default 3)
        has_consecutive_run = max_consecutive_run >= self.min_consecutive_words
        is_echo = bool(
            has_consecutive_run
            and (overlap_ratio >= self.similarity_threshold or max_consecutive_run >= len(caller_words))
        )

        details = {
            "trigger_reason": trigger_reason,
            "caller_words": caller_words,
            "content_words": content_caller_words,
            "max_consecutive_run": max_consecutive_run,
            "min_consecutive_words": self.min_consecutive_words,
            "overlap_ratio": round(overlap_ratio, 3),
            "threshold": self.similarity_threshold,
            "is_echo": is_echo,
        }
        return is_echo, overlap_ratio, details

    def is_valid_interruption(
        self,
        caller_transcript: str,
        speech_duration: float,
        is_agent_speaking: bool,
        caller_speech_start_time: Optional[float] = None,
        current_time: Optional[float] = None,
    ) -> Tuple[bool, str]:
        """Validates if caller speech should interrupt active agent speech."""
        caller_words = tokenize_words(caller_transcript)
        if not is_agent_speaking:
            is_echo, ratio, _ = self.check_echo(
                caller_transcript,
                caller_speech_start_time=caller_speech_start_time,
                is_agent_speaking=False,
                current_time=current_time,
            )
            if is_echo:
                return False, f"echo (overlap={ratio:.2f} >= {self.similarity_threshold})"
            return True, "valid_turn"

        if len(caller_words) < self.min_interruption_words:
            return False, f"insufficient_words ({len(caller_words)} < {self.min_interruption_words})"

        if speech_duration < self.min_interruption_duration:
            return False, f"insufficient_duration ({speech_duration:.2f}s < {self.min_interruption_duration:.2f}s)"

        is_echo, ratio, _ = self.check_echo(
            caller_transcript,
            caller_speech_start_time=caller_speech_start_time,
            is_agent_speaking=True,
            current_time=current_time,
        )
        if is_echo:
            return False, f"echo_overlap ({ratio:.2f} >= {self.similarity_threshold})"

        return True, "valid_interruption"

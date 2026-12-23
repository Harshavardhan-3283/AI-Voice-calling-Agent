"""Real-time Call State Machine, centrally configurable TimingConfig, and turn-ID fencing."""
from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger("voice_agent.lifecycle")


class CallState(str, Enum):
    CALL_CONNECTING = "CALL_CONNECTING"
    CALL_ANSWERED = "CALL_ANSWERED"
    AUDIO_INITIALIZING = "AUDIO_INITIALIZING"
    AGENT_GREETING = "AGENT_GREETING"
    LISTENING = "LISTENING"
    USER_SPEAKING = "USER_SPEAKING"
    USER_PAUSED = "USER_PAUSED"
    WAITING_FOR_USER = "WAITING_FOR_USER"
    STT_PROCESSING = "STT_PROCESSING"
    LLM_GENERATING = "LLM_GENERATING"
    RESPONSE_VALIDATING = "RESPONSE_VALIDATING"
    TTS_GENERATING = "TTS_GENERATING"
    AGENT_SPEAKING = "AGENT_SPEAKING"
    BARGE_IN_DETECTED = "BARGE_IN_DETECTED"
    INTERRUPTED = "INTERRUPTED"
    RECOVERING = "RECOVERING"
    HUMAN_TRANSFER_PENDING = "HUMAN_TRANSFER_PENDING"
    CALL_CLOSING = "CALL_CLOSING"
    CALL_COMPLETED = "CALL_COMPLETED"
    CALL_FAILED = "CALL_FAILED"


_TERMINAL_STATES = frozenset({CallState.CALL_COMPLETED, CallState.CALL_FAILED})

_SHORT_ACK_SET = frozenset({
    "hmm", "hm", "uh", "um", "ah", "okay", "ok", "yes", "yeah", "yep", "right",
    "sure", "alright", "uh-huh", "mm-hmm",
    "అవును", "సరే", "ఓకే", "హా", "హాఁ", "మ్", "హ్మ్", "ఆ", "ఊ", "ఉం", "అండి",
    "हाँ", "जी", "ठीक है", "अच्छा", "हम", "हूँ",
})

_GENUINE_INTERRUPTION_RE = re.compile(
    r"[?？]|\b(?:wait|hold\s+on|stop|listen|price|cost|how\s+much|what|why|when|where|which|"
    r"actually|instead|no|mobile|web|android|ios|transfer|human|english|hindi|telugu)\b|"
    r"ఎంత|ఏంటి|కాదు|ఒక్క\s*నిమిషం|ఆగండి|చెప్పండి|रुको|कितना|क्या|नहीं",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TimingConfig:
    """Separate telephony timing budgets (Section 33) configurable via environment."""

    greeting_stabilization_s: float = 0.5
    post_greeting_silence_1_s: float = 5.0
    post_greeting_silence_2_s: float = 5.0
    post_greeting_silence_final_s: float = 5.0
    mid_call_silence_1_s: float = 4.5
    mid_call_silence_2_s: float = 6.0
    customer_hold_timeout_s: float = 25.0
    barge_in_detection_ms: int = 200
    tts_cancel_target_ms: int = 150
    short_hesitation_ms: int = 400
    normal_end_of_turn_ms: int = 750
    long_sentence_pause_ms: int = 1250
    normal_response_start_ms: int = 1200

    @classmethod
    def from_env(cls) -> "TimingConfig":
        def _flt(name: str, default: float) -> float:
            raw = (os.environ.get(name) or "").strip()
            if not raw:
                return default
            try:
                return float(raw)
            except ValueError:
                return default

        def _int(name: str, default: int) -> int:
            raw = (os.environ.get(name) or "").strip()
            if not raw:
                return default
            try:
                return int(raw)
            except ValueError:
                return default

        return cls(
            greeting_stabilization_s=_flt("GREETING_STABILIZATION_SECONDS", 0.5),
            post_greeting_silence_1_s=_flt("POST_GREETING_SILENCE_FIRST_SECONDS", 5.0),
            post_greeting_silence_2_s=_flt("POST_GREETING_SILENCE_SECOND_SECONDS", 5.0),
            post_greeting_silence_final_s=_flt("POST_GREETING_SILENCE_FINAL_SECONDS", 5.0),
            mid_call_silence_1_s=_flt("MID_CALL_SILENCE_FIRST_SECONDS", 4.5),
            mid_call_silence_2_s=_flt("MID_CALL_SILENCE_SECOND_SECONDS", 6.0),
            customer_hold_timeout_s=_flt("CUSTOMER_HOLD_TIMEOUT_SECONDS", 25.0),
            barge_in_detection_ms=_int("BARGE_IN_DETECTION_MS", 200),
            tts_cancel_target_ms=_int("TTS_CANCEL_TARGET_MS", 150),
            short_hesitation_ms=_int("SHORT_HESITATION_MS", 400),
            normal_end_of_turn_ms=_int("NORMAL_EOT_MS", 750),
            long_sentence_pause_ms=_int("LONG_PAUSE_MS", 1250),
            normal_response_start_ms=_int("NORMAL_RESPONSE_START_MS", 1200),
        )


def classify_interruption_utterance(text: str) -> str:
    """Classify caller speech heard during agent speech: 'acknowledgement' or 'interruption'."""
    clean = re.sub(r"[\s.,!?;:\"'`~()]+", " ", (text or "").strip().lower()).strip()
    if not clean:
        return "acknowledgement"
    if _GENUINE_INTERRUPTION_RE.search(clean):
        return "interruption"
    tokens = clean.split()
    if len(tokens) <= 2 and all(t in _SHORT_ACK_SET for t in tokens):
        return "acknowledgement"
    if len(tokens) >= 2:
        return "interruption"
    return "acknowledgement" if clean in _SHORT_ACK_SET else "interruption"


@dataclass
class CallStateMachine:
    """Explicit real-time lifecycle state machine with monotonic turn-ID fencing."""

    call_id: str
    timing: TimingConfig = field(default_factory=TimingConfig.from_env)
    state: CallState = CallState.CALL_CONNECTING
    active_turn_id: int = 0
    _turn_counter: int = 0
    greeting_triggered: bool = False
    greeting_completed: bool = False
    caller_spoke_before_greeting: bool = False
    customer_hold_active: bool = False
    pending_utterance_parts: List[str] = field(default_factory=list)
    history: List[Tuple[float, CallState, str]] = field(default_factory=list)
    stage_timestamps: Dict[str, float] = field(default_factory=dict)

    def transition(self, new_state: CallState, reason: str = "") -> bool:
        """Transition state safely unless already terminal."""
        if self.state in _TERMINAL_STATES and new_state != self.state:
            logger.debug(
                "[CallState] Ignoring transition %s -> %s (terminal state reached)",
                self.state.value,
                new_state.value,
            )
            return False
        if self.state == new_state:
            return True
        prev = self.state
        self.state = new_state
        now = time.monotonic()
        self.history.append((now, new_state, reason))
        self.stage_timestamps[new_state.value] = now
        logger.debug("[CallState] call=%s %s -> %s (%s)", self.call_id, prev.value, new_state.value, reason)
        return True

    def try_claim_greeting(self) -> bool:
        """Ensure duplicate answer/start events never play duplicate greetings."""
        if self.greeting_triggered or self.state in _TERMINAL_STATES:
            return False
        self.greeting_triggered = True
        self.transition(CallState.AGENT_GREETING, "greeting_claimed")
        return True

    def begin_turn(self) -> int:
        """Issue a new monotonic turn ID and invalidate any prior in-flight turn."""
        self._turn_counter += 1
        self.active_turn_id = self._turn_counter
        return self.active_turn_id

    def invalidate_turn(self, reason: str = "interrupted") -> int:
        """Bump turn counter so stale LLM/TTS chunks from earlier turn IDs are dropped."""
        self._turn_counter += 1
        self.active_turn_id = self._turn_counter
        if self.state in (CallState.AGENT_SPEAKING, CallState.LLM_GENERATING, CallState.TTS_GENERATING, CallState.RESPONSE_VALIDATING):
            self.transition(CallState.BARGE_IN_DETECTED, reason)
            self.transition(CallState.INTERRUPTED, reason)
        return self.active_turn_id

    def is_turn_current(self, turn_id: int) -> bool:
        return turn_id == self.active_turn_id and self.state not in _TERMINAL_STATES

    def append_utterance_and_merge_if_generating(self, utterance: str) -> str:
        """Combine related utterances when caller adds speech while previous turn was still generating."""
        clean = (utterance or "").strip()
        if not clean:
            return ""
        if self.state in (CallState.LLM_GENERATING, CallState.RESPONSE_VALIDATING, CallState.STT_PROCESSING):
            self.invalidate_turn("superseded_by_followup_speech")
            if self.pending_utterance_parts:
                combined = " ".join(self.pending_utterance_parts + [clean]).strip()
                self.pending_utterance_parts = [combined]
                return combined
        self.pending_utterance_parts = [clean]
        return clean

    def clear_pending_utterances(self) -> None:
        self.pending_utterance_parts.clear()

    def enter_customer_hold(self) -> None:
        self.customer_hold_active = True
        self.transition(CallState.WAITING_FOR_USER, "customer_requested_wait")

    def exit_customer_hold(self) -> None:
        self.customer_hold_active = False
        self.transition(CallState.LISTENING, "customer_resumed_from_hold")

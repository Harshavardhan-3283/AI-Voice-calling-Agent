"""Call safety and watchdog timers for silence detection and maximum call duration.

Safety Rules:
1. Silence: If the caller says nothing for 8 seconds, ask once "హలో అండి, వినిపిస్తుందా?".
   After two silent prompts without caller response, end the call politely with outcome "no_response".
2. Hard limit: End the call politely after MAX_CALL_SECONDS (default 360 seconds).
"""

import asyncio
import logging
import os
import time
from typing import Awaitable, Callable, Optional

try:
    from agent.call_lifecycle import TimingConfig
    from agent.spoken_lines import SILENCE_CHECK_INSTRUCTION, SILENCE_GOODBYE_INSTRUCTION, TIME_UP_INSTRUCTION
except ImportError:
    from call_lifecycle import TimingConfig
    from spoken_lines import SILENCE_CHECK_INSTRUCTION, SILENCE_GOODBYE_INSTRUCTION, TIME_UP_INSTRUCTION

logger = logging.getLogger("voice_agent.safety")

SILENCE_TIMEOUT_SECONDS = float(os.environ.get("SILENCE_TIMEOUT_SECONDS", "8.0"))
# Instructions, not sentences: say_fnc asks the LLM to say it in the call's language (no fixed lines)
SILENCE_PROMPT_TEXT = SILENCE_CHECK_INSTRUCTION
SILENCE_FAREWELL_TEXT = SILENCE_GOODBYE_INSTRUCTION
MAX_CALL_FAREWELL_TEXT = TIME_UP_INSTRUCTION

VOICEMAIL_PATTERNS = [
    # English IVR / Voicemail / Answering machine
    "beep",
    "record your message",
    "leave a message",
    "tone",
    "after the tone",
    "at the tone",
    "voicemail",
    "voice mail",
    "answering machine",
    "not available",
    "subscriber is busy",
    "switched off",
    "out of coverage",
    "number you are trying to reach",
    "cannot take your call",
    "call waiting",
    "is currently unavailable",
    "please leave your name",
    # Telugu IVR / Telecom operator announcements
    "దయచేసి బీప్ తర్వాత",
    "సందేశం ఇవ్వండి",
    "పరిధిలో లేరు",
    "స్విచ్ ఆఫ్",
    "బిజీగా ఉన్నారు",
    "వేరే కాల్ లో ఉన్నారు",
    "కాల్ వెయిటింగ్",
    "అందుబాటులో లేరు",
    "సరైన సమాధానం లేదు",
    "పరిధి వెలుపల",
]

CARRIER_HOLD_PATTERNS = [
    "please hold",
    "stay on the line",
    "hold-లో",
    "line-లో వేచి",
    "మీరు మాట్లాడే వ్యక్తి",
    "please wait",
    "దయచేసి line",
]


def is_carrier_hold(text: str) -> bool:
    """A network hold announcement, not the person on the phone."""
    if not text:
        return False
    lower = text.lower()
    return any(p in lower for p in CARRIER_HOLD_PATTERNS)


def is_voicemail_or_machine(text: str) -> bool:
    """Returns True if the transcript strongly indicates an IVR, answering machine, or voicemail greeting/beep."""
    if not text:
        return False
    lower = text.lower().strip()
    return any(p in lower for p in VOICEMAIL_PATTERNS)


class CallSafetyManager:
    """Manages silence prompts, voicemail detection, and maximum call duration enforcement."""

    def __init__(
        self,
        call_id: str,
        say_fnc: Callable[[str], Awaitable[None]],
        end_call_fnc: Callable[[str], Awaitable[None]],
        silence_timeout: float = SILENCE_TIMEOUT_SECONDS,
        max_call_seconds: Optional[float] = None,
        time_fn: Optional[Callable[[], float]] = None,
        check_interval: float = 0.1,
        timing_config: Optional[TimingConfig] = None,
    ):
        self.call_id = call_id
        self.say_fnc = say_fnc
        self.end_call_fnc = end_call_fnc
        self.silence_timeout = silence_timeout
        self.timing_config = timing_config
        self.max_call_seconds = max_call_seconds or float(os.environ.get("MAX_CALL_SECONDS", "360"))
        self._time_fn = time_fn or time.monotonic
        self.check_interval = min(check_interval, self.silence_timeout / 4.0 if self.silence_timeout > 0 else 0.05, 0.05)

        self.silence_prompts_count = 0
        self.caller_engaged = False
        self.customer_hold_active = False
        self._silence_task: Optional[asyncio.Task] = None
        self._max_duration_task: Optional[asyncio.Task] = None
        self._is_active = False
        self.is_agent_speaking = False
        self.is_caller_speaking = False
        self.is_turn_processing = False
        self._silence_start_time: Optional[float] = None

    def active_silence_threshold(self) -> float:
        """Select separate silence timeout for hold, post-greeting, or mid-conversation phase."""
        tc = self.timing_config
        if tc is None:
            return self.silence_timeout
        if self.customer_hold_active:
            return tc.customer_hold_timeout_s
        if not self.caller_engaged:
            if self.silence_prompts_count == 0:
                return tc.post_greeting_silence_1_s
            if self.silence_prompts_count == 1:
                return tc.post_greeting_silence_2_s
            return tc.post_greeting_silence_final_s
        if self.silence_prompts_count == 0:
            return tc.mid_call_silence_1_s
        return tc.mid_call_silence_2_s

    def enter_customer_hold(self) -> None:
        """Switch silence threshold to extended customer-requested wait (20-30s)."""
        self.customer_hold_active = True
        self.silence_prompts_count = 1  # Give one polite check after wait timeout
        self._check_silence_state()

    def exit_customer_hold(self) -> None:
        self.customer_hold_active = False
        self.silence_prompts_count = 0
        self._check_silence_state()

    def start(self) -> None:
        """Start watchdog timers."""
        self._is_active = True
        self._max_duration_task = asyncio.create_task(self._max_duration_watchdog())
        self.reset_silence_counter()
        if self._silence_task is None or self._silence_task.done():
            self._silence_task = asyncio.create_task(self._silence_watchdog())

    def stop(self) -> None:
        """Cancel watchdog timers upon call completion."""
        self._is_active = False
        if self._silence_task and not self._silence_task.done():
            self._silence_task.cancel()
        if self._max_duration_task and not self._max_duration_task.done():
            self._max_duration_task.cancel()

    def _check_silence_state(self) -> None:
        """Updates silence start time based on current speaking and processing states."""
        if not self.is_agent_speaking and not self.is_caller_speaking and not self.is_turn_processing:
            self._silence_start_time = self._time_fn()
        else:
            self._silence_start_time = None

    def reset_silence_counter(self) -> None:
        """Resets the silence start timer."""
        self._check_silence_state()

    def on_agent_speech_started(self) -> None:
        """Pauses/cancels the silence countdown while the agent is actively speaking."""
        self.is_agent_speaking = True
        self._check_silence_state()

    def on_agent_speech_finished(self) -> None:
        """Resets silence timer after the agent finishes speaking."""
        self.is_agent_speaking = False
        self._check_silence_state()

    def on_caller_speech_started(self) -> None:
        """Called when caller begins speaking (VAD speech start)."""
        self.is_caller_speaking = True
        self.caller_engaged = True
        self.customer_hold_active = False
        self.silence_prompts_count = 0
        self._check_silence_state()

    def on_caller_speech_ended(self) -> None:
        """Called when caller finishes speaking (VAD speech end)."""
        self.is_caller_speaking = False
        self._check_silence_state()

    def on_caller_speech(self) -> None:
        """Legacy helper called whenever VAD detects caller speech or a transcript is received."""
        self.silence_prompts_count = 0
        self._check_silence_state()

    def on_transcript_received(self) -> None:
        """Called when a transcript arrives."""
        self.caller_engaged = True
        self.customer_hold_active = False
        self.silence_prompts_count = 0
        self._check_silence_state()

    def on_turn_processing_started(self) -> None:
        """Called when turn processing starts (STT final, LLM, or voice generation)."""
        self.is_turn_processing = True
        self._check_silence_state()

    def on_turn_processing_finished(self) -> None:
        """Called when turn processing completes."""
        self.is_turn_processing = False
        self._check_silence_state()

    async def _silence_watchdog(self) -> None:
        """Watches for true silence: starts counting only when agent is not speaking,
        no turn is being processed, and caller is silent. Checks at most every 100 ms."""
        try:
            while self._is_active:
                await asyncio.sleep(self.check_interval)
                if not self._is_active:
                    break

                is_silent = (
                    not self.is_agent_speaking
                    and not self.is_caller_speaking
                    and not self.is_turn_processing
                )

                now = self._time_fn()
                if not is_silent:
                    self._silence_start_time = None
                    continue

                if self._silence_start_time is None:
                    self._silence_start_time = now
                    continue

                elapsed = now - self._silence_start_time
                threshold = self.active_silence_threshold()
                if elapsed >= threshold:
                    self._silence_start_time = None
                    was_hold = self.customer_hold_active
                    self.customer_hold_active = False

                    if self.silence_prompts_count < 2:
                        self.silence_prompts_count += 1
                        logger.info(
                            "[Silence Watchdog] Caller silent for %.1fs (prompt %d/2, hold=%s); prompting",
                            threshold,
                            self.silence_prompts_count,
                            was_hold,
                        )
                        await self.say_fnc(SILENCE_PROMPT_TEXT)
                    else:
                        logger.info(
                            "[Silence Watchdog] Caller silent after 2 prompts; terminating call as 'no_response'"
                        )
                        self._is_active = False
                        await self.say_fnc(SILENCE_FAREWELL_TEXT)
                        await self.end_call_fnc("no_response")
                        break
        except asyncio.CancelledError:
            pass

    async def _max_duration_watchdog(self) -> None:
        """Enforces absolute maximum duration for the call."""
        try:
            await asyncio.sleep(self.max_call_seconds)
            if not self._is_active:
                return
            logger.info("[Safety] Maximum call duration (%ds) reached. Ending call.", self.max_call_seconds)
            self._is_active = False
            await self.say_fnc(MAX_CALL_FAREWELL_TEXT)
            await self.end_call_fnc("max_duration_reached")
        except asyncio.CancelledError:
            pass

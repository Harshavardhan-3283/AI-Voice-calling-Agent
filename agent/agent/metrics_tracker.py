"""Metrics and turn latency tracker for voice calls.

Tracks per-turn latency breakdown rebuilt from LiveKit's metrics:
- eou: EOUMetrics.end_of_utterance_delay
- stt: EOUMetrics.transcription_delay
- llm_ttft: LLMMetrics.ttft
- tts_ttfb: TTSMetrics.ttfb
- total: measured from end of caller speech to first agent audio frame
- tool: whether a tool was called in the turn

Also tracks interruptions (whether agent stopped within 300ms) and
computes total call usage and financial cost based on configured Sarvam rates.
"""

import ast
import asyncio
import logging
import math
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .api_client import ApiClient

logger = logging.getLogger("voice_agent.metrics")


def clean_plain_text(content: Any) -> str:
    """Ensures agent_text is plain text, never a stringified Python list or raw list."""
    if content is None:
        return ""
    if isinstance(content, list):
        return " ".join(clean_plain_text(c) for c in content if c).strip()
    s = str(content).strip()
    if (s.startswith("['") and s.endswith("']")) or (s.startswith('["') and s.endswith('"]')):
        try:
            parsed = ast.literal_eval(s)
            if isinstance(parsed, list):
                return " ".join(str(p).strip() for p in parsed if p).strip()
        except Exception:
            pass
        return s[2:-2].strip()
    return s


@dataclass
class TurnTiming:
    speech_id: Optional[str] = None
    eou_delay_ms: int = 0
    stt_delay_ms: int = 0
    llm_ttft_ms: int = 0
    tts_ttfb_ms: int = 0
    total_ms: int = 0
    time_to_first_audio_ms: int = 0
    first_tts_chunk_text: str = ""
    had_tool_call: bool = False
    caller_text: str = ""
    agent_text: str = ""
    t_caller_speech_end: Optional[float] = None
    t_first_agent_audio: Optional[float] = None
    t_llm_first_sentence_ready: Optional[float] = None
    t_cached_frame_pushed: Optional[float] = None
    t_playout_started: Optional[float] = None
    instant_ack_played: Optional[str] = None
    llm_prompt_tokens: int = 0
    llm_cached_tokens: int = 0
    llm_completion_tokens: int = 0


class TurnMetricsTracker:
    """Manages turn-level telemetry, cost calculations, and audit logging."""

    def __init__(
        self,
        call_id: str,
        api_client: ApiClient,
        stt_info: Optional[str] = None,
        llm_model: Optional[str] = None,
        tts_voice: Optional[str] = None,
        tts_pace: Optional[float] = None,
        is_telephony: bool = False,
    ):
        self.call_id = call_id
        self.api_client = api_client
        self.stt_info = stt_info or "sarvam:saaras:fast:te-IN"
        self.llm_model = llm_model or os.environ.get("LLM_MODEL", "sarvam-105b-conversations")
        self.tts_voice = tts_voice or os.environ.get("TTS_VOICE", "kavitha_te_conversation")
        self.tts_pace = tts_pace if tts_pace is not None else float(os.environ.get("TTS_PACE", "1.0"))
        self.is_telephony = is_telephony
        self.start_time = time.time()

        # Cumulative usage tracking
        self.stt_audio_seconds: float = 0.0
        self.llm_input_tokens: int = 0
        self.llm_cached_tokens: int = 0
        self.llm_output_tokens: int = 0
        self.tts_characters: int = 0
        self.chars_saved_by_cache: int = 0

        # Transcript history
        self.transcript: List[Dict[str, str]] = []

        # Current in-flight turn timings
        self.active_speech_id: Optional[str] = None
        self.turn_timings: Dict[str, TurnTiming] = {}
        self.current_user_text: str = ""
        self.current_agent_text: str = ""
        self.current_first_tts_chunk: str = ""
        self.had_tool_call_in_turn: bool = False
        self._pending_tasks: set[asyncio.Task[Any]] = set()

        # Legacy timestamps (epoch seconds fallback)
        self.t_user_speech_start: Optional[float] = None
        self.t_eou: Optional[float] = None
        self.t_stt_final: Optional[float] = None
        self.t_llm_first: Optional[float] = None
        self.t_tts_audio_first: Optional[float] = None

        self.t_first_sentence_ready: Optional[float] = None
        self.t_cached_frame_pushed: Optional[float] = None
        self.t_playout_started: Optional[float] = None
        self.active_instant_ack: Optional[str] = None
        self.agent_speaking_at_caller_start: bool = False

        # Interruption tracking
        self.t_interruption_start: Optional[float] = None
        self.is_interruption_suppressed: bool = False
        self.turn_count: int = 0
        self.is_finalized: bool = False

    @property
    def first_chunk_text(self) -> str:
        """Text of the first TTS chunk in the current turn."""
        return self.current_first_tts_chunk

    def reset_turn_timestamps(self) -> None:
        """Reset all per-turn timestamps at the start of a turn to prevent stale leakage."""
        self.t_first_sentence_ready = None
        self.t_cached_frame_pushed = None
        self.t_playout_started = None
        self.active_instant_ack = None
        self.t_user_speech_start = None
        self.t_eou = None
        self.t_stt_final = None
        self.t_llm_first = None
        self.t_tts_audio_first = None
        self.agent_speaking_at_caller_start = False

    def on_user_speech_started(self, agent_speaking: bool = False) -> None:
        """Mark timestamp when user started speaking and whether agent was speaking then."""
        self.reset_turn_timestamps()
        self.t_user_speech_start = time.time()
        self.agent_speaking_at_caller_start = agent_speaking
        self.is_interruption_suppressed = False

    def on_user_speech_ended(self) -> None:
        """Mark timestamp when user stopped speaking (VAD / EOU)."""
        self.t_eou = time.time()

    def on_agent_speaking_started(self) -> None:
        """Record timestamp when LiveKit agent state actually transitions to 'speaking' (playout start)."""
        now = time.time()
        self.t_playout_started = now
        speech_id = self.active_speech_id or "default"
        timing = self.turn_timings.setdefault(speech_id, TurnTiming(speech_id=speech_id))
        timing.t_playout_started = now
        if timing.t_first_agent_audio is None:
            timing.t_first_agent_audio = now
        if self.t_tts_audio_first is None:
            self.t_tts_audio_first = now

    def on_instant_ack_played(self, ack_phrase: str) -> None:
        """Record instant acknowledgement played upon turn commitment."""
        now = time.time()
        self.active_instant_ack = ack_phrase
        speech_id = self.active_speech_id or "default"
        timing = self.turn_timings.setdefault(speech_id, TurnTiming(speech_id=speech_id))
        timing.instant_ack_played = ack_phrase
        if timing.t_first_agent_audio is None:
            timing.t_first_agent_audio = now
        if self.t_tts_audio_first is None:
            self.t_tts_audio_first = now

    def on_llm_first_sentence_ready(self) -> None:
        """Record timestamp when the LLM first complete sentence becomes ready in tts_node."""
        now = time.time()
        self.t_first_sentence_ready = now
        speech_id = self.active_speech_id or "default"
        timing = self.turn_timings.setdefault(speech_id, TurnTiming(speech_id=speech_id))
        timing.t_llm_first_sentence_ready = now

    def on_cached_frame_pushed(self) -> None:
        """Record timestamp when the first audio frame of a cached acknowledgement is pushed."""
        now = time.time()
        self.t_cached_frame_pushed = now
        speech_id = self.active_speech_id or "default"
        timing = self.turn_timings.setdefault(speech_id, TurnTiming(speech_id=speech_id))
        timing.t_cached_frame_pushed = now
        if timing.t_first_agent_audio is None:
            timing.t_first_agent_audio = now

    def get_current_user_speech_duration(self) -> float:
        """Returns the duration of the current caller utterance in seconds."""
        now = time.time()
        if self.t_eou and self.t_user_speech_start:
            return max(0.0, self.t_eou - self.t_user_speech_start)
        if self.t_user_speech_start:
            return max(0.0, now - self.t_user_speech_start)
        return 0.6  # Default fallback if start time wasn't captured

    def cancel_interruption(self) -> None:
        """Cancels and discards any pending or in-flight interruption (e.g. when turn is echo)."""
        self.t_interruption_start = None
        self.is_interruption_suppressed = True
        if self.transcript and self.transcript[-1].get("role") == "user":
            self.transcript.pop()
        self.current_user_text = ""
        self.t_eou = None
        self.t_stt_final = None

    def log_ignored_turn(
        self,
        caller_text: str,
        reason: str,
        agent_speaking: Optional[bool] = None,
        speech_duration: Optional[float] = None,
        word_count: Optional[int] = None,
    ) -> None:
        """Logs an ignored turn in the required format and cleans up false user state."""
        self.turn_count += 1
        clean = clean_plain_text(caller_text)
        print(f'[turn {self.turn_count}] heard: "{clean}" | ignored({reason}) | total latency 0ms', flush=True)
        if agent_speaking is not None or speech_duration is not None or word_count is not None:
            logger.info(
                '[turn %d] heard: "%s" | ignored(%s) (agent_speaking=%s, duration=%.2fs, words=%d) | total latency 0ms',
                self.turn_count,
                clean,
                reason,
                agent_speaking if agent_speaking is not None else False,
                speech_duration if speech_duration is not None else 0.0,
                word_count if word_count is not None else len(clean.split()),
            )
        else:
            logger.info('[turn %d] heard: "%s" | ignored(%s) | total latency 0ms', self.turn_count, clean, reason)
        self.cancel_interruption()

    def on_live_tts(self, text: str) -> None:
        """Count characters actually sent to Sarvam live streaming TTS API."""
        clean = clean_plain_text(text)
        if clean:
            self.tts_characters += len(clean)

    def on_cached_tts(self, text: str) -> None:
        """Count characters served from pre-rendered cache (cost 0, saved characters)."""
        clean = clean_plain_text(text)
        if clean:
            self.chars_saved_by_cache += len(clean)

    def record_initial_greeting(self, greeting_text: str) -> None:
        """Records initial greeting utterance in transcript."""
        clean = clean_plain_text(greeting_text)
        if clean:
            self.current_agent_text = clean
            if (
                not self.transcript
                or self.transcript[-1].get("text") != clean
                or self.transcript[-1].get("role") != "agent"
            ):
                self.transcript.append({"role": "agent", "text": clean})

    def get_last_agent_text(self) -> str:
        """Returns the most recent agent text spoken in the conversation."""
        for item in reversed(self.transcript):
            if item.get("role") == "agent":
                return item.get("text", "")
        return self.current_agent_text or ""

    def on_stt_final_transcript(self, text: str) -> None:
        """User speech transcription completed."""
        self.t_stt_final = time.time()
        clean = clean_plain_text(text)
        if clean:
            self.current_user_text = clean

    def on_eou_metrics(self, m: Any) -> None:
        """Process LiveKit EOUMetrics: end_of_utterance_delay and transcription_delay."""
        speech_id = getattr(m, "speech_id", None) or self.active_speech_id or "default"
        self.active_speech_id = speech_id
        timing = self.turn_timings.setdefault(speech_id, TurnTiming(speech_id=speech_id))

        eou_sec = getattr(m, "end_of_utterance_delay", 0.0) or 0.0
        stt_sec = getattr(m, "transcription_delay", 0.0) or 0.0
        ts = getattr(m, "timestamp", time.time())

        timing.eou_delay_ms = max(0, round(eou_sec * 1000))
        timing.stt_delay_ms = max(0, round(stt_sec * 1000))
        timing.t_caller_speech_end = ts - eou_sec
        self.t_eou = timing.t_caller_speech_end

    def on_llm_metrics(self, m: Any) -> None:
        """Process LiveKit LLMMetrics: ttft and token counts (prompt, cached, completion)."""
        speech_id = getattr(m, "speech_id", None) or self.active_speech_id or "default"
        timing = self.turn_timings.setdefault(speech_id, TurnTiming(speech_id=speech_id))

        ttft_sec = getattr(m, "ttft", 0.0) or 0.0
        timing.llm_ttft_ms = max(0, round(ttft_sec * 1000))

        prompt_tokens = getattr(m, "prompt_tokens", 0) or 0
        completion_tokens = getattr(m, "completion_tokens", 0) or 0
        prompt_cached_tokens = getattr(m, "prompt_cached_tokens", 0) or getattr(m, "cached_tokens", 0) or 0

        timing.llm_prompt_tokens = prompt_tokens
        timing.llm_cached_tokens = prompt_cached_tokens
        timing.llm_completion_tokens = completion_tokens

        self.on_llm_tokens(prompt_tokens, completion_tokens, prompt_cached_tokens)
        self.t_llm_first = getattr(m, "timestamp", time.time())

    def on_tts_metrics(self, m: Any) -> None:
        """Process LiveKit TTSMetrics: ttfb."""
        speech_id = getattr(m, "speech_id", None) or self.active_speech_id or "default"
        timing = self.turn_timings.setdefault(speech_id, TurnTiming(speech_id=speech_id))

        ttfb_sec = getattr(m, "ttfb", 0.0) or 0.0
        timing.tts_ttfb_ms = max(0, round(ttfb_sec * 1000))
        ts = getattr(m, "timestamp", time.time())
        # DO NOT overwrite timing.t_first_agent_audio if already captured (e.g. from cached audio frame)
        if timing.t_first_agent_audio is None:
            timing.t_first_agent_audio = ts
        if self.t_tts_audio_first is None:
            self.t_tts_audio_first = ts

    def on_tool_called(self) -> None:
        """Marks that the active turn triggered a function tool call."""
        self.had_tool_call_in_turn = True
        speech_id = self.active_speech_id or "default"
        timing = self.turn_timings.setdefault(speech_id, TurnTiming(speech_id=speech_id))
        timing.had_tool_call = True

    def on_llm_first_token(self) -> None:
        """LLM emitted its first completion token (fallback hook)."""
        self.t_llm_first = time.time()

    def on_llm_tokens(self, prompt_tokens: int, completion_tokens: int, prompt_cached_tokens: int = 0) -> None:
        """Accumulate token counts from LLM."""
        self.llm_input_tokens += prompt_tokens
        self.llm_cached_tokens += prompt_cached_tokens
        self.llm_output_tokens += completion_tokens

    def on_tts_first_audio_byte(self) -> None:
        """TTS or cache produced its first synthesized audio byte or frame."""
        now = time.time()
        self.t_tts_audio_first = now
        speech_id = self.active_speech_id or "default"
        timing = self.turn_timings.setdefault(speech_id, TurnTiming(speech_id=speech_id))
        if timing.t_first_agent_audio is None:
            timing.t_first_agent_audio = now

    def on_first_tts_chunk(self, chunk_text: str) -> None:
        """Records the text of the first TTS chunk emitted for this turn."""
        clean = clean_plain_text(chunk_text)
        if clean and not self.current_first_tts_chunk:
            self.current_first_tts_chunk = clean
            speech_id = self.active_speech_id or "default"
            timing = self.turn_timings.setdefault(speech_id, TurnTiming(speech_id=speech_id))
            if not timing.first_tts_chunk_text:
                timing.first_tts_chunk_text = clean

    def on_tts_text(self, text: Any) -> None:
        """Records current agent utterance text and saves as plain text."""
        clean = clean_plain_text(text)
        if clean:
            self.current_agent_text = clean

    def spawn_complete_turn(self, speech_id: Optional[str] = None) -> asyncio.Task[None]:
        """Spawns complete_turn as a tracked background task."""
        task = asyncio.create_task(self.complete_turn(speech_id))
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)
        return task

    async def drain_pending_tasks(self, timeout: float = 3.0) -> None:
        """Wait for all pending complete_turn tasks to finish before call teardown."""
        if self._pending_tasks:
            try:
                await asyncio.wait(list(self._pending_tasks), timeout=timeout)
            except Exception as e:
                logger.warning("[Metrics Tracker] Error draining pending tasks: %s", e)

    async def complete_turn(self, speech_id: Optional[str] = None) -> None:
        """Compute turn latencies and log turn_completed event to /api."""
        sid = speech_id or self.active_speech_id or "default"
        timing = self.turn_timings.pop(sid, TurnTiming(speech_id=sid))

        self.turn_count += 1

        # If timing fields weren't filled by LiveKit metrics (e.g. mock test), compute from fallback timestamps
        # Only use fallback if timestamps belong to this turn (within 5 seconds)
        if timing.eou_delay_ms == 0 and self.t_stt_final and self.t_eou and 0 <= (self.t_stt_final - self.t_eou) <= 5.0:
            timing.stt_delay_ms = max(0, round((self.t_stt_final - self.t_eou) * 1000))
        if timing.llm_ttft_ms == 0 and self.t_llm_first and self.t_stt_final and 0 <= (self.t_llm_first - self.t_stt_final) <= 5.0:
            timing.llm_ttft_ms = max(0, round((self.t_llm_first - self.t_stt_final) * 1000))
        if timing.tts_ttfb_ms == 0 and self.t_tts_audio_first and self.t_llm_first and 0 <= (self.t_tts_audio_first - self.t_llm_first) <= 5.0:
            timing.tts_ttfb_ms = max(0, round((self.t_tts_audio_first - self.t_llm_first) * 1000))

        # Compute total latency: from end of caller speech to first agent audio frame / playout start
        t_first_audio = timing.t_playout_started or timing.t_first_agent_audio or self.t_tts_audio_first
        t_speech_end = timing.t_caller_speech_end or self.t_eou

        if t_first_audio and t_speech_end:
            total_latency_ms = max(0, round((t_first_audio - t_speech_end) * 1000))
        else:
            total_latency_ms = timing.eou_delay_ms + timing.stt_delay_ms + timing.llm_ttft_ms + timing.tts_ttfb_ms

        # Compute time to first audio frame (actual playback start)
        if t_first_audio and t_speech_end:
            time_to_first_audio_ms = max(0, round((t_first_audio - t_speech_end) * 1000))
        else:
            time_to_first_audio_ms = total_latency_ms

        timing.time_to_first_audio_ms = time_to_first_audio_ms
        timing.total_ms = total_latency_ms
        first_chunk_text = timing.first_tts_chunk_text or self.current_first_tts_chunk

        had_tool = timing.had_tool_call or self.had_tool_call_in_turn
        tool_str = "yes" if had_tool else "no"

        turn_uncached = max(0, timing.llm_prompt_tokens - timing.llm_cached_tokens)

        ack_label = " (with instant_ack)" if timing.instant_ack_played else " (without instant_ack)"
        ack_str = f' instant_ack="{timing.instant_ack_played}"' if timing.instant_ack_played else ""

        # Required console format:
        # [turn N] eou=..ms stt=..ms llm_ttft=..ms tts_ttfb=..ms total=..ms tool=yes/no
        print(
            f"[turn {self.turn_count}] eou={timing.eou_delay_ms}ms stt={timing.stt_delay_ms}ms "
            f"llm_ttft={timing.llm_ttft_ms}ms tts_ttfb={timing.tts_ttfb_ms}ms "
            f"total={total_latency_ms}ms time_to_first_audio={time_to_first_audio_ms}ms{ack_label} "
            f'first_chunk="{first_chunk_text}"{ack_str} tool={tool_str} '
            f"[llm tokens: in={timing.llm_prompt_tokens} (cached={timing.llm_cached_tokens}, uncached={turn_uncached}) out={timing.llm_completion_tokens}]",
            flush=True,
        )

        # Latency gap breakdown: caller speech end, LLM first sentence ready, cached clip first frame pushed, playout start
        t_first_sent = timing.t_llm_first_sentence_ready
        t_cached_frame = timing.t_cached_frame_pushed
        t_playout = timing.t_playout_started
        if t_speech_end and (t_first_sent or t_cached_frame or t_playout):
            logger.info(
                "[turn %d latency gap] caller_speech_end=%.3f, llm_first_sent_ready=%.3f (+%.0fms), cached_frame_pushed=%.3f (+%.0fms), playout_start=%.3f (+%.0fms), total_to_first_audio=%.0fms%s",
                self.turn_count,
                t_speech_end,
                t_first_sent or 0.0,
                ((t_first_sent - t_speech_end) * 1000) if t_first_sent else 0.0,
                t_cached_frame or 0.0,
                ((t_cached_frame - t_speech_end) * 1000) if t_cached_frame else 0.0,
                t_playout or 0.0,
                ((t_playout - t_speech_end) * 1000) if t_playout else 0.0,
                time_to_first_audio_ms,
                ack_label,
            )

        agent_plain = clean_plain_text(self.current_agent_text)
        caller_plain = clean_plain_text(self.current_user_text)

        # Save only final caller and agent transcript (one clean line per turn)
        if caller_plain:
            self.transcript.append({"role": "user", "text": caller_plain})
        if agent_plain:
            if (
                not self.transcript
                or self.transcript[-1].get("text") != agent_plain
                or self.transcript[-1].get("role") != "agent"
            ):
                self.transcript.append({"role": "agent", "text": agent_plain})

        payload = {
            "turn": self.turn_count,
            "caller_transcript": caller_plain,
            "agent_text": agent_plain,
            "first_tts_chunk": first_chunk_text,
            "instant_ack_played": timing.instant_ack_played,
            "had_tool_call": had_tool,
            "tts_characters_billed": self.tts_characters,
            "chars_saved_by_cache": self.chars_saved_by_cache,
            "llm_tokens": {
                "input": timing.llm_prompt_tokens,
                "cached": timing.llm_cached_tokens,
                "uncached": turn_uncached,
                "output": timing.llm_completion_tokens,
            },
            "cumulative_llm_tokens": {
                "input": self.llm_input_tokens,
                "cached": self.llm_cached_tokens,
                "uncached": max(0, self.llm_input_tokens - self.llm_cached_tokens),
                "output": self.llm_output_tokens,
            },
            "settings": {
                "stt_mode": self.stt_info,
                "llm_model": self.llm_model,
                "tts_voice": self.tts_voice,
                "tts_pace": self.tts_pace,
            },
            "timings_ms": {
                "eou": timing.eou_delay_ms,
                "stt": timing.stt_delay_ms,
                "llm_ttft": timing.llm_ttft_ms,
                "tts_ttfb": timing.tts_ttfb_ms,
                "playout_start": round((timing.t_playout_started - t_speech_end) * 1000) if (timing.t_playout_started and t_speech_end) else (0 if timing.t_playout_started else None),
                "total": total_latency_ms,
                "time_to_first_audio": time_to_first_audio_ms,
                # Backward compatibility aliases
                "end_of_caller_speech_to_stt_final": timing.stt_delay_ms or timing.eou_delay_ms,
                "stt_final_to_llm_first_token": timing.llm_ttft_ms,
                "llm_first_token_to_tts_first_audio_byte": timing.tts_ttfb_ms,
                "total_end_of_speech_to_first_audio_byte": total_latency_ms,
            },
        }

        logger.info(
            '[turn %d] eou=%dms stt=%dms llm_ttft=%dms tts_ttfb=%dms total=%dms time_to_first_audio=%dms%s first_chunk="%s"%s tool=%s [llm: in=%d, cached=%d, uncached=%d, out=%d] | caller: "%s" | agent: "%s"',
            self.turn_count,
            timing.eou_delay_ms,
            timing.stt_delay_ms,
            timing.llm_ttft_ms,
            timing.tts_ttfb_ms,
            total_latency_ms,
            time_to_first_audio_ms,
            ack_label,
            first_chunk_text,
            ack_str,
            tool_str,
            timing.llm_prompt_tokens,
            timing.llm_cached_tokens,
            turn_uncached,
            timing.llm_completion_tokens,
            caller_plain,
            agent_plain,
        )

        await self.api_client.log_call_event(self.call_id, "turn_completed", payload)

        # Reset turn state and timestamps completely so nothing leaks to the next turn
        self.current_user_text = ""
        self.current_agent_text = ""
        self.current_first_tts_chunk = ""
        self.had_tool_call_in_turn = False
        self.active_speech_id = None
        self.reset_turn_timestamps()

    def on_interruption_started(self) -> None:
        """User spoke over the agent."""
        self.t_interruption_start = time.time()

    async def on_interruption_stopped(self) -> None:
        """Agent playback was stopped due to barge-in."""
        if self.is_interruption_suppressed or not self.t_interruption_start:
            self.t_interruption_start = None
            self.is_interruption_suppressed = False
            return
        stop_duration_ms = max(0, round((time.time() - self.t_interruption_start) * 1000))
        stopped_within_300ms = stop_duration_ms <= 300

        payload = {
            "stop_duration_ms": stop_duration_ms,
            "stopped_within_300ms": stopped_within_300ms,
        }
        logger.info(
            "[Interruption] Agent stopped in %dms (within 300ms target: %s)",
            stop_duration_ms,
            stopped_within_300ms,
        )
        await self.api_client.log_call_event(self.call_id, "call_interruption", payload)
        self.t_interruption_start = None

    def calculate_costs(self, call_duration_seconds: Optional[float] = None) -> Dict[str, float]:
        """Calculates financial costs based on configured environment rates.

        STT is billed on the full call duration since audio is streamed for the whole call.
        TTS counts every character actually sent to Sarvam TTS (cached clips cost 0).
        LLM prompt caching: cached input tokens billed at SARVAM_LLM_CACHED_INPUT_RATE_PER_M (₹5 / 1M),
        uncached input tokens billed at SARVAM_LLM_INPUT_RATE_PER_M (₹15 / 1M),
        output tokens billed at SARVAM_LLM_OUTPUT_RATE_PER_M (₹60 / 1M) (Sarvam pricing page, 2026-10-20).
        """
        stt_rate = float(os.environ.get("SARVAM_STT_RATE_PER_HOUR", "30.0"))
        llm_in_rate = float(os.environ.get("SARVAM_LLM_INPUT_RATE_PER_M", "15"))
        llm_cached_rate = float(os.environ.get("SARVAM_LLM_CACHED_INPUT_RATE_PER_M", "5"))
        llm_out_rate = float(os.environ.get("SARVAM_LLM_OUTPUT_RATE_PER_M", "60"))
        tts_rate = float(os.environ.get("SARVAM_TTS_RATE_PER_10K_CHARS", "30.0"))

        # Bill STT on full call duration
        call_dur = (
            float(call_duration_seconds) if call_duration_seconds is not None else (time.time() - self.start_time)
        )
        billable_stt_seconds = max(self.stt_audio_seconds, max(0.0, call_dur))
        self.stt_audio_seconds = billable_stt_seconds
        cost_stt = round((billable_stt_seconds / 3600.0) * stt_rate, 4)

        uncached_input = max(0, self.llm_input_tokens - self.llm_cached_tokens)
        cost_llm = round(
            (uncached_input / 1_000_000.0) * llm_in_rate
            + (self.llm_cached_tokens / 1_000_000.0) * llm_cached_rate
            + (self.llm_output_tokens / 1_000_000.0) * llm_out_rate,
            4,
        )

        billable_tts_chars = self.tts_characters
        # Fallback to transcript agent characters only if tts_characters is 0 and no cached clips were used (offline mock tests)
        if billable_tts_chars == 0 and self.chars_saved_by_cache == 0 and self.transcript:
            billable_tts_chars = sum(
                len(clean_plain_text(t.get("text", ""))) for t in self.transcript if t.get("role") == "agent"
            )

        cost_tts = round((billable_tts_chars / 10_000.0) * tts_rate, 4)

        # Telephony cost (R6: unset rate returns None, log WARN, apply billing pulse)
        if self.is_telephony:
            rate_env = os.environ.get("TELEPHONY_RATE_PER_MINUTE")
            if rate_env is None or rate_env.strip() == "":
                logger.warning("TELEPHONY_RATE_PER_MINUTE not set")
                cost_telephony = None
            else:
                telephony_rate = float(rate_env)
                pulse_env = os.environ.get("TELEPHONY_BILLING_PULSE_SECONDS", "60")
                pulse = int(pulse_env) if pulse_env in ("1", "60") else 60
                call_seconds = max(1.0, call_dur)
                billed_pulses = math.ceil(call_seconds / pulse)
                cost_telephony = round(billed_pulses * (pulse / 60.0) * telephony_rate, 4)
        else:
            cost_telephony = 0.0

        return {
            "cost_stt": cost_stt,
            "cost_llm": cost_llm,
            "cost_tts": cost_tts,
            "cost_telephony": cost_telephony,
        }

    async def finalize_call(
        self,
        outcome: str,
        profile_data: Optional[Dict[str, Any]] = None,
        duration_seconds: Optional[int] = None,
    ) -> None:
        """Computes final duration, costs, and sends outcome to /api."""
        if self.is_finalized:
            return
        self.is_finalized = True

        if duration_seconds is None:
            duration_seconds = max(0, int(round(time.time() - self.start_time)))
        costs = self.calculate_costs(call_duration_seconds=duration_seconds)
        uncached_input = max(0, self.llm_input_tokens - self.llm_cached_tokens)

        telephony_cost_val = costs["cost_telephony"] if costs["cost_telephony"] is not None else 0.0
        total_cost = round(costs["cost_stt"] + costs["cost_llm"] + costs["cost_tts"] + telephony_cost_val, 4)
        connected_minutes = max(duration_seconds / 60.0, 1.0 / 60.0)
        cost_per_connected_minute = round(total_cost / connected_minutes, 4)

        clean_transcript = [
            {"role": t.get("role", "unknown"), "text": clean_plain_text(t.get("text", ""))} for t in self.transcript
        ]

        outcome_payload = {
            "status": "completed",
            "outcome": outcome,
            "duration_seconds": duration_seconds,
            "transcript": clean_transcript,
            "cost_stt": costs["cost_stt"],
            "cost_llm": costs["cost_llm"],
            "cost_tts": costs["cost_tts"],
            "cost_telephony": costs["cost_telephony"],
            "total_cost": total_cost,
            "cost_per_connected_minute": cost_per_connected_minute,
            "tokens_llm_input": self.llm_input_tokens,
            "tokens_llm_cached": self.llm_cached_tokens,
            "tokens_llm_uncached": uncached_input,
            "tokens_llm_output": self.llm_output_tokens,
        }

        if profile_data:
            if "profile" in profile_data:
                outcome_payload["profile"] = profile_data["profile"]
            if "score" in profile_data:
                outcome_payload["score"] = profile_data["score"]
            if "score_reasons" in profile_data:
                outcome_payload["score_reasons"] = profile_data["score_reasons"]
            if "last_summary" in profile_data:
                outcome_payload["last_summary"] = profile_data["last_summary"]

        telephony_display = f"₹{costs['cost_telephony']:.4f}" if costs["cost_telephony"] is not None else "null"
        logger.info(
            "[Call Complete] ID: %s | Outcome: %s | Duration: %ds | Costs: Total=₹%.4f (₹%.4f/min) [STT=₹%.4f, LLM=₹%.4f, TTS=₹%.4f, Telephony=%s]",
            self.call_id,
            outcome,
            duration_seconds,
            total_cost,
            cost_per_connected_minute,
            costs["cost_stt"],
            costs["cost_llm"],
            costs["cost_tts"],
            telephony_display,
        )

        logger.info(
            "[Call Complete] ID: %s | Outcome: %s | Duration: %ds | Costs: STT=%.4f (%.1fs), LLM=%.4f (in=%d [cached=%d, uncached=%d], out=%d), TTS=%.4f (billed_chars=%d, chars_saved_by_cache=%d)",
            self.call_id,
            outcome,
            duration_seconds,
            costs["cost_stt"],
            self.stt_audio_seconds,
            costs["cost_llm"],
            self.llm_input_tokens,
            self.llm_cached_tokens,
            uncached_input,
            self.llm_output_tokens,
            costs["cost_tts"],
            self.tts_characters,
            self.chars_saved_by_cache,
        )
        print(
            f"[Call Complete] ID: {self.call_id} | Outcome: {outcome} | Duration: {duration_seconds}s | "
            f"Costs: STT={costs['cost_stt']} ({self.stt_audio_seconds:.1f}s), "
            f"LLM={costs['cost_llm']} (input={self.llm_input_tokens} [cached={self.llm_cached_tokens}, uncached={uncached_input}], output={self.llm_output_tokens}), "
            f"TTS={costs['cost_tts']} ({self.tts_characters} billed chars, {self.chars_saved_by_cache} chars_saved_by_cache)",
            flush=True,
        )

        try:
            await self.api_client.log_call_event(
                self.call_id,
                "llm_cost_summary",
                {
                    "llm_input_tokens_total": self.llm_input_tokens,
                    "llm_cached_tokens": self.llm_cached_tokens,
                    "llm_uncached_tokens": uncached_input,
                    "llm_output_tokens": self.llm_output_tokens,
                    "cost_llm": costs["cost_llm"],
                    "rates": {
                        "input_uncached": float(os.environ.get("SARVAM_LLM_INPUT_RATE_PER_M", "15")),
                        "input_cached": float(os.environ.get("SARVAM_LLM_CACHED_INPUT_RATE_PER_M", "5")),
                        "output": float(os.environ.get("SARVAM_LLM_OUTPUT_RATE_PER_M", "60")),
                    },
                },
            )
        except Exception as e:
            logger.warning("[Call Complete] Error logging llm_cost_summary event: %s", e)

        try:
            await self.api_client.log_call_event(
                self.call_id,
                "tts_cost_summary",
                {
                    "tts_characters_billed": self.tts_characters,
                    "chars_saved_by_cache": self.chars_saved_by_cache,
                    "cost_tts": costs["cost_tts"],
                    "stt_seconds_billed": self.stt_audio_seconds,
                    "cost_stt": costs["cost_stt"],
                },
            )
        except Exception as e:
            logger.warning("[Call Complete] Error logging tts_cost_summary event: %s", e)

        try:
            await self.api_client.update_call_outcome(self.call_id, outcome_payload)
        except Exception as e:
            logger.error("[Call Complete] Error sending call outcome for %s: %s", self.call_id, e)

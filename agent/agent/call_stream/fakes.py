"""Deterministic fake STT, LLM, TTS and API client for the call stream server.

Used by `server.py --fake-providers`, the end-to-end tests and offline simulation. No network.

- ScriptedFakeSTT: energy-based speech detection on the caller audio. When a burst of speech
  is followed by ~300 ms of silence it emits START/INTERIM/FINAL/END events whose text is
  taken from a script (set per test through POST /_fake/stt-script on the server).
- ScriptedFakeLLM: rule-based replies that exercise the real tools: a caller turn containing
  "శనివారం" books a site visit; one containing "కాల్ చేయండి" requests a callback; one
  containing "ధర" gets a long price answer (barge-in tests talk over it).
- FakeTTS: low tone frames whose length grows with the text (0.5 to 3 s).
"""

import asyncio
import json
import re
import uuid
from array import array
from collections import deque
from datetime import datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

from livekit import rtc
from livekit.agents import llm, stt, tts
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

DEFAULT_TRANSCRIPT = "నమస్తే అండి నాకు వివరాలు కావాలి"
SPEECH_RMS_THRESHOLD = 500
END_OF_SPEECH_SILENT_FRAMES = 15  # 15 x 20 ms = 300 ms of silence ends an utterance
MIN_SPEECH_FRAMES = 5

BOOKING_TRIGGER = "శనివారం"
CALLBACK_TRIGGERS = ("కాల్ చేయండి", "కాల్ బ్యాక్")
GENERIC_REPLY = "నమస్తే అండి, నేను మీకు ఎలా సహాయపడగలను?"
PRICE_TRIGGER = "ధర"
# Long enough (~3 s of fake audio) for barge-in tests to talk over it.
PRICE_REPLY = (
    "టూ బీహెచ్కే ఫ్లాట్ ధర తొంభై ఐదు లక్షల నుంచి మొదలవుతుంది అండి. "
    "ఇందులో కార్ పార్కింగ్, క్లబ్ హౌస్, స్విమ్మింగ్ పూల్ సౌకర్యాలు ఉన్నాయి. మీకు ఏ ఫ్లోర్ కావాలి అండి?"
)
BOOKED_REPLY = "సరే అండి, మీ సైట్ విజిట్ కన్ఫర్మ్ చేశాము."
CALLBACK_REPLY = "సరే అండి, మా టీమ్ మీకు కాల్ చేస్తుంది. ధన్యవాదాలు."
# Caller is done: the fake LLM calls end_call (agent-initiated end of the call)
END_TRIGGER = "ఇంకేమీ లేదు"
END_REPLY = "సరే అండి, ధన్యవాదాలు. మంచి రోజు గడపండి."
SILENCE_REPLY = "హలో అండి, వినిపిస్తుందా?"
FAKE_RECORDING_NOTICE = "ఈ కాల్ నాణ్యత కోసం రికార్డ్ చేయబడుతుంది అండి."


class TranscriptScript:
    """FIFO of transcripts for upcoming caller utterances; falls back to a default line."""

    def __init__(self) -> None:
        self._queue: deque[str] = deque()

    def set(self, lines: list[str]) -> None:
        self._queue = deque(line for line in lines if line)

    def next(self) -> str:
        return self._queue.popleft() if self._queue else DEFAULT_TRANSCRIPT


def _frame_rms(frame: rtc.AudioFrame) -> float:
    samples = array("h", bytes(frame.data))
    if not samples:
        return 0.0
    return (sum(s * s for s in samples) / len(samples)) ** 0.5


class ScriptedFakeSTTStream(stt.SpeechStream):
    def __init__(self, stt_instance: "ScriptedFakeSTT", conn_options: Any = None) -> None:
        super().__init__(stt=stt_instance, conn_options=conn_options or DEFAULT_API_CONNECT_OPTIONS)
        self._script = stt_instance.script

    def _send(self, ev_type: stt.SpeechEventType, text: str = "") -> None:
        alternatives = [stt.SpeechData(text=text, language="te")] if text else []
        self._event_ch.send_nowait(stt.SpeechEvent(type=ev_type, alternatives=alternatives))

    async def _run(self) -> None:
        speech_frames = 0
        silent_frames = 0
        in_speech = False
        text = ""
        async for ev in self._input_ch:
            if not isinstance(ev, rtc.AudioFrame):
                continue
            loud = _frame_rms(ev) >= SPEECH_RMS_THRESHOLD
            if loud:
                speech_frames += 1
                silent_frames = 0
                if not in_speech and speech_frames >= MIN_SPEECH_FRAMES:
                    in_speech = True
                    text = self._script.next()
                    self._send(stt.SpeechEventType.START_OF_SPEECH)
                    self._send(stt.SpeechEventType.INTERIM_TRANSCRIPT, text)
            else:
                silent_frames += 1
                if not in_speech and silent_frames > END_OF_SPEECH_SILENT_FRAMES:
                    speech_frames = 0
                if in_speech and silent_frames >= END_OF_SPEECH_SILENT_FRAMES:
                    self._send(stt.SpeechEventType.FINAL_TRANSCRIPT, text)
                    self._send(stt.SpeechEventType.END_OF_SPEECH)
                    in_speech = False
                    speech_frames = 0


class ScriptedFakeSTT(stt.STT):
    def __init__(self, script: Optional[TranscriptScript] = None) -> None:
        super().__init__(capabilities=stt.STTCapabilities(streaming=True, interim_results=True))
        self.script = script or TranscriptScript()

    def stream(self, *args: Any, **kwargs: Any) -> stt.SpeechStream:
        return ScriptedFakeSTTStream(self, conn_options=kwargs.get("conn_options"))

    async def _recognize_impl(self, buffer: Any, *, language: Any = None, conn_options: Any = None) -> stt.SpeechEvent:
        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            alternatives=[stt.SpeechData(text=self.script.next(), language="te")],
        )


def _next_saturday(now: datetime) -> str:
    days = (5 - now.weekday()) % 7 or 7
    return (now + timedelta(days=days)).strftime("%Y-%m-%d")


class ScriptedFakeLLMStream(llm.LLMStream):
    def _push_text(self, text: str) -> None:
        self._event_ch.send_nowait(
            llm.ChatChunk(id=uuid.uuid4().hex, delta=llm.ChoiceDelta(role="assistant", content=text))
        )

    def _push_tool_call(self, name: str, args: dict[str, Any]) -> None:
        call = llm.FunctionToolCall(name=name, arguments=json.dumps(args), call_id=f"call_{uuid.uuid4().hex[:8]}")
        self._event_ch.send_nowait(
            llm.ChatChunk(id=uuid.uuid4().hex, delta=llm.ChoiceDelta(role="assistant", tool_calls=[call]))
        )

    async def _run(self) -> None:
        items = list(self._chat_ctx.items)
        last_user_idx = -1
        for idx, item in enumerate(items):
            if getattr(item, "type", None) == "message" and getattr(item, "role", None) == "user":
                last_user_idx = idx
        user_text = items[last_user_idx].text_content or "" if last_user_idx >= 0 else ""
        after = items[last_user_idx + 1 :] if last_user_idx >= 0 else []
        tool_outputs = [it for it in after if getattr(it, "type", None) == "function_call_output"]
        tool_names = {getattr(t, "id", "") for t in self._tools}
        now = datetime.now(ZoneInfo("Asia/Kolkata"))

        last = items[-1] if items else None
        instruction = last.text_content or "" if getattr(last, "role", None) == "system" and len(items) > 1 else ""
        if instruction.startswith("ALREADY KNOWN FROM THE CALLER"):
            instruction = ""  # llm_node's note of what the caller said, not a generate_reply instruction
        if instruction:
            # generate_reply(instructions=...): greeting, silence check, goodbye. The real LLM writes these;
            # the fake says the quoted greeting content (plus the notice when asked) or a fixed fake reply.
            quoted = re.search(r'"([^"]+)"', instruction)
            if "Open the call now" in instruction and quoted:
                notice = f" {FAKE_RECORDING_NOTICE}" if "recorded for quality" in instruction else ""
                self._push_text(quoted.group(1) + notice)
            elif "goodbye" in instruction or "ending" in instruction or "time limit" in instruction:
                self._push_text(END_REPLY)
            else:
                self._push_text(SILENCE_REPLY)
        elif tool_outputs:
            last_name = getattr(tool_outputs[-1], "name", "")
            if last_name == "end_call":
                self._push_text(END_REPLY)
            else:
                self._push_text(CALLBACK_REPLY if last_name == "request_callback" else BOOKED_REPLY)
        elif END_TRIGGER in user_text and "end_call" in tool_names:
            self._push_tool_call("end_call", {"reason": "conversation_complete"})
        elif BOOKING_TRIGGER in user_text and "book_site_visit" in tool_names:
            self._push_tool_call("book_site_visit", {"date": _next_saturday(now), "time_slot": "16:00"})
        elif any(t in user_text for t in CALLBACK_TRIGGERS) and "request_callback" in tool_names:
            tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
            self._push_tool_call("request_callback", {"preferred_time": "11:00", "preferred_date": tomorrow})
        elif PRICE_TRIGGER in user_text:
            self._push_text(PRICE_REPLY)
        else:
            self._push_text(GENERIC_REPLY)


class ScriptedFakeLLM(llm.LLM):
    def chat(self, *args: Any, **kwargs: Any) -> llm.LLMStream:
        return ScriptedFakeLLMStream(
            self,
            chat_ctx=kwargs.get("chat_ctx"),
            conn_options=kwargs.get("conn_options") or DEFAULT_API_CONNECT_OPTIONS,
            tools=kwargs.get("tools") or [],
        )


class FakeChunkedStream(tts.ChunkedStream):
    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        output_emitter.initialize(request_id="fake_req", sample_rate=8000, num_channels=1, mime_type="audio/pcm")
        # ~20 ms of audio per character (0.5 to 3 s), close to real speech length
        n_frames = max(25, min(150, len(self.input_text)))
        # A low-level tone (not silence) so the far end can tell agent audio from padding.
        tone = array("h", [800, -800] * 80).tobytes()
        for _ in range(n_frames):
            output_emitter.push(tone)
            await asyncio.sleep(0.005)


class FakeTTS(tts.TTS):
    def __init__(self, sample_rate: int = 8000) -> None:
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=sample_rate, num_channels=1)

    def synthesize(self, text: str, *args: Any, **kwargs: Any) -> tts.ChunkedStream:
        return FakeChunkedStream(
            tts=self, input_text=text, conn_options=kwargs.get("conn_options") or DEFAULT_API_CONNECT_OPTIONS
        )


class FakeApiClient:
    """Offline stand-in for ApiClient (no database)."""

    async def stream_start(self, **kwargs: Any) -> dict[str, Any]:
        return {
            "action": "accept",
            "direction": "inbound",
            "call_id": "fake_call_123",
            "lead_id": "fake_lead_123",
            "is_dnc": False,
            "context": {
                "system_prompt": "You are Maya.",
                "lead_name": "సురేష్",
                "company_name": "ఆరుణ్య డెవలపర్స్",
                "agent_name": "మాయ",
                "project": "వెన్నెల హైట్స్",
                "direction": "inbound",
                "voice": "roopa",
            },
        }

    async def update_call_outcome(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def save_lead_profile(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def log_call_event(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def record_call_action(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"success": True}

    async def save_transcript_turns(self, *args: Any, **kwargs: Any) -> bool:
        return True

    async def save_call_recording(self, *args: Any, **kwargs: Any) -> bool:
        return True

    async def update_call_summary(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def update_call_metrics(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def close(self) -> None:
        pass

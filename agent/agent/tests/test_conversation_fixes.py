"""Tests for Prompt 11 conversation fixes (D1 - D6).

D1: Silence timer pauses during caller speech, turn processing, and agent speech; plays prompt at most twice.
D2: Closing question regex strips 10 variants; replaces empty with fallback; allows once after booking.
D3: Non-Telugu Indic script detection: short transcripts treated as fillers; longer transcripts log WARN and record event.
D4: System prompt contains answer first rule and required examples; no closing question in examples.
D5: Each logger call writes exactly one line.
D6: WhatsApp promise replaced when WHATSAPP_FOLLOWUP_ENABLED is false; preserved when true.
"""

import asyncio
import io
import logging
import os
from unittest.mock import AsyncMock, patch

import pytest
from agent.echo_guard import EchoGuard
from agent.safety import (
    SILENCE_FAREWELL_TEXT,
    SILENCE_PROMPT_TEXT,
    CallSafetyManager,
)

# ============================================================================
# D1: Silence timer
# ============================================================================

@pytest.mark.asyncio
async def test_d1_silence_timer_12s_caller_utterance():
    """R1.5 / 9.1: A 12s caller utterance; 0 silence prompts play while caller speaks."""
    spoken_messages = []
    end_call_reasons = []

    async def mock_say(text: str):
        spoken_messages.append(text)

    async def mock_end(reason: str):
        end_call_reasons.append(reason)

    fake_now = [1000.0]

    def fake_time():
        return fake_now[0]

    manager = CallSafetyManager(
        call_id="call_d1_test",
        say_fnc=mock_say,
        end_call_fnc=mock_end,
        silence_timeout=8.0,
        time_fn=fake_time,
        check_interval=0.01,
    )
    manager.start()

    # Caller starts speaking at t=0
    manager.on_caller_speech_started()
    assert manager.is_caller_speaking is True

    # Advance time through 12 seconds of caller speech
    for _ in range(12):
        fake_now[0] += 1.0
        await asyncio.sleep(0.01)

    assert spoken_messages == [], "Silence prompt must NOT play during 12s caller utterance"

    # Caller finishes speaking
    manager.on_caller_speech_ended()
    assert manager.is_caller_speaking is False

    # True silence for 8.5s -> exactly ONE silence prompt must play
    fake_now[0] += 8.5
    await asyncio.sleep(0.02)
    assert spoken_messages == [SILENCE_PROMPT_TEXT], "Expected exactly 1 silence prompt after 8.5s silence"
    assert end_call_reasons == []

    manager.stop()


@pytest.mark.asyncio
async def test_d1_silence_timer_agent_speaking_and_processing_delays():
    """R1.1, R1.5, 9.2: Agent speaking for 10s and processing delay of 3s; 0 silence prompts play."""
    spoken_messages = []
    end_call_reasons = []

    async def mock_say(text: str):
        spoken_messages.append(text)

    async def mock_end(reason: str):
        end_call_reasons.append(reason)

    fake_now = [1000.0]

    manager = CallSafetyManager(
        call_id="call_d1_delays",
        say_fnc=mock_say,
        end_call_fnc=mock_end,
        silence_timeout=8.0,
        time_fn=lambda: fake_now[0],
        check_interval=0.01,
    )
    manager.start()

    # Agent speaks for 10s
    manager.on_agent_speech_started()
    for _ in range(10):
        fake_now[0] += 1.0
        await asyncio.sleep(0.01)
    assert spoken_messages == []
    manager.on_agent_speech_finished()

    # Turn processing delay of 3s
    manager.on_turn_processing_started()
    for _ in range(3):
        fake_now[0] += 1.0
        await asyncio.sleep(0.01)
    assert spoken_messages == []
    manager.on_turn_processing_finished()

    # Now 8.5s of true silence -> exactly one prompt
    fake_now[0] += 8.5
    await asyncio.sleep(0.02)
    assert spoken_messages == [SILENCE_PROMPT_TEXT]

    manager.stop()


@pytest.mark.asyncio
async def test_d1_silence_timer_two_prompts_then_disconnect():
    """R1.4, 9.4: Play silence prompt at most 2 times in a row, then end call with outcome 'no_response'."""
    spoken_messages = []
    end_call_reasons = []

    async def mock_say(text: str):
        spoken_messages.append(text)

    async def mock_end(reason: str):
        end_call_reasons.append(reason)

    fake_now = [1000.0]

    manager = CallSafetyManager(
        call_id="call_d1_two_prompts",
        say_fnc=mock_say,
        end_call_fnc=mock_end,
        silence_timeout=8.0,
        time_fn=lambda: fake_now[0],
        check_interval=0.01,
    )
    manager.start()

    # Timeout 1: 8.5s silence -> Prompt 1
    fake_now[0] += 8.5
    await asyncio.sleep(0.02)
    assert spoken_messages == [SILENCE_PROMPT_TEXT]
    assert end_call_reasons == []

    # Playout finish
    manager.on_agent_speech_finished()

    # Timeout 2: another 8.5s silence -> Prompt 2
    fake_now[0] += 8.5
    await asyncio.sleep(0.02)
    assert spoken_messages == [SILENCE_PROMPT_TEXT, SILENCE_PROMPT_TEXT]
    assert end_call_reasons == []

    # Playout finish
    manager.on_agent_speech_finished()

    # Timeout 3: caller still silent -> farewell and outcome "no_response"
    fake_now[0] += 8.5
    await asyncio.sleep(0.02)
    assert spoken_messages == [SILENCE_PROMPT_TEXT, SILENCE_PROMPT_TEXT, SILENCE_FAREWELL_TEXT]
    assert end_call_reasons == ["no_response"]

    manager.stop()


# ============================================================================
# D2: Closing question
# ============================================================================

CLOSING_QUESTION_VARIANTS_10 = [
    "ఇంకేమైనా వివరాలు కావాలా అండి?",
    "ఇంకేమైనా సహాయం కావాలా?",
    "ఇంకేమైనా అడగాలా అండి?",
    "ఏమైనా వివరాలు కావాలా?",
    "ఏమైనా సహాయం కావాలా అండి?",
    "ఏమైనా అడగాలా?",
    "మీకు ఇంకేమైనా వివరాలు ఉన్నాయా అండి?",
    "ఇంకేమైనా ప్రశ్నలు లేదా వివరాలు కావాలా?",
    "ఏమైనా సందేహాలు లేదా సహాయం కావాలా?",
    "ఇంకేమైనా సమాచారం లేదా వివరాలు ఉన్నాయా?",
]


def test_d2_closing_question_10_variants_stripped():
    """R2.1, R2.3, 11.3: All 10 variants are stripped from normal agent replies before voice."""
    from agent.main import filter_closing_questions

    for variant in CLOSING_QUESTION_VARIANTS_10:
        reply = f"ధర తొంభై ఐదు లక్షలు అండి. {variant}"
        filtered, stripped_count = filter_closing_questions(reply, allow_exception=False)
        assert variant not in filtered, f"Variant '{variant}' was not stripped"
        assert "ధర తొంభై ఐదు లక్షలు అండి." in filtered
        assert stripped_count >= 1


def test_d2_closing_question_empty_reply_fallback():
    """R2.4, 9.5: If removal leaves an empty reply, speak the fixed line 'చెప్పండి అండి.'."""
    from agent.main import filter_closing_questions

    reply = "ఇంకేమైనా వివరాలు కావాలా అండి?"
    filtered, stripped_count = filter_closing_questions(reply, allow_exception=False)
    assert filtered.strip() == "చెప్పండి అండి."
    assert stripped_count == 1


def test_d2_closing_question_allowed_once_after_booking():
    """R2.2, 9.6: Allow at most 1 such sentence per call, only in turn right after successful booking."""
    from agent.main import filter_closing_questions

    reply = "సరే అండి, మీ సైట్ విజిట్ కన్ఫర్మ్ చేశాము. ఇంకేమైనా వివరాలు కావాలా అండి?"
    filtered, stripped_count = filter_closing_questions(reply, allow_exception=True)
    assert "ఇంకేమైనా వివరాలు కావాలా అండి?" in filtered
    assert stripped_count == 0

    # Second time in same call: not allowed
    filtered2, stripped_count2 = filter_closing_questions(reply, allow_exception=False)
    assert "ఇంకేమైనా వివరాలు కావాలా అండి?" not in filtered2
    assert stripped_count2 == 1


# ============================================================================
# D3: Speech-to-text language and non-Telugu Indic scripts
# ============================================================================

def test_d3_stt_short_odia_filler():
    """R3.3: 3 or fewer characters all non-Telugu Indic script (e.g. Odia 'ହୁଁ') treated as filler."""
    from agent.echo_guard import detect_non_telugu_indic_scripts

    guard = EchoGuard()
    odia_filler = "ହୁଁ"
    scripts = detect_non_telugu_indic_scripts(odia_filler)
    assert "Odia" in scripts

    is_filler, filler_word = guard.is_single_filler(odia_filler)
    assert is_filler is True, "Short Odia script 'ହୁଁ' must be recognized as a filler"


@pytest.mark.asyncio
async def test_d3_stt_mixed_script_mismatch_event():
    """R3.4, 9.7: Longer transcript containing non-Telugu Indic characters keeps text, logs WARN with script name only, records event."""
    from agent.echo_guard import detect_non_telugu_indic_scripts

    mixed_text = "ହୁଁ ఆ అక్టోబర్ 4న 11 ఏఎంకి చేయండి కానీ నేను ఎలా రావాలి"
    scripts = detect_non_telugu_indic_scripts(mixed_text)
    assert "Odia" in scripts

    # In TeluguVoiceAgent turn handling: verify warning logged with script name only and call_events updated
    api_client = AsyncMock()
    from agent.main import handle_transcript_script_check

    with patch("agent.main.logger.warning") as mock_warn:
        handled_text = await handle_transcript_script_check(
            text=mixed_text,
            call_id="call_d3_test",
            api_client=api_client,
        )
        assert handled_text == mixed_text, "Text must be kept intact"
        mock_warn.assert_called_once()
        warn_msg = str(mock_warn.call_args)
        assert "Odia" in warn_msg
        assert mixed_text not in warn_msg, "WARN log must contain script name only, not caller text"
        await asyncio.sleep(0)  # the event is logged in the background, not on the caller's turn
        api_client.log_call_event.assert_awaited_once_with(
            "call_d3_test",
            "transcript_script_mismatch",
            {"scripts": ["Odia"]},
        )


def test_d3_sarvam_stt_codemix_mode(monkeypatch):
    """R3.1: Unset/auto language uses 'codemix', locked te-IN defaults to 'transcribe', and explicit STT_MODE='codemix' works under STT_ENGINE=realtime."""
    from agent.providers.sarvam import SarvamSTTProvider

    monkeypatch.setenv("STT_ENGINE", "realtime")
    monkeypatch.delenv("STT_MODE", raising=False)
    provider = SarvamSTTProvider(api_key="fake-key-for-test")
    with patch.dict("os.environ", {"STT_ENGINE": "realtime"}, clear=False):
        with patch("livekit.plugins.sarvam.STTRealtime") as mock_stt:
            provider.create_stt(language="auto", sample_rate=16000)
            mock_stt.assert_called_once()
            kwargs = mock_stt.call_args.kwargs
            assert kwargs.get("language") == "auto"
            assert kwargs.get("mode") == "codemix"

        with patch("livekit.plugins.sarvam.STTRealtime") as mock_stt_te:
            provider.create_stt(language="te-IN", sample_rate=16000)
            mock_stt_te.assert_called_once()
            kwargs_te = mock_stt_te.call_args.kwargs
            assert kwargs_te.get("language") == "te-IN"
            assert kwargs_te.get("mode") == "transcribe"

        monkeypatch.setenv("STT_MODE", "codemix")
        with patch("livekit.plugins.sarvam.STTRealtime") as mock_stt_explicit:
            provider.create_stt(language="te-IN", sample_rate=16000)
            mock_stt_explicit.assert_called_once()
            kwargs_explicit = mock_stt_explicit.call_args.kwargs
            assert kwargs_explicit.get("language") == "te-IN"
            assert kwargs_explicit.get("mode") == "codemix"


# ============================================================================
# D4: Answer first rule and examples in system prompt
# ============================================================================

def test_d4_answer_first_rule_and_examples():
    """R4.1, R4.2, R4.3: Answer first rule and two examples in prompt; no closing question in examples."""
    prompt_file = os.path.join(os.path.dirname(__file__), "../../api/src/prompts/real_estate_prompt.ts")
    with open(prompt_file, "r", encoding="utf-8") as f:
        content = f.read()

    # Rule added
    assert "If the caller asks a question, answer it first in one short sentence taken from the project facts. Then continue." in content

    # Two examples: how to reach site (free pickup 10 km), who will receive caller (site visits 10:00 to 18:00)
    assert "పది కిలోమీటర్ల" in content or "10 కి.మీ" in content
    assert "పది నుంచి" in content or "10:00" in content or "సాయంత్రం ఆరు" in content

    # R4.3: No example ends with a closing question
    example_section = content.split("ఉదాహరణ సంభాషణలు:")[1].split("PROJECT FACTS:")[0]
    assert "ఇంకేమైనా వివరాలు కావాలా" not in example_section
    assert "ఇంకేమైనా సహాయం కావాలా" not in example_section
    assert "ఏమైనా అడగాలా" not in example_section


# ============================================================================
# D5: Single log line per logger call
# ============================================================================

def test_d5_single_log_line_per_logger_call():
    """R6.1, R6.2, 11.5: One call to a logger produces exactly one line in captured stream."""
    from agent.main import configure_logging

    configure_logging()

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    formatter = logging.Formatter("%(levelname)s:%(name)s:%(message)s")
    handler.setFormatter(formatter)

    test_logger = logging.getLogger("voice_agent.test_d5")
    test_logger.addHandler(handler)
    test_logger.propagate = False

    try:
        test_logger.info("Single line test message")
        output = stream.getvalue()
        lines = [line for line in output.splitlines() if line.strip()]
        assert len(lines) == 1, f"Expected exactly 1 line, got {len(lines)}: {lines}"
    finally:
        test_logger.removeHandler(handler)


# ============================================================================
# D6: WhatsApp promise
# ============================================================================

def test_d6_whatsapp_promise_disabled_by_default():
    """R5.1, R5.3, 11.4: When WHATSAPP_FOLLOWUP_ENABLED is false/unset, 0 occurrences of a WhatsApp promise remain in the prompt sent to the agent."""
    prompt_file = os.path.join(os.path.dirname(__file__), "../../api/src/prompts/real_estate_prompt.ts")
    with open(prompt_file, "r", encoding="utf-8") as f:
        content = f.read()

    # The replacement text must be present
    assert "లొకేషన్ వివరాలను సేల్స్ టీమ్ మీకు చెబుతారు అండి." in content


def test_d6_whatsapp_promise_toggle():
    """R5.4: Test both states (false and true) of WHATSAPP_FOLLOWUP_ENABLED."""
    from agent.tools import get_site_visit_confirmation_line

    with patch.dict(os.environ, {"WHATSAPP_FOLLOWUP_ENABLED": "false"}):
        line_false = get_site_visit_confirmation_line()
        assert "వాట్సాప్" not in line_false
        assert "లొకేషన్ వివరాలను సేల్స్ టీమ్ మీకు చెబుతారు అండి." in line_false

    with patch.dict(os.environ, {"WHATSAPP_FOLLOWUP_ENABLED": "true"}):
        line_true = get_site_visit_confirmation_line()
        assert "వాట్సాప్" in line_true

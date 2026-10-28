"""Unit tests for silence detection and maximum call duration safety."""

import asyncio

import pytest
from agent.safety import (
    MAX_CALL_FAREWELL_TEXT,
    SILENCE_FAREWELL_TEXT,
    SILENCE_PROMPT_TEXT,
    CallSafetyManager,
)


@pytest.mark.asyncio
async def test_silence_prompts_and_ends_call():
    spoken_messages = []
    end_call_reasons = []

    async def mock_say(text: str):
        spoken_messages.append(text)

    async def mock_end(reason: str):
        end_call_reasons.append(reason)

    # Use a tiny silence timeout for fast testing
    manager = CallSafetyManager(
        call_id="call_silence_test",
        say_fnc=mock_say,
        end_call_fnc=mock_end,
        silence_timeout=0.05,
        max_call_seconds=10.0,
    )

    manager.start()

    # 1. Wait for first timeout (0.05s) -> should prompt "హలో అండి, వినిపిస్తుందా?"
    await asyncio.sleep(0.08)
    assert spoken_messages == [SILENCE_PROMPT_TEXT]
    assert manager.silence_prompts_count == 1
    assert end_call_reasons == []

    # 2. Wait for second timeout (another 0.05s) -> should prompt second time
    await asyncio.sleep(0.08)
    assert spoken_messages == [SILENCE_PROMPT_TEXT, SILENCE_PROMPT_TEXT]
    assert manager.silence_prompts_count == 2
    assert end_call_reasons == []

    # 3. Wait for third timeout (another 0.05s) -> should say farewell and end call with "no_response"
    await asyncio.sleep(0.08)
    assert spoken_messages == [SILENCE_PROMPT_TEXT, SILENCE_PROMPT_TEXT, SILENCE_FAREWELL_TEXT]
    assert end_call_reasons == ["no_response"]

    manager.stop()


@pytest.mark.asyncio
async def test_caller_speech_resets_silence_timer():
    spoken_messages = []
    end_call_reasons = []

    async def mock_say(text: str):
        spoken_messages.append(text)

    async def mock_end(reason: str):
        end_call_reasons.append(reason)

    manager = CallSafetyManager(
        call_id="call_reset_test",
        say_fnc=mock_say,
        end_call_fnc=mock_end,
        silence_timeout=0.08,
        max_call_seconds=10.0,
    )

    manager.start()

    # User speaks after 0.04s (before 0.08s timeout)
    await asyncio.sleep(0.04)
    manager.on_caller_speech()

    # Wait another 0.05s (total 0.09s elapsed, but only 0.05s since speech)
    await asyncio.sleep(0.05)
    # Silence prompt should not have fired yet
    assert spoken_messages == []
    assert end_call_reasons == []

    manager.stop()


@pytest.mark.asyncio
async def test_max_call_duration_safety():
    spoken_messages = []
    end_call_reasons = []

    async def mock_say(text: str):
        spoken_messages.append(text)

    async def mock_end(reason: str):
        end_call_reasons.append(reason)

    manager = CallSafetyManager(
        call_id="call_max_test",
        say_fnc=mock_say,
        end_call_fnc=mock_end,
        silence_timeout=10.0,
        max_call_seconds=0.06,  # 60ms hard limit
    )

    manager.start()
    await asyncio.sleep(0.09)

    assert spoken_messages == [MAX_CALL_FAREWELL_TEXT]
    assert end_call_reasons == ["max_duration_reached"]

    manager.stop()


@pytest.mark.asyncio
async def test_silence_timer_starts_only_after_agent_finishes_speaking():
    """Requirement 8: Silence timer pauses while agent is speaking and starts when agent finishes."""
    spoken_messages = []
    end_call_reasons = []

    async def mock_say(text: str):
        spoken_messages.append(text)

    async def mock_end(reason: str):
        end_call_reasons.append(reason)

    manager = CallSafetyManager(
        call_id="call_agent_speaking_test",
        say_fnc=mock_say,
        end_call_fnc=mock_end,
        silence_timeout=0.06,
        max_call_seconds=10.0,
    )

    manager.start()

    # Agent starts speaking audio (e.g. greeting or long reply)
    manager.on_agent_speech_started()
    assert manager.is_agent_speaking is True

    # Wait 0.10s (longer than silence timeout 0.06s) -> silence prompt must NOT fire while agent is speaking
    await asyncio.sleep(0.10)
    assert spoken_messages == []
    assert end_call_reasons == []

    # Agent finishes speaking -> silence countdown begins now
    manager.on_agent_speech_finished()
    assert manager.is_agent_speaking is False

    # Wait 0.08s -> silence prompt should fire now
    await asyncio.sleep(0.08)
    assert spoken_messages == [SILENCE_PROMPT_TEXT]

    manager.stop()

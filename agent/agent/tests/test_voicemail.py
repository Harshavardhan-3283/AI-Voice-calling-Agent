"""Unit tests for voicemail, answering machine detection, and no-response safety handling."""

import asyncio

import pytest
from agent.safety import (
    SILENCE_FAREWELL_TEXT,
    SILENCE_PROMPT_TEXT,
    CallSafetyManager,
    is_voicemail_or_machine,
)


def test_voicemail_english_detection():
    """Confirms common English IVR and answering machine phrases are flagged as voicemail."""
    cases = [
        "Please leave your message after the tone.",
        "Record your message after the beep.",
        "The number you are trying to reach is currently unavailable.",
        "Your call has been forwarded to an automated voicemail system.",
        "The subscriber is busy. Please try again later.",
        "The person you called is on another call or switched off.",
        "Please leave your name and number and I will get back to you.",
        "Cannot take your call right now.",
    ]
    for text in cases:
        assert is_voicemail_or_machine(text) is True, f"Failed to detect: '{text}'"


def test_voicemail_telugu_detection():
    """Confirms Telugu telecom IVR announcements are flagged as voicemail."""
    cases = [
        "దయచేసి బీప్ తర్వాత మీ సందేశం ఇవ్వండి",
        "మీరు డయల్ చేసిన వ్యక్తి వేరే కాల్ లో ఉన్నారు",
        "చందాదారు పరిధిలో లేరు",
        "స్విచ్ ఆఫ్ చేయబడింది",
        "ప్రస్తుతం అందుబాటులో లేరు",
        "కాల్ వెయిటింగ్ లో ఉన్నారు",
    ]
    for text in cases:
        assert is_voicemail_or_machine(text) is True, f"Failed to detect: '{text}'"


def test_human_caller_speech_not_flagged():
    """Ensures real human conversation in Telugu and English is NEVER falsely flagged as voicemail."""
    human_phrases = [
        "నమస్తే అండి, చెప్పండి.",
        "హలో, నేను రమేష్ కుమార్ మాట్లాడుతున్నాను.",
        "అవునండి, నేను వెబ్‌సైట్‌లో ఎంక్వైరీ చేశాను.",
        "వెన్నెల హైట్స్ ఫ్లాట్ ధర ఎంత ఉంటుంది?",
        "టూ బీహెచ్‌కే ఫ్లాట్లు ఉన్నాయా అండి?",
        "ఆదివారం సైట్ విజిట్ రావచ్చా?",
        "Hello, who is this?",
        "Yes, tell me about the project.",
        "I am looking for a 3BHK flat.",
    ]
    for text in human_phrases:
        assert is_voicemail_or_machine(text) is False, f"False positive on human speech: '{text}'"


@pytest.mark.asyncio
async def test_no_response_when_nobody_speaks_after_disclosure():
    """Tests that if nobody speaks after the AI disclosure greeting, the call ends with outcome 'no_response'."""
    spoken = []
    outcomes = []
    prompt_events = asyncio.Queue()

    async def mock_say(text: str):
        spoken.append(text)
        prompt_events.put_nowait(text)

    async def mock_end(outcome: str):
        outcomes.append(outcome)

    # Use fast safety manager for unit test (margin accounts for Windows timer tick resolution)
    safety = CallSafetyManager(
        call_id="call_no_resp_test",
        say_fnc=mock_say,
        end_call_fnc=mock_end,
        silence_timeout=0.05,
        max_call_seconds=5.0,
    )

    safety.start()

    # Disclosure greeting finishes, caller is silent
    safety.on_agent_speech_finished()

    async def wait_for_prompt(count: int) -> None:
        await asyncio.wait_for(prompt_events.get(), timeout=1.0)
        assert len(spoken) == count

    # Wait for each watchdog action without assuming how the event loop schedules it.
    await wait_for_prompt(1)
    assert len(spoken) == 1
    assert spoken[0] == SILENCE_PROMPT_TEXT
    assert outcomes == []

    await wait_for_prompt(2)
    assert len(spoken) == 2
    assert spoken[1] == SILENCE_PROMPT_TEXT
    assert outcomes == []

    # Third silence interval: nobody speaks -> polite farewell and end call with "no_response"
    await wait_for_prompt(3)
    assert len(spoken) == 3
    assert spoken[2] == SILENCE_FAREWELL_TEXT
    await asyncio.sleep(0)
    assert outcomes == ["no_response"]

    safety.stop()

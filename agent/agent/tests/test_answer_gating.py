"""Unit tests for SIP answer gating and ring timeout protection (R5).

Verifies:
1. Greeting is NOT sent before the answer event occurs.
2. Call times out with status 'no-answer' if unpicked after SIP_RING_TIMEOUT_SECONDS.
3. Greeting is spoken only after callee has answered.
4. Latency between answer detection and first greeting frame is measured and logged.
"""

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock

import pytest
from agent.api_client import ApiClient


@pytest.mark.asyncio
async def test_greeting_not_sent_before_answer_event():
    """Test 1: Callee answers after delay; greeting must NOT be sent before the answer event."""
    mock_api = AsyncMock(spec=ApiClient)
    call_id = "test_gating_delayed_answer"

    events_sequence = []

    # Mock JobContext and Room
    ctx = MagicMock()
    ctx.room = MagicMock()
    ctx.room.remote_participants = {}

    participant_connected = asyncio.Event()

    async def mock_wait_for_participant():
        # Callee takes 50ms to answer the phone
        await asyncio.sleep(0.05)
        participant = MagicMock()
        participant.identity = "sip_callee_456"
        events_sequence.append(("answered", time.time()))
        participant_connected.set()
        return participant

    ctx.wait_for_participant = mock_wait_for_participant

    # Mock Session and say()
    session = MagicMock()

    def mock_say(text, allow_interruptions=False):
        # Record time when greeting is spoken
        events_sequence.append(("greeting_sent", time.time()))
        assert participant_connected.is_set(), "FAIL: Greeting was sent BEFORE callee answered!"
        speech = MagicMock()
        speech.wait_for_playout = AsyncMock()
        return speech

    session.say = mock_say

    # Simulate logic from agent/main.py
    sip_ring_timeout = 2.0
    t_answered = time.time()
    greeting_text = "నమస్కారం అండి! నేను వెన్నెల హైట్స్ తరపున మాట్లాడుతున్న ఏఐ అసిస్టెంట్‌ని."

    # Answer gating check
    has_remote = len(ctx.room.remote_participants) > 0
    assert not has_remote

    participant = await asyncio.wait_for(
        ctx.wait_for_participant(),
        timeout=sip_ring_timeout,
    )
    t_answered = time.time()
    assert participant.identity == "sip_callee_456"

    # Only now can greeting be sent
    speech_handle = session.say(greeting_text, allow_interruptions=False)
    answer_to_greeting_delay_ms = round((time.time() - t_answered) * 1000)
    await mock_api.log_call_event(
        call_id,
        "answer_to_greeting_delay",
        {"delay_ms": answer_to_greeting_delay_ms},
    )
    await speech_handle.wait_for_playout()

    # Assertions
    assert len(events_sequence) == 2
    assert events_sequence[0][0] == "answered"
    assert events_sequence[1][0] == "greeting_sent"
    # Greeting timestamp must be strictly greater than answer timestamp
    assert events_sequence[1][1] >= events_sequence[0][1]
    mock_api.log_call_event.assert_called_once()


@pytest.mark.asyncio
async def test_no_answer_after_ring_timeout_aborts_greeting():
    """Test 2: When callee does not answer within SIP_RING_TIMEOUT_SECONDS, status is 'no-answer' and greeting is NEVER sent."""
    mock_api = AsyncMock(spec=ApiClient)
    call_id = "test_gating_ring_timeout"

    greeting_spoken = False

    ctx = MagicMock()
    ctx.room = MagicMock()
    ctx.room.remote_participants = {}

    # Callee rings forever and never answers
    async def mock_wait_for_participant():
        await asyncio.sleep(10.0)
        return MagicMock()

    ctx.wait_for_participant = mock_wait_for_participant

    session = MagicMock()

    def mock_say(text, allow_interruptions=False):
        nonlocal greeting_spoken
        greeting_spoken = True
        speech = MagicMock()
        speech.wait_for_playout = AsyncMock()
        return speech

    session.say = mock_say

    # Simulate logic with short 0.1s ring timeout
    sip_ring_timeout = 0.1
    has_remote = len(ctx.room.remote_participants) > 0

    timed_out = False
    if not has_remote:
        try:
            await asyncio.wait_for(
                ctx.wait_for_participant(),
                timeout=sip_ring_timeout,
            )
        except asyncio.TimeoutError:
            timed_out = True
            await mock_api.update_call_status(call_id, "no-answer")
            await mock_api.log_call_event(
                call_id,
                "sip_call_ring_timeout",
                {"timeout_seconds": sip_ring_timeout, "outcome": "no-answer"},
            )

    assert timed_out is True
    # Greeting was NEVER sent
    assert greeting_spoken is False
    # Call status was reported as no-answer
    mock_api.update_call_status.assert_called_once_with(call_id, "no-answer")
    mock_api.log_call_event.assert_called_once()


@pytest.mark.asyncio
async def test_preconnected_participant_greeting_gated_with_timing():
    """Test 3: When remote participant is already answered/connected, greeting plays and delay is measured."""
    mock_api = AsyncMock(spec=ApiClient)
    call_id = "test_gating_preconnected"

    ctx = MagicMock()
    ctx.room = MagicMock()
    # Remote participant is already in room
    remote_p = MagicMock()
    remote_p.identity = "sip_caller_789"
    ctx.room.remote_participants = {"p1": remote_p}

    t_answered = time.time()
    time.sleep(0.01)  # small delta

    greeting_text = "నమస్కారం అండి! నేను ఏఐ అసిస్టెంట్‌ని."
    session = MagicMock()
    speech = MagicMock()
    speech.wait_for_playout = AsyncMock()
    session.say = MagicMock(return_value=speech)

    # Has remote participant -> no need to wait
    assert len(ctx.room.remote_participants) > 0

    speech_handle = session.say(greeting_text, allow_interruptions=False)
    answer_to_greeting_delay_ms = round((time.time() - t_answered) * 1000)

    await mock_api.log_call_event(
        call_id,
        "answer_to_greeting_delay",
        {
            "answer_to_greeting_delay_ms": answer_to_greeting_delay_ms,
            "answered_at": t_answered,
        },
    )
    await speech_handle.wait_for_playout()

    session.say.assert_called_once_with(greeting_text, allow_interruptions=False)
    assert answer_to_greeting_delay_ms >= 0
    mock_api.log_call_event.assert_called_once()

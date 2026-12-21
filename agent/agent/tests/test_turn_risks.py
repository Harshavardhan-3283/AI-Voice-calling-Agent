"""Risks in the last turn-handling change. Mocks only; no call is placed."""

import sys
import types

import pytest

sys.modules.setdefault(
    "livekit.plugins.noise_cancellation",
    types.ModuleType("livekit.plugins.noise_cancellation"),
)
sys.modules.setdefault("livekit.plugins.silero", types.ModuleType("livekit.plugins.silero"))

from unittest.mock import MagicMock, patch

from livekit.agents import Agent, StopResponse

from agent.main import TeluguVoiceAgent, attach_session_event_handlers
from agent.metrics_tracker import TurnMetricsTracker
from pathlib import Path

from agent.spoken_lines import CONTINUE_AFTER_SECONDS, ask_once_if_still_waiting


def _agent():
    tracker = TurnMetricsTracker(call_id="risk", api_client=MagicMock())
    session = MagicMock()
    session.agent_state = "listening"
    agent = TeluguVoiceAgent(
        instructions="Test prompt",
        call_id="risk",
        api_client=MagicMock(),
        echo_guard=MagicMock(),
        tracker=tracker,
        safety_manager=MagicMock(),
        session_ref=lambda: session,
    )
    agent.echo_guard.is_truly_empty.return_value = False
    agent.echo_guard.is_single_filler.return_value = (False, "")
    agent.echo_guard.check_echo.return_value = (False, 0.0, {})
    agent.greeting_playout_finished_at = 1.0
    tracker.t_user_speech_start = 2.0
    return agent, tracker, session


def _message(text: str):
    message = MagicMock()
    message.text_content = text
    message.interrupted = False
    message.content = [text]
    return message


@pytest.mark.asyncio
async def test_paused_business_answer_reaches_the_model_as_one_line():
    agent, _, _ = _agent()
    first = _message("నా బిజినెస్")
    with pytest.raises(StopResponse):
        await agent.on_user_turn_completed(MagicMock(), first)

    second = _message("clothing store")
    with patch.object(Agent, "on_user_turn_completed", return_value=None) as model:
        await agent.on_user_turn_completed(MagicMock(), second)

    model.assert_called_once()
    delivered = model.call_args.args[1]
    heard = " ".join(delivered.content)
    assert "నా బిజినెస్" in heard and "clothing store" in heard


@pytest.mark.asyncio
async def test_nudge_is_cancelled_when_the_caller_starts_speaking(monkeypatch):
    agent, tracker, session = _agent()
    asked: list[str] = []

    async def generate_reply(**kwargs):
        asked.append(kwargs.get("instructions", ""))

    session.generate_reply = generate_reply
    agent._continue_token = 4

    async def fake_sleep(delay: float) -> None:
        assert delay == CONTINUE_AFTER_SECONDS
        handlers["user_state_changed"](SimpleNamespace(new_state="speaking"))

    monkeypatch.setattr("agent.spoken_lines.asyncio.sleep", fake_sleep)
    handlers: dict = {}

    def on(event, fn=None):
        if fn is not None:
            handlers[event] = fn
            return fn

        def deco(func):
            handlers[event] = func
            return func

        return deco

    session.on = on
    attach_session_event_handlers(
        session,
        safety_manager=agent.safety_manager,
        tracker=tracker,
        echo_guard=agent.echo_guard,
        get_tools=lambda: None,
        get_agent=lambda: agent,
        is_greeting_playing=lambda: False,
    )

    from types import SimpleNamespace

    spoke = await ask_once_if_still_waiting(4, lambda: agent._continue_token, generate_reply, CONTINUE_AFTER_SECONDS)
    assert spoke is False
    assert asked == []


@pytest.mark.asyncio
async def test_figures_from_the_real_exchange_last_the_whole_call():
    """The phone path builds this same agent, so the stored set is what its TTS check sees."""
    agent, tracker, _ = _agent()
    tracker.on_tts_text("మీ business ఏంటి, ఇంకా roughly ఎంత funding అవసరం అంటారు?")
    message = _message("clothing store, 20 crores")
    with patch.object(Agent, "on_user_turn_completed", return_value=None):
        await agent.on_user_turn_completed(MagicMock(), message)
    assert agent._business_figures == {"20 crore"}

    later = _message("సరే")
    with patch.object(Agent, "on_user_turn_completed", return_value=None):
        await agent.on_user_turn_completed(MagicMock(), later)
    assert agent._business_figures == {"20 crore"}


def test_phone_path_uses_that_same_speech_start_listener():
    """call_stream/session.py does not listen for speech on its own. It registers the shared handler."""
    source = (Path(__file__).resolve().parents[1] / "call_stream" / "session.py").read_text(encoding="utf-8")
    assert "attach_session_event_handlers(" in source
    assert "user_state_changed" not in source
    assert "build_voice_agent(" in source
    assert "ground_reply" not in source

"""Tests for TeluguVoiceAgent pipeline nodes: stt_node flush and tts_node audio caching."""

import asyncio
from unittest.mock import MagicMock, patch

import pytest
from agent.api_client import ApiClient
from agent.echo_guard import EchoGuard
from agent.main import TeluguVoiceAgent
from agent.metrics_tracker import TurnMetricsTracker
from agent.safety import CallSafetyManager
from livekit import rtc
from livekit.agents import Agent


@pytest.mark.asyncio
async def test_saved_callback_correction_is_spoken_without_another_model_call(agent_setup):
    from datetime import datetime
    from unittest.mock import AsyncMock
    from zoneinfo import ZoneInfo

    from agent.call_stream.session import CallStreamSession
    from agent.tools import create_call_tools
    from livekit.agents import llm

    now = datetime(2026, 10, 1, 14, tzinfo=ZoneInfo("Asia/Kolkata"))
    client = AsyncMock(spec=ApiClient)
    client.record_call_action.side_effect = [True, True, False]
    tools = create_call_tools("test", client, now_fn=lambda: now)
    callback = next(t for t in tools if t.info.name == "request_callback")
    agent, _ = agent_setup
    agent.tools_context = tools.context
    chat = llm.ChatContext()
    for day, phrase in (("02", "రేపు"), ("01", "ఈరోజు")):
        text = f"{phrase} సాయంత్రం ఆరు గంటలకు"
        tools.reset_turn(text)
        chat.add_message(role="user", content=text)
        output = await callback(date=f"2026-10-{day}", time="18:00")
        chat.items.append(llm.FunctionCallOutput(name="request_callback", call_id=day,
                                                 output=output, is_error=False))
        lines = [part async for part in agent.llm_node(chat, tools, {})]
        assert len(lines) == 1 and phrase in lines[0] and "18:00" not in lines[0]
        chat.add_message(role="assistant", content=lines[0])

    stream = CallStreamSession(MagicMock(closed=False), api_client=client)
    stream.agent_session = MagicMock(current_speech=None, agent_state="listening", user_state="listening")
    stream.tools = tools
    stream._is_greeting_playing = False
    stream._has_pending_user_turn = True
    await stream._recover_missing_reply(0)
    stream.agent_session.say.assert_called_once_with(lines[0], allow_interruptions=True)
    stream.agent_session.user_state = "speaking"
    await stream._recover_missing_reply(0)
    assert stream.agent_session.say.call_count == 1
    tools.reset_turn("మళ్ళీ మార్చండి")
    await callback(date="2026-10-02", time="19:00")
    assert tools.context.callback_state["date"] == "2026-10-01"
    assert tools.context.callback_state["time"] == "18:00"


def test_finance_call_replay():
    from agent.training_grounding import finance_answer, validate_response_claims

    facts = ("Invoice financing turns approved customer invoices into working capital. "
             "Project joint venture capital for one project, in tranches. "
             "Funding team reviews applications. 72-hour underwriting.")
    both = finance_answer("జాయింట్ వెంచర్స్ అంటే ఏంటి? ఇన్వాయిస్ ఫైనాన్సింగ్ అంటే ఏంటి?", facts, "te")
    assert "దశలవారీగా" in both and "బిల్లుల" in both
    assert "వివరించ" in finance_answer("ఒకసారి ప్లేస్మెంట్స్ ద్వారా.", facts, "te")
    question = "నాకు ఒక 2 క్రోర్స్ కావాలండి."
    reply = finance_answer(question, facts, "te")
    assert "2 కోట్లు" in reply
    assert validate_response_claims(reply, facts, "te", caller_text=question).approved
    assert validate_response_claims("Working capital in 72 hours.", facts, "en").blocked
    assert finance_answer(question, "Apartments", "te") is None


def test_local_sindhu_intro_does_not_edit_training(monkeypatch):
    from agent.providers.cartesia import local_speaker_context

    context = {"agent_name": "Tara", "greeting_templates": {"training_welcome": "నేను Tara"}}
    monkeypatch.setenv("NODE_ENV", "development")
    monkeypatch.setenv("TTS_PROVIDER", "cartesia")
    assert local_speaker_context(context)["greeting_templates"]["training_welcome"] == "నేను Sindhu"
    monkeypatch.setenv("NODE_ENV", "production")
    assert local_speaker_context(context)["greeting_templates"]["training_welcome"] == "నేను Tara"


@pytest.mark.asyncio
async def test_tts_credit_failure_ends_silent_call_only_once():
    from unittest.mock import AsyncMock

    from agent.call_stream.session import CallStreamSession

    client = AsyncMock(spec=ApiClient)
    stream = CallStreamSession(MagicMock(closed=False), api_client=client)
    stream.call_id = "test"
    stream.finalize_call = AsyncMock()
    stream._close_stream = AsyncMock()
    stream._recording_notice_pending = True
    event = MagicMock()
    event.error.type = "tts_error"
    event.error.error.status_code = 402
    event.error.recoverable = True
    stream._provider_error(event)
    assert not stream._tts_unavailable
    event.error.recoverable = False
    stream._provider_error(event)
    stream._provider_error(event)
    stream._confirm_recording_notice()
    await asyncio.sleep(0)
    assert not stream.recording_notice_played
    stream.finalize_call.assert_awaited_once_with(outcome="tts_unavailable")
    stream._close_stream.assert_awaited_once()


@pytest.fixture
def agent_setup(tmp_path):
    api_client = MagicMock(spec=ApiClient)
    tracker = TurnMetricsTracker(
        call_id="test_node_call",
        api_client=api_client,
    )
    echo_guard = EchoGuard()
    safety_manager = MagicMock(spec=CallSafetyManager)
    session_mock = MagicMock()
    session_mock.agent_state = "listening"

    agent = TeluguVoiceAgent(
        instructions=(
            "Test prompt\n<<<FACTS\n"
            "ఆరుణ్య డెవలపర్స్ నుంచి మాయ, ఏఐ అసిస్టెంట్ మాట్లాడుతున్నారు.\n"
            "కోటి లోపు బడ్జెట్ లో ఫ్లాట్లు అందుబాటులో ఉన్నాయి. మీరు ఎప్పటిలోపు కొనాలని అనుకుంటున్నారు.\n"
            "FACTS>>>"
        ),
        call_id="test_node_call",
        api_client=api_client,
        echo_guard=echo_guard,
        tracker=tracker,
        safety_manager=safety_manager,
        session_ref=lambda: session_mock,
    )
    return agent, tracker


@pytest.mark.asyncio
async def test_agent_flush_stt(agent_setup):
    agent, _ = agent_setup
    mock_stream = MagicMock()
    agent._active_stt_stream = mock_stream

    agent.flush_stt()
    mock_stream.flush.assert_called_once()

    # When no active stream, doesn't raise
    agent._active_stt_stream = None
    agent.flush_stt()


@pytest.mark.asyncio
async def test_tts_node_uncached_utterance(agent_setup):
    from agent.training_spec import parse_training_spec

    agent, tracker = agent_setup
    agent._training_spec = parse_training_spec("<<<FACTS\nCompany Name: ఆరుణ్య డెవలపర్స్\nFACTS>>>")

    greeting = "నమస్తే అండి, నేను ఆరుణ్య డెవలపర్స్ నుంచి మాయ, ఏఐ అసిస్టెంట్ని."

    async def mock_text_generator():
        yield greeting

    mock_activity = MagicMock()
    mock_tts = MagicMock()
    mock_activity.tts = mock_tts
    mock_activity._resolve_expressive_options.return_value = None

    class MockStream:
        def __init__(self):
            self.push_text = MagicMock()
            self.end_input = MagicMock()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            return None

        def __aiter__(self):
            async def _gen():
                await asyncio.sleep(0.01)
                frame = rtc.AudioFrame(
                    data=b"\x00" * 640,
                    sample_rate=16000,
                    num_channels=1,
                    samples_per_channel=320,
                )
                yield MagicMock(frame=frame)

            return _gen()

    mock_stream = MockStream()
    mock_tts.stream.return_value = mock_stream
    mock_activity.session.conn_options.tts_conn_options = MagicMock()

    with patch.object(agent, "_get_activity_or_raise", return_value=mock_activity):
        yielded_frames = []
        async for frame in agent.tts_node(mock_text_generator(), MagicMock()):
            yielded_frames.append(frame)

        assert len(yielded_frames) > 0
        assert tracker.first_chunk_text == greeting
        assert tracker.chars_saved_by_cache == 0
        assert tracker.tts_characters == len(greeting)
        assert mock_stream.push_text.called


@pytest.mark.asyncio
async def test_tts_node_reply_opening_with_comma_phrase_is_pushed_whole_without_flush(agent_setup):
    """Call 5321fdef: a reply opening "సరే అండి," was flushed after that phrase and Sarvam dropped the rest,
    so the caller heard 1 s of a 6 s reply. Every word must reach the voice engine, with no flush."""
    agent, _ = agent_setup

    async def reply():
        yield "సరే అండి,"
        yield " కోటి లోపు బడ్జెట్. మీరు ఎప్పటిలోపు కొనాలని అనుకుంటున్నారు?"

    mock_activity = MagicMock()
    mock_activity._resolve_expressive_options.return_value = None
    mock_activity.session.conn_options.tts_conn_options = MagicMock()

    class MockStream:
        def __init__(self):
            self.push_text = MagicMock()
            self.flush = MagicMock()
            self.end_input = MagicMock()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            return None

        def __aiter__(self):
            async def _gen():
                await asyncio.sleep(0.01)
                frame = rtc.AudioFrame(data=b"\x00" * 640, sample_rate=16000, num_channels=1, samples_per_channel=320)
                yield MagicMock(frame=frame)

            return _gen()

    mock_stream = MockStream()
    mock_activity.tts.stream.return_value = mock_stream

    with patch.object(agent, "_get_activity_or_raise", return_value=mock_activity):
        async for _ in agent.tts_node(reply(), MagicMock()):
            pass

    pushed = "".join(call.args[0] for call in mock_stream.push_text.call_args_list)
    assert "సరే అండి" in pushed and "ఎప్పటిలోపు కొనాలని అనుకుంటున్నారు" in pushed
    mock_stream.flush.assert_not_called()
    mock_stream.end_input.assert_called_once()


@pytest.mark.asyncio
async def test_after_cached_acknowledgement_playout_4_word_caller_sentence_must_be_answered(agent_setup):
    """Verifies that after an agent reply starting with a cached acknowledgement finishes playing,
    the agent returns to listening and a subsequent 4-word caller sentence is answered (never ignored).
    """
    agent, tracker = agent_setup
    session_mock = agent.session_ref()

    # 1. Agent reply starting with cached acknowledgement
    async def reply_generator():
        yield "సరే అండి."
        yield " మీకు టూ బీహెచ్కే ఫ్లాట్ కావాలా లేక త్రీ బీహెచ్కే చూస్తున్నారా అండి?"

    mock_activity = MagicMock()
    mock_tts = MagicMock()
    mock_activity.tts = mock_tts
    mock_activity._resolve_expressive_options.return_value = None

    class MockStream:
        def __init__(self):
            self.push_text = MagicMock()
            self.end_input = MagicMock()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            return None

        def __aiter__(self):
            async def _gen():
                await asyncio.sleep(0.02)
                frame = rtc.AudioFrame(
                    data=b"\x00" * 640,
                    sample_rate=16000,
                    num_channels=1,
                    samples_per_channel=320,
                )
                yield MagicMock(frame=frame)

            return _gen()

    mock_stream = MockStream()
    mock_tts.stream.return_value = mock_stream
    mock_activity.session.conn_options.tts_conn_options = MagicMock()

    # Playout through tts_node
    with patch.object(agent, "_get_activity_or_raise", return_value=mock_activity):
        frames = []
        async for frame in agent.tts_node(reply_generator(), MagicMock()):
            frames.append(frame)

    assert len(frames) > 0
    # Playout finished cleanly and end_input was called
    assert mock_stream.end_input.called

    # Record agent speech in echo guard and transition state to listening
    agent_speech = "సరే అండి. మీకు టూ బీహెచ్కే ఫ్లాట్ కావాలా లేక త్రీ బీహెచ్కే చూస్తున్నారా అండి?"
    agent.echo_guard.record_agent_speech(agent_speech)
    session_mock.agent_state = "listening"
    agent.caller_started_while_agent_speaking = False

    # 2. Caller speaks 4-word sentence after agent finished: "త్రీ బిహెచ్కే కావాలండి నాకు."
    turn_ctx = MagicMock()
    caller_msg = MagicMock()
    caller_msg.text_content = "త్రీ బిహెచ్కే కావాలండి నాకు."
    caller_msg.interrupted = False

    # Setting speech start time after agent finished
    tracker.on_user_speech_started(agent_speaking=False)

    with patch("livekit.agents.Agent.on_user_turn_completed", return_value=None) as mock_super_turn:
        # Must not raise StopResponse!
        await agent.on_user_turn_completed(turn_ctx, caller_msg)
        mock_super_turn.assert_called_once_with(turn_ctx, caller_msg)
        agent.safety_manager.on_caller_speech.assert_called()


@pytest.mark.asyncio
async def test_safety_net_answers_after_two_ignored_turns(agent_setup):
    """If 2 caller turns in a row were ignored, safety net forces answering the next turn."""
    agent, tracker = agent_setup
    agent.consecutive_ignored_turns = 2
    agent.caller_started_while_agent_speaking = True  # Even if marked as interruption

    turn_ctx = MagicMock()
    caller_msg = MagicMock()
    caller_msg.text_content = "హలో చెప్పండి"

    with patch("livekit.agents.Agent.on_user_turn_completed", return_value=None) as mock_super_turn:
        await agent.on_user_turn_completed(turn_ctx, caller_msg)
        mock_super_turn.assert_called_once_with(turn_ctx, caller_msg)
        assert agent.consecutive_ignored_turns == 0
        assert agent.caller_started_while_agent_speaking is False


@pytest.mark.asyncio
async def test_stt_node_reconnects_on_stream_failure(agent_setup):
    """Verifies that stt_node automatically reconnects when an active STT stream fails."""
    agent, _ = agent_setup

    mock_activity = MagicMock()
    mock_stt = MagicMock()
    mock_activity.stt = mock_stt
    mock_activity.session.conn_options.stt_conn_options = MagicMock()
    mock_activity._audio_recognition = None
    mock_activity.session._recorder_io = None
    mock_activity.session._started_at = 1000.0

    call_count = 0

    class FailingStream:
        def __init__(self, should_fail: bool):
            self.should_fail = should_fail
            self.push_frame = MagicMock()
            self.flush = MagicMock()
            self.start_time_offset = 0.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            return None

        def __aiter__(self):
            async def _gen():
                if self.should_fail:
                    raise RuntimeError("No audio received for 60s (inactivity_timeout)")
                event = MagicMock()
                yield event

            return _gen()

    def stream_factory(**kwargs):
        nonlocal call_count
        call_count += 1
        return FailingStream(should_fail=(call_count == 1))

    mock_stt.stream.side_effect = stream_factory

    stop_audio = asyncio.Event()

    async def audio_gen():
        while not stop_audio.is_set():
            yield rtc.AudioFrame(
                data=b"\x00" * 640,
                sample_rate=16000,
                num_channels=1,
                samples_per_channel=320,
            )
            await asyncio.sleep(0.01)

    with patch.object(agent, "_get_activity_or_raise", return_value=mock_activity):
        events = []
        async for ev in agent.stt_node(audio_gen(), MagicMock()):
            events.append(ev)
            stop_audio.set()

        # First stream failed, second stream succeeded and yielded event
        assert call_count >= 2
        assert len(events) >= 1


def test_style_enforce_max_two_sentences():
    from agent.main import enforce_max_two_sentences

    # 1. Two sentences remain intact
    two_sents = "సరే అండి. మా వెన్నెల హైట్స్ తెల్లాపూర్ లో ఉంది."
    assert enforce_max_two_sentences(two_sents) == two_sents

    # 2. Three sentences where 3rd is not a question -> 3rd dropped
    three_sents = "సరే అండి. మా వెన్నెల హైట్స్ తెల్లాపూర్ లో ఉంది. మొత్తం నాలుగు టవర్లు ఉంటాయి."
    res = enforce_max_two_sentences(three_sents)
    assert res == "సరే అండి. మా వెన్నెల హైట్స్ తెల్లాపూర్ లో ఉంది."

    # 3. Three sentences where 3rd is the ONLY question -> 3rd retained
    with_only_q = "సరే అండి. మా వెన్నెల హైట్స్ తెల్లాపూర్ లో ఉంది. మోడల్ ఫ్లాట్ చూడటానికి రేపు వస్తారా అండి?"
    res_q = enforce_max_two_sentences(with_only_q)
    assert "మోడల్ ఫ్లాట్ చూడటానికి రేపు వస్తారా అండి?" in res_q

    # 4. Three sentences where 2nd is already a question -> 3rd dropped
    q_in_second = "సరే అండి. మీరు 2BHK చూస్తున్నారా? మా దగ్గర అన్ని ఫ్లాట్లు ఉన్నాయి."
    res_q2 = enforce_max_two_sentences(q_in_second)
    assert res_q2 == "సరే అండి. మీరు 2BHK చూస్తున్నారా?"

    # 5. Three sentences where 3rd is forbidden closing question -> 3rd dropped
    forbidden_closing = "సరే అండి. వచ్చే శుక్రవారం మీ సైట్ విజిట్ కన్ఫర్మ్ చేశాము. ఇంకేమైనా అడగాలా అండి?"
    res_f = enforce_max_two_sentences(forbidden_closing)
    assert res_f == "సరే అండి. వచ్చే శుక్రవారం మీ సైట్ విజిట్ కన్ఫర్మ్ చేశాము."
    assert "ఇంకేమైనా అడగాలా" not in res_f


def test_instant_acknowledgement_stripping():
    from agent.main import strip_leading_acknowledgement

    assert strip_leading_acknowledgement("సరే అండి. మా దగ్గర 2BHK ఉంది.") == "మా దగ్గర 2BHK ఉంది."
    assert strip_leading_acknowledgement("హా అండి, రేపు సాయంత్రం రండి.") == "రేపు సాయంత్రం రండి."
    assert strip_leading_acknowledgement("మంచిది అండి! ధర 95 లక్షలు.") == "ధర 95 లక్షలు."
    assert strip_leading_acknowledgement("మా దగ్గర 2BHK ఉంది.") == "మా దగ్గర 2BHK ఉంది."


def test_is_dnc_or_complaint_turn():
    from agent.main import is_dnc_or_complaint_turn

    assert is_dnc_or_complaint_turn("నాకు కాల్ చేయొద్దు") is True
    assert is_dnc_or_complaint_turn("డోంట్ కాల్ మీ అండి") is True
    assert is_dnc_or_complaint_turn("ఇది చాలా చెత్త సర్వీస్, కంప్లైంట్ ఇస్తాను") is True
    assert is_dnc_or_complaint_turn("wrong number, stop calling") is True
    assert is_dnc_or_complaint_turn("టూ బీహెచ్కే ధర ఎంత ఉంటుంది?") is False
    assert is_dnc_or_complaint_turn("రేపు సాయంత్రం నాలుగు గంటలకి వస్తాను") is False


@pytest.mark.asyncio
async def test_llm_node_empty_turn_suppressed(agent_setup):
    from livekit.agents import llm
    agent, tracker = agent_setup

    ctx = llm.ChatContext()
    ctx.add_message(role="system", content="System instructions")
    ctx.add_message(role="user", content="")

    chunks = []
    async for c in agent.llm_node(ctx, [], MagicMock()):
        chunks.append(c)

    assert chunks == [], "Empty user message must not trigger LLM generation"


def test_conversation_summary_builder():
    from agent.main import build_conversation_summary
    from livekit.agents import llm

    items = [
        llm.ChatMessage(role="user", content=["నాకు 3BHK ఫ్లాట్ కావాలండి, బడ్జెట్ ఎంత ఉంటుంది?"]),
        llm.ChatMessage(role="assistant", content=["సరే అండి. 3BHK ధర కోటి ముప్పై లక్షలు. సైట్ విజిట్ బుక్ చేయమంటారా?"]),
        llm.AgentConfigUpdate(instructions="Updated Maya instructions"),
        llm.FunctionCall(call_id="call_v", name="book_site_visit", arguments='{"date": "tomorrow", "time_slot": "16:00"}'),
        llm.FunctionCallOutput(call_id="call_v", name="book_site_visit", output="Visit booked", is_error=False),
        llm.ChatMessage(role="user", content=["హా చేయండి రేపు."]),
    ]
    summary = build_conversation_summary(items)
    assert "3BHK" in summary
    assert "బడ్జెట్" in summary
    assert "సైట్ విజిట్" in summary
    assert "tomorrow 16:00" in summary


def test_summary_does_not_infer_2bhk_from_word_rendu():
    from agent.main import build_conversation_summary
    from livekit.agents import llm

    # Case 1: Caller uses 'రెండు' in time / days context -> must NOT infer 2BHK
    items_days = [
        llm.ChatMessage(role="user", content=["రెండు రోజుల తర్వాత మాట్లాడతాను."]),
    ]
    summary_days = build_conversation_summary(items_days)
    assert "2BHK" not in summary_days
    assert "కస్టమర్ అవసరం: తెలియజేయలేదు" in summary_days

    # Case 2: Caller uses 'రెండు' with money/lakhs -> must NOT infer 2BHK
    items_lakhs = [
        llm.ChatMessage(role="user", content=["రెండు లక్షలు టోకెన్ అమౌంట్ ఇవ్వాలా?"]),
    ]
    summary_lakhs = build_conversation_summary(items_lakhs)
    assert "2BHK" not in summary_lakhs

    # Case 3: Caller explicitly says 'టూ బీహెచ్కే' -> must infer 2BHK
    items_real_2bhk = [
        llm.ChatMessage(role="user", content=["నాకు టూ బీహెచ్కే ఫ్లాట్ కావాలి."]),
    ]
    summary_real_2bhk = build_conversation_summary(items_real_2bhk)
    assert "2BHK" in summary_real_2bhk

    # Case 4: Caller explicitly says 'రెండు బెడ్‌రూమ్‌లు' -> must infer 2BHK
    items_2bed = [
        llm.ChatMessage(role="user", content=["రెండు బెడ్‌రూమ్‌లు ఉండే ఫ్లాట్ ఉందా?"]),
    ]
    summary_2bed = build_conversation_summary(items_2bed)
    assert "2BHK" in summary_2bed


def test_summary_uses_real_tool_state_for_booking_and_callback():
    from agent.main import build_conversation_summary
    from livekit.agents import llm

    items = [
        llm.ChatMessage(role="user", content=["నాకు 3BHK కావాలి, నా బడ్జెట్ 1.5 కోట్లు."]),
        llm.ChatMessage(role="assistant", content=["సరే అండి, వివరాలు నోట్ చేసుకున్నాను."]),
    ]

    tool_state = {
        "booking_state": {
            "has_booked": True,
            "date": "2026-10-15",
            "time_slot": "11:30",
            "datetime": "2026-10-15T11:30:00",
        },
        "callback_state": {
            "has_callback": True,
            "date": "2026-10-12",
            "time": "16:00",
            "datetime": "2026-10-12T16:00:00",
        },
    }

    summary = build_conversation_summary(items, tools_context=tool_state)
    assert "కస్టమర్ అవసరం: 3BHK" in summary
    assert "1.5 కోట్లు" in summary
    assert "సైట్ విజిట్: బుక్ చేయబడింది (2026-10-15 11:30)" in summary
    assert "కాల్ బ్యాక్: షెడ్యూల్ చేయబడింది (2026-10-12 16:00)" in summary


def test_summary_bhk_and_budget_only_from_caller_not_assistant():
    from agent.main import build_conversation_summary
    from livekit.agents import llm

    items = [
        # Assistant mentions both 2BHK and 3BHK and multiple prices
        llm.ChatMessage(role="assistant", content=["మా ఆరుణ్య ప్రాజెక్ట్లో 2BHK 95 లక్షలు మరియు 3BHK కోటిన్నర ఉన్నాయి."]),
        # Caller only wants 3BHK with budget 1.2 Cr
        llm.ChatMessage(role="user", content=["నాకు 3BHK మాత్రమే కావాలి, నా బడ్జెట్ 1.2 Cr."]),
    ]

    summary = build_conversation_summary(items)
    # Must NOT contain 2BHK or 95 లక్షలు because caller didn't say them!
    assert "2BHK" not in summary
    assert "3BHK" in summary
    assert "1.2 cr" in summary.lower()
    assert "95 లక్షలు" not in summary


def test_is_chat_message_type_safety():
    from agent.main import is_chat_message
    from livekit.agents import llm

    msg = llm.ChatMessage(role="user", content=["నమస్తే"])
    cfg = llm.AgentConfigUpdate(instructions="Config update")
    call = llm.FunctionCall(call_id="c1", name="book_site_visit", arguments="{}")
    out = llm.FunctionCallOutput(call_id="c1", name="book_site_visit", output="Booked", is_error=False)

    assert is_chat_message(msg) is True
    assert is_chat_message(cfg) is False
    assert is_chat_message(call) is False
    assert is_chat_message(out) is False


def test_prune_chat_context_preserves_configs_and_pairs_tools():
    from agent.main import is_chat_message, prune_chat_context
    from livekit.agents import llm

    ctx = llm.ChatContext()
    ctx.add_message(role="system", content="System Prompt Instructions")
    cfg1 = llm.AgentConfigUpdate(instructions="Initial Config")
    ctx.items.append(cfg1)

    # 15 turns
    for i in range(1, 16):
        ctx.add_message(role="user", content=f"User turn {i} 3BHK")
        if i == 3:
            # Early tool call and output (both must be dropped together from active turns)
            ctx.items.append(llm.FunctionCall(call_id="early_c", name="book_site_visit", arguments="{}"))
            ctx.items.append(llm.FunctionCallOutput(call_id="early_c", name="book_site_visit", output="Booked", is_error=False))
            ctx.add_message(role="assistant", content=f"Assistant turn {i} booked")
        elif i == 11:
            # Late tool call and output (both must stay together in active turns)
            ctx.items.append(llm.FunctionCall(call_id="late_c", name="get_pricing", arguments="{}"))
            ctx.items.append(llm.FunctionCallOutput(call_id="late_c", name="get_pricing", output="1.2 Cr", is_error=False))
            ctx.add_message(role="assistant", content=f"Assistant turn {i} 1.2 Cr")
        else:
            ctx.add_message(role="assistant", content=f"Assistant turn {i}")

    pruned = prune_chat_context(ctx, max_turns=12, keep_turns=8)

    # 1. Config update must be preserved
    configs_in_pruned = [it for it in pruned.items if isinstance(it, llm.AgentConfigUpdate) or getattr(it, "type", None) == "agent_config_update"]
    assert len(configs_in_pruned) >= 1

    # 2. Kept user turns must be exactly 8
    kept_user_msgs = [it for it in pruned.items if is_chat_message(it) and getattr(it, "role", None) == "user"]
    assert len(kept_user_msgs) == 8
    assert kept_user_msgs[0].text_content == "User turn 8 3BHK"
    assert kept_user_msgs[-1].text_content == "User turn 15 3BHK"

    # 3. Early tool call/output dropped together
    assert not any(getattr(it, "call_id", None) == "early_c" for it in pruned.items)

    # 4. Late tool call and output kept together
    call_ids = [getattr(it, "call_id", None) for it in pruned.items if hasattr(it, "call_id")]
    assert "late_c" in call_ids
    assert call_ids.count("late_c") == 2  # one FunctionCall, one FunctionCallOutput


@pytest.mark.asyncio
async def test_llm_node_empty_turn_gate_with_trailing_non_messages(agent_setup):
    from livekit.agents import llm
    agent, tracker = agent_setup

    # Case A: User message is empty, followed by config update or tool call -> must be suppressed
    ctx_empty = llm.ChatContext()
    ctx_empty.add_message(role="system", content="System instructions")
    ctx_empty.add_message(role="user", content="   ")
    ctx_empty.items.append(llm.AgentConfigUpdate(instructions="Config"))
    ctx_empty.items.append(llm.FunctionCall(call_id="c1", name="dummy", arguments="{}"))

    chunks = []
    async for c in agent.llm_node(ctx_empty, [], MagicMock()):
        chunks.append(c)
    assert chunks == [], "Trailing non-messages after empty user message must still suppress generation"

    # Case B: User message is non-empty, followed by config update or tool call -> must proceed to LLM
    ctx_valid = llm.ChatContext()
    ctx_valid.add_message(role="system", content="System instructions")
    ctx_valid.add_message(role="user", content="రేపు సైట్ విజిట్ బుక్ చేయండి")
    ctx_valid.items.append(llm.AgentConfigUpdate(instructions="Config"))
    ctx_valid.items.append(llm.FunctionCall(call_id="c2", name="book_site_visit", arguments="{}"))
    ctx_valid.items.append(llm.FunctionCallOutput(call_id="c2", name="book_site_visit", output="Confirmed", is_error=False))

    with patch.object(Agent.default, "llm_node") as mock_llm_node:
        async def fake_node(ag, chat_ctx, tools, model_settings):
            yield "సైట్ విజిట్ కన్ఫర్మ్ అయింది."
        mock_llm_node.side_effect = fake_node

        res = []
        async for c in agent.llm_node(ctx_valid, [], MagicMock()):
            res.append(c)
        assert res == ["సైట్ విజిట్ కన్ఫర్మ్ అయింది."]


@pytest.mark.asyncio
async def test_llm_node_fewer_than_12_user_turns_realistic(agent_setup):
    """Realistic chat_ctx: system msg, AgentConfigUpdate, user/assistant msgs, function call with output.
    Must work and produce text without crashing on non-message items.
    """
    from livekit.agents import llm
    agent, tracker = agent_setup

    ctx = llm.ChatContext()
    ctx.add_message(role="system", content="You are Maya, AI assistant for Arunodaya Park View.")
    ctx.items.append(llm.AgentConfigUpdate(instructions="Special developer config update"))

    for i in range(1, 5):
        ctx.add_message(role="user", content=f"నమస్తే అండి, 2BHK ఫ్లాట్ వివరాలు కావాలి {i}")
        ctx.add_message(role="assistant", content=f"ఖచ్చితంగా అండి, మా దగ్గర 2BHK అందుబాటులో ఉంది {i}")

    # Function call and output in turn 5
    ctx.add_message(role="user", content="రేపు సాయంత్రం నాలుగు గంటలకి సైట్ విజిట్ బుక్ చేయండి.")
    ctx.items.append(llm.FunctionCall(call_id="call_visit_5", name="book_site_visit", arguments='{"date": "tomorrow", "time": "16:00"}'))
    ctx.items.append(llm.FunctionCallOutput(call_id="call_visit_5", name="book_site_visit", output='{"status": "confirmed", "slot": "4:00 PM"}', is_error=False))

    with patch.object(Agent.default, "llm_node") as mock_llm_node:
        captured_ctx = []
        async def fake_node(ag, chat_ctx, tools, model_settings):
            captured_ctx.append(chat_ctx)
            yield "సరే అండి, రేపు సాయంత్రం నాలుగు గంటలకి మీ సైట్ విజిట్ బుక్ చేశాము."
        mock_llm_node.side_effect = fake_node

        chunks = []
        async for chunk in agent.llm_node(ctx, [], MagicMock()):
            chunks.append(chunk)

        assert len(chunks) > 0
        assert "సైట్ విజిట్ బుక్ చేశాము" in "".join(chunks)

        # Verify chat context was passed with realistic items intact
        assert len(captured_ctx) == 1
        items = captured_ctx[0].items
        assert any(isinstance(it, llm.AgentConfigUpdate) or getattr(it, "type", None) == "agent_config_update" for it in items)
        assert any(isinstance(it, llm.FunctionCall) and it.call_id == "call_visit_5" for it in items)
        assert any(isinstance(it, llm.FunctionCallOutput) and it.call_id == "call_visit_5" for it in items)


@pytest.mark.asyncio
async def test_llm_node_more_than_12_user_turns_realistic(agent_setup):
    """Realistic chat_ctx with >12 user turns: system msg, AgentConfigUpdate, user/assistant msgs,
    and a function call with output. Must work, prune older history, keep pairs, and produce text.
    """
    from livekit.agents import llm
    agent, tracker = agent_setup

    ctx = llm.ChatContext()
    ctx.add_message(role="system", content="You are Maya, AI assistant for Arunodaya Park View.")
    ctx.items.append(llm.AgentConfigUpdate(instructions="Updated model config instructions"))

    for i in range(1, 16):
        ctx.add_message(role="user", content=f"కస్టమర్ మాట {i}: 3BHK ఫ్లాట్ బడ్జెట్ ఎంత?")
        if i == 2:
            ctx.items.append(llm.FunctionCall(call_id="early_visit", name="book_site_visit", arguments='{"date": "Friday"}'))
            ctx.items.append(llm.FunctionCallOutput(call_id="early_visit", name="book_site_visit", output="Visit booked for Friday", is_error=False))
            ctx.add_message(role="assistant", content=f"అసిస్టెంట్ సమాధానం {i}: శుక్రవారం విజిట్ బుక్ చేశాము.")
        elif i == 12:
            ctx.items.append(llm.FunctionCall(call_id="late_pricing", name="get_pricing", arguments='{}'))
            ctx.items.append(llm.FunctionCallOutput(call_id="late_pricing", name="get_pricing", output="1.25 Cr", is_error=False))
            ctx.add_message(role="assistant", content=f"అసిస్టెంట్ సమాధానం {i}: ధర కోటి ఇరవై ఐదు లక్షలు.")
        else:
            ctx.add_message(role="assistant", content=f"అసిస్టెంట్ సమాధానం {i}: మరిన్ని వివరాలు ఇస్తున్నాను.")

    with patch.object(Agent.default, "llm_node") as mock_llm_node:
        captured_ctx = []
        async def fake_node(ag, chat_ctx, tools, model_settings):
            captured_ctx.append(chat_ctx)
            yield "సరే అండి, వివరాలన్నీ మీ వాట్సాప్ కి పంపిస్తాను."
        mock_llm_node.side_effect = fake_node

        chunks = []
        async for chunk in agent.llm_node(ctx, [], MagicMock()):
            chunks.append(chunk)

        assert len(chunks) > 0
        assert "వాట్సాప్ కి పంపిస్తాను" in "".join(chunks)

        # Context pruning verification:
        assert len(captured_ctx) == 1
        pruned_items = captured_ctx[0].items

        # 1. Config update is kept
        assert any(isinstance(it, llm.AgentConfigUpdate) or getattr(it, "type", None) == "agent_config_update" for it in pruned_items)

        # 2. System summary of earlier conversation is present
        system_msgs = [it.text_content for it in pruned_items if getattr(it, "role", None) == "system"]
        assert len(system_msgs) >= 2
        summary_msg = system_msgs[1]
        assert "మునుపటి సంభాషణ సారాంశం" in summary_msg

        # 3. Exactly 8 user turns retained
        user_msgs = [it for it in pruned_items if getattr(it, "role", None) == "user"]
        assert len(user_msgs) == 8

        # 4. Late function call & output are kept together
        assert any(getattr(it, "call_id", None) == "late_pricing" and (isinstance(it, llm.FunctionCall) or getattr(it, "type", None) == "function_call") for it in pruned_items)
        assert any(getattr(it, "call_id", None) == "late_pricing" and (isinstance(it, llm.FunctionCallOutput) or getattr(it, "type", None) == "function_call_output") for it in pruned_items)

        # 5. Early function call & output were dropped together
        assert not any(getattr(it, "call_id", None) == "early_visit" for it in pruned_items)


@pytest.mark.asyncio
async def test_llm_node_error_fallback(agent_setup):
    """When custom logic or target node raises an exception, llm_node falls back to default node."""
    from livekit.agents import llm
    agent, tracker = agent_setup

    ctx = llm.ChatContext()
    ctx.add_message(role="system", content="System instructions")
    ctx.add_message(role="user", content="నమస్తే అండి")

    with patch("agent.main.prune_chat_context", side_effect=ValueError("Unexpected pruning error")):
        # Ensure >12 turns to trigger prune_chat_context
        for i in range(14):
            ctx.add_message(role="user", content=f"Turn {i}")

        with patch.object(Agent.default, "llm_node") as mock_def_llm:
            async def fallback_node(ag, chat_ctx, tools, model_settings):
                yield "ఫాల్బ్యాక్ సక్సెస్ అయింది."
            mock_def_llm.side_effect = fallback_node

            chunks = []
            async for chunk in agent.llm_node(ctx, [], MagicMock()):
                chunks.append(chunk)

            assert chunks == ["ఫాల్బ్యాక్ సక్సెస్ అయింది."]


@pytest.mark.asyncio
async def test_llm_node_says_nothing_fixed_when_all_fail(agent_setup):
    """When even default llm_node fails, llm_node yields apology Telugu text instead of going silent."""
    from livekit.agents import llm
    agent, tracker = agent_setup

    ctx = llm.ChatContext()
    ctx.add_message(role="system", content="System instructions")
    ctx.add_message(role="user", content="నమస్తే అండి")

    with patch.object(Agent.default, "llm_node", side_effect=RuntimeError("Total LLM provider outage")):
        chunks = []
        async for chunk in agent.llm_node(ctx, [], MagicMock()):
            chunks.append(chunk)

        assert chunks == []  # no fixed apology line: every word comes from the LLM




@pytest.mark.asyncio
async def test_filter_passes_the_opening_phrase_through_before_the_sentence_ends():
    from agent.main import filter_tts_chunks

    async def rest():
        yield "మా దగ్గర టూ బీహెచ్కే ఫ్లాట్లు ఉన్నాయి. "

    out = [c async for c in filter_tts_chunks("ఓ, మంచిదండి, ", rest())]
    spoken = "".join(out)
    assert "మంచిదండి" in spoken and "ఫ్లాట్లు ఉన్నాయి." in spoken
    assert out[0].strip() != "ఓ, మంచిదండి,"


@pytest.mark.asyncio
async def test_tts_node_keeps_telugu_voice_for_telugu_script_even_if_caller_language_en(agent_setup):
    """Turn 6 regression: even if caller spoke short English earlier, Telugu LLM output must stay on Telugu TTS."""
    from types import SimpleNamespace

    agent, _ = agent_setup
    agent._caller_language = "en-IN"
    agent.language_mode = "en-IN"
    agent.speech_language = {"lang": "te-IN"}
    agent.telugu_voice = None

    class FakeStream:
        def __init__(self):
            self.push_text = MagicMock()
            self.end_input = MagicMock()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def __aiter__(self):
            async def _gen():
                frame = rtc.AudioFrame(data=b"\x00" * 320, sample_rate=8000, num_channels=1, samples_per_channel=160)
                yield MagicMock(frame=frame)

            return _gen()

    fake_stream = FakeStream()
    fake_tts = MagicMock()
    fake_tts.provider = "Cartesia"
    fake_tts._opts = SimpleNamespace(language="te", voice="cf061d8b-a752-4865-81a2-57570a6e0565", model="sonic-3")
    fake_tts.capabilities.streaming = True
    fake_tts.update_options = MagicMock()
    fake_tts.stream.return_value = fake_stream

    class ReadOnlyActivity:
        @property
        def tts(self):
            return fake_tts

        def _resolve_expressive_options(self):
            return None

        session = MagicMock()

    activity = ReadOnlyActivity()
    activity.stt = None

    async def telugu_reply():
        yield "అవునండి, నేను ఆ డీటెయిల్స్ నోట్ చేసుకుంటాను."

    with patch.object(agent, "_get_activity_or_raise", return_value=activity):
        frames = [f async for f in agent.tts_node(telugu_reply(), MagicMock())]

    assert len(frames) == 1
    fake_tts.update_options.assert_not_called()
    assert agent.speech_language["lang"] == "te-IN"


@pytest.mark.asyncio
async def test_tts_node_handles_non_cartesia_language_without_assigning_readonly_activity_tts(agent_setup):
    """Turn 7-14 regression: AgentActivity.tts has no setter; non-Cartesia switch must not raise AttributeError."""
    from types import SimpleNamespace

    agent, _ = agent_setup
    agent.language_mode = "ta-IN"
    agent.speech_language = {"lang": "te-IN"}
    agent.telugu_voice = None

    class FakeStream:
        def __init__(self):
            self.push_text = MagicMock()
            self.end_input = MagicMock()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def __aiter__(self):
            async def _gen():
                frame = rtc.AudioFrame(data=b"\x00" * 320, sample_rate=8000, num_channels=1, samples_per_channel=160)
                yield MagicMock(frame=frame)

            return _gen()

    cartesia_tts = MagicMock()
    cartesia_tts.provider = "Cartesia"
    cartesia_tts._opts = SimpleNamespace(language="te", sample_rate=8000, voice="ramya", model="sonic-3.6")
    cartesia_tts.capabilities.streaming = True
    cartesia_tts.stream.return_value = FakeStream()
    cartesia_tts.update_options.return_value = None

    class ReadOnlyActivity:
        @property
        def tts(self):
            return cartesia_tts

        def _resolve_expressive_options(self):
            return None

        session = MagicMock()

    activity = ReadOnlyActivity()
    activity.stt = None

    async def tamil_reply():
        yield "வணக்கம் ஐயா, உங்கள் விவரங்களை குறித்துக் கொண்டேன்."

    with patch.object(agent, "_get_activity_or_raise", return_value=activity):
        frames = [f async for f in agent.tts_node(tamil_reply(), MagicMock())]

    assert len(frames) == 1
    cartesia_tts.stream.assert_called_once()
    cartesia_tts.update_options.assert_not_called()


@pytest.mark.asyncio
async def test_llm_node_ignores_short_english_or_stray_indic_script_noise(agent_setup):
    from livekit.agents import llm

    agent, _ = agent_setup
    agent.language_mode = "te-IN"

    async def run_turn(text: str):
        ctx = llm.ChatContext()
        ctx.add_message(role="user", content=text)
        await agent.on_user_turn_completed(ctx, ctx.items[-1])

        async def fake_super(*args, **kwargs):
            yield "ok"

        with patch.object(Agent.default, "llm_node", side_effect=fake_super):
            return [chunk async for chunk in agent.llm_node(ctx, [], MagicMock())]

    await run_turn("Thank you")
    assert agent.language_mode == "te-IN"
    assert getattr(agent, "_caller_language", None) is None

    await run_turn("Joslin Ahmed ஐயா")
    assert agent.language_mode == "te-IN"
    assert getattr(agent, "_caller_language", None) is None

    await run_turn("Can you please speak in English?")
    assert agent.language_mode == "en-IN"
    assert agent._caller_language == "en-IN"

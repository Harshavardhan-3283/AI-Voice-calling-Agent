"""Tests for the natural greeting pause and lead identity verification flow.

Verifies that on outbound calls with a lead name:
1. The greeting is split into an opener question ("నమస్తే అండి, {lead_name} గారేనా?")
   and an introduction remainder ("నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని...").
2. The agent pauses naturally after the opener question to let the caller respond.
3. On Turn 1:
   - If the caller confirms ("హా", "అవునండి", "నేనే", "చెప్పండి", "Yes"),
     the agent delivers the introduction, recording notice, and call purpose.
   - If the caller asks who is calling ("ఎవరు మీరు?"),
     the agent introduces itself and asks to speak with the lead.
   - If the caller says wrong number ("రాంగ్ నంబర్"),
     the agent apologizes politely and ends the call.
"""

import asyncio
import pytest
from livekit.agents import llm
from unittest.mock import AsyncMock, MagicMock

from agent.main import (
    TeluguVoiceAgent,
    get_greeting_text,
    get_identity_response,
    get_wrong_number_response,
    is_asking_identity_phrase,
    is_wrong_number_phrase,
    split_greeting_text,
)


def test_split_greeting_text_outbound_telugu():
    ctx = {
        "lead_name": "సాయి గగన్",
        "lead_source": "website",
        "company_name": "ఆరుణ్య డెవలపర్స్",
        "agent_name": "మాయ",
        "project": "వెన్నెల హైట్స్",
        "direction": "outbound",
        "language_mode": "te-IN",
    }
    greeting = get_greeting_text(ctx)
    opener, intro = split_greeting_text(greeting, ctx)

    assert opener == "నమస్తే అండి, సాయి గగన్ గారేనా?"
    assert intro is not None
    assert "నేను ఆరుణ్య డెవలపర్స్ నుంచి మాయ, ఏఐ అసిస్టెంట్ని." in intro
    assert "వెన్నెల హైట్స్" in intro


def test_split_greeting_text_with_gare_na_andi():
    ctx = {
        "lead_name": "సాయి గగన్",
        "lead_source": "website",
        "direction": "outbound",
    }
    greeting = "నమస్తే అండి, సాయి గగన్ గారేనా అండి? నేను ఆరుణ్య డెవలపర్స్ నుంచి మాయ, ఏఐ అసిస్టెంట్ని. రెండు నిమిషాలు మాట్లాడొచ్చా అండి?"
    opener, intro = split_greeting_text(greeting, ctx)

    assert opener == "నమస్తే అండి, సాయి గగన్ గారేనా అండి?"
    assert intro is not None
    assert "నేను ఆరుణ్య డెవలపర్స్ నుంచి మాయ, ఏఐ అసిస్టెంట్ని." in intro


def test_split_greeting_text_multilingual():
    # Kannada
    ctx_kn = {
        "lead_name": "ಸಾಯಿ ಗಗನ್",
        "lead_source": "website",
        "company_name": "ಆರುಣ್ಯ ಡೆವಲಪರ್ಸ್",
        "agent_name": "ಮಾಯಾ",
        "project": "ವೆನ್ನೆಲ ಹೈಟ್ಸ್",
        "direction": "outbound",
        "language_mode": "kn-IN",
    }
    g_kn = get_greeting_text(ctx_kn)
    op_kn, in_kn = split_greeting_text(g_kn, ctx_kn)
    assert op_kn == "ನಮಸ್ಕಾರ, ಸಾಯಿ ಗಗನ್ ಅವರೇ?"
    assert in_kn is not None
    assert "ನಾನು ಆರುಣ್ಯ ಡೆವಲಪರ್ಸ್ ಇಂದ ಮಾಯಾ, ಎಐ ಅಸಿಸ್ಟೆಂಟ್." in in_kn

    # Hindi
    ctx_hi = {
        "lead_name": "साई गगन",
        "lead_source": "website",
        "company_name": "आरुण्या डेवलपर्स",
        "agent_name": "माया",
        "project": "वेन्नेला हाइट्स",
        "direction": "outbound",
        "language_mode": "hi-IN",
    }
    g_hi = get_greeting_text(ctx_hi)
    op_hi, in_hi = split_greeting_text(g_hi, ctx_hi)
    assert op_hi == "नमस्ते, क्या मैं साई गगन जी से बात कर रही हूँ?"
    assert in_hi is not None
    assert "एआई असिस्टेंट" in in_hi

    # English
    ctx_en = {
        "lead_name": "Sai Gagan",
        "lead_source": "website",
        "company_name": "Arunya Developers",
        "agent_name": "Maya",
        "project": "Vennela Heights",
        "direction": "outbound",
        "language_mode": "en-IN",
    }
    g_en = get_greeting_text(ctx_en)
    op_en, in_en = split_greeting_text(g_en, ctx_en)
    assert op_en == "Hello, is this Sai Gagan?"
    assert in_en is not None
    assert "AI assistant from Arunya Developers" in in_en


def test_split_greeting_text_inbound_not_split():
    ctx_inbound = {
        "lead_name": "సాయి గగన్",
        "lead_source": "inbound_call",
        "direction": "inbound",
        "language_mode": "te-IN",
    }
    greeting = get_greeting_text(ctx_inbound)
    opener, intro = split_greeting_text(greeting, ctx_inbound)
    assert opener == greeting
    assert intro is None


def test_split_greeting_text_callback_not_split():
    ctx_callback = {
        "lead_name": "సాయి గగన్",
        "lead_source": "callback_request",
        "call_type": "callback",
        "direction": "outbound",
        "language_mode": "te-IN",
    }
    greeting = get_greeting_text(ctx_callback)
    opener, intro = split_greeting_text(greeting, ctx_callback)
    assert opener == greeting
    assert intro is None


def test_split_greeting_text_generic_customer_name_not_split():
    ctx_generic = {
        "lead_name": "కస్టమర్",
        "lead_source": "website",
        "direction": "outbound",
        "language_mode": "te-IN",
    }
    greeting = get_greeting_text(ctx_generic)
    opener, intro = split_greeting_text(greeting, ctx_generic)
    assert opener == greeting
    assert intro is None


def test_is_wrong_number_phrase():
    assert is_wrong_number_phrase("రాంగ్ నెంబర్ అండి")
    assert is_wrong_number_phrase("తప్పు నంబర్ వచ్చింది")
    assert is_wrong_number_phrase("నేను కాదు వేరే వాళ్ళు")
    assert is_wrong_number_phrase("wrong number")
    assert is_wrong_number_phrase("sorry not me")
    assert is_wrong_number_phrase("ರಾಂಗ್ ನಂಬರ್")
    assert is_wrong_number_phrase("रॉन्ग नंबर")

    assert not is_wrong_number_phrase("హా అవునండి నేనే")
    assert not is_wrong_number_phrase("చెప్పండి")


def test_is_asking_identity_phrase():
    assert is_asking_identity_phrase("ఎవరు మీరు?")
    assert is_asking_identity_phrase("మీరు ఎవరు మాట్లాడేది?")
    assert is_asking_identity_phrase("ఎక్కడి నుంచి కాల్ చేస్తున్నారు?")
    assert is_asking_identity_phrase("who is this?")
    assert is_asking_identity_phrase("who's calling please")
    assert is_asking_identity_phrase("ಯಾರು ನೀವು?")
    assert is_asking_identity_phrase("कौन बोल रहा है?")

    assert not is_asking_identity_phrase("హా అవునండి")
    assert not is_asking_identity_phrase("నేనేనండి సాయి గగన్")


@pytest.mark.asyncio
async def test_agent_turn1_confirmation_speaks_intro():
    """Verify that when caller confirms their name, agent delivers pending introduction."""
    agent = TeluguVoiceAgent(
        instructions="Test prompt",
        call_id="call-test-1",
        api_client=AsyncMock(),
        echo_guard=MagicMock(),
        tracker=MagicMock(),
        safety_manager=MagicMock(),
        session_ref=lambda: None,
    )
    agent.echo_guard.is_truly_empty.return_value = False

    intro = "నేను ఆరుణ్య డెవలపర్స్ నుంచి మాయ, ఏఐ అసిస్టెంట్ని. ఈ కాల్ నాణ్యత కోసం రికార్డ్ చేయబడుతుంది అండి. రెండు నిమిషాలు మాట్లాడొచ్చా అండి?"
    agent.set_pending_intro(
        intro=intro,
        lead_name="సాయి గగన్",
        company_name="ఆరుణ్య డెవలపర్స్",
        agent_name="మాయ",
        language_mode="te-IN",
        has_recording=True,
    )

    # Simulate ChatContext with user saying "హా, అవునండి"
    user_msg = MagicMock()
    user_msg.type = "message"
    user_msg.role = "user"
    user_msg.text_content = "హా, అవునండి"

    chat_ctx = MagicMock()
    chat_ctx.items = [user_msg]

    chunks = []
    async for chunk in agent.llm_node(chat_ctx, [], MagicMock()):
        chunks.append(chunk)

    assert len(chunks) == 1
    assert chunks[0] == intro
    assert agent.pending_identity_confirmation is False


@pytest.mark.asyncio
async def test_agent_turn1_wrong_number_apologizes_and_ends_call():
    """Verify that when caller says wrong number, agent apologizes and ends call."""
    safety_mgr = MagicMock()
    safety_mgr.end_call_fnc = AsyncMock()

    agent = TeluguVoiceAgent(
        instructions="Test prompt",
        call_id="call-test-2",
        api_client=AsyncMock(),
        echo_guard=MagicMock(),
        tracker=MagicMock(),
        safety_manager=safety_mgr,
        session_ref=lambda: None,
    )
    agent.echo_guard.is_truly_empty.return_value = False

    intro = "నేను ఆరుణ్య డెవలపర్స్ నుంచి మాయ, ఏఐ అసిస్టెంట్ని. రెండు నిమిషాలు మాట్లాడొచ్చా అండి?"
    agent.set_pending_intro(
        intro=intro,
        lead_name="సాయి గగన్",
        company_name="ఆరుణ్య డెవలపర్స్",
        agent_name="మాయ",
        language_mode="te-IN",
    )

    user_msg = MagicMock()
    user_msg.type = "message"
    user_msg.role = "user"
    user_msg.text_content = "రాంగ్ నెంబర్ అండి, నేను సాయి గగన్ కాదు"

    chat_ctx = MagicMock()
    chat_ctx.items = [user_msg]

    chunks = []
    async for chunk in agent.llm_node(chat_ctx, [], MagicMock()):
        chunks.append(chunk)

    assert len(chunks) == 1
    assert "తప్పు నంబర్" in chunks[0]
    await asyncio.sleep(0.01)
    safety_mgr.end_call_fnc.assert_called_with("wrong_number")


@pytest.mark.asyncio
async def test_agent_turn1_who_is_this_explains_and_asks_for_lead():
    """Verify that when caller asks who is calling, agent introduces itself and asks for lead."""
    agent = TeluguVoiceAgent(
        instructions="Test prompt",
        call_id="call-test-3",
        api_client=AsyncMock(),
        echo_guard=MagicMock(),
        tracker=MagicMock(),
        safety_manager=MagicMock(),
        session_ref=lambda: None,
    )
    agent.echo_guard.is_truly_empty.return_value = False

    intro = "నేను ఆరుణ్య డెవలపర్స్ నుంచి మాయ, ఏఐ అసిస్టెంట్ని. రెండు నిమిషాలు మాట్లాడొచ్చా అండి?"
    agent.set_pending_intro(
        intro=intro,
        lead_name="సాయి గగన్",
        company_name="ఆరుణ్య డెవలపర్స్",
        agent_name="మాయ",
        language_mode="te-IN",
        has_recording=True,
    )

    user_msg = MagicMock()
    user_msg.type = "message"
    user_msg.role = "user"
    user_msg.text_content = "ఎవరు మీరు? ఎక్కడి నుంచి కాల్ చేశారు?"

    chat_ctx = MagicMock()
    chat_ctx.items = [user_msg]

    chunks = []
    async for chunk in agent.llm_node(chat_ctx, [], MagicMock()):
        chunks.append(chunk)

    assert len(chunks) == 1
    assert "ఆరుణ్య డెవలపర్స్" in chunks[0]
    assert "సాయి గగన్ గారితో మాట్లాడొచ్చా అండి?" in chunks[0]

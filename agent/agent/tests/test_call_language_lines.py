"""An English (or any non-Telugu) call never hears Telugu from the system or the 'AI assistant' label."""

import asyncio

import pytest
from agent.main import get_greeting_text, strip_ai_label
from agent.safety import CallSafetyManager
from agent.spoken_lines import SILENCE_CHECK_INSTRUCTION, has_said_goodbye, mentions_recording_notice


def test_goodbye_detection_in_english_and_telugu():
    assert has_said_goodbye("Okay, thank you. Have a good day.")
    assert has_said_goodbye("సరే అండి, ధన్యవాదాలు.")
    assert not has_said_goodbye("When would you like to visit?")


def test_old_saved_greetings_lose_the_ai_label():
    assert strip_ai_label("నమస్తే అండి, రవి గారేనా? నేను ఆరుణ్య నుంచి మాయ, ఏఐ అసిస్టెంట్ని. మాట్లాడొచ్చా?") == (
        "నమస్తే అండి, రవి గారేనా? నేను ఆరుణ్య నుంచి మాయ మాట్లాడుతున్నాను. మాట్లాడొచ్చా?"
    )
    assert strip_ai_label("Hello, I am Gagan, an AI assistant from Simplilearn. Could we talk?") == (
        "Hello, I am Gagan from Simplilearn. Could we talk?"
    )


def test_saved_telugu_greeting_with_ai_label_is_rewritten():
    ctx = {
        "lead_name": "రవి",
        "lead_source": "website",
        "direction": "outbound",
        "language_mode": "te-IN",
        "agent_name": "మాయ",
        "company_name": "ఆరుణ్య",
        "greeting_templates": {"default": "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని."},
    }
    assert get_greeting_text(ctx) == "నమస్తే అండి, రవి గారేనా? నేను ఆరుణ్య నుంచి మాయ మాట్లాడుతున్నాను."


def test_english_greeting_says_name_and_company_only():
    ctx = {"lead_name": "Ravi", "lead_source": "website", "direction": "outbound", "language_mode": "en-IN",
           "agent_name": "Gagan", "company_name": "Simplilearn", "project": "Data Science"}
    greeting = get_greeting_text(ctx)
    assert "I am Gagan from Simplilearn." in greeting
    assert "AI" not in greeting


def test_language_without_its_own_greeting_gets_english_not_telugu():
    ctx = {"lead_name": "Ravi", "lead_source": "website", "direction": "outbound", "language_mode": "gu-IN",
           "agent_name": "Gagan", "company_name": "Simplilearn", "project": "Data Science",
           "greeting_templates": {"default": "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}."}}
    greeting = get_greeting_text(ctx)
    assert greeting.startswith("Hello, is this ") and "I am Gagan from Simplilearn." in greeting
    assert not any(0x0C00 <= ord(c) <= 0x0C7F for c in greeting)


@pytest.mark.asyncio
async def test_silence_check_is_an_instruction_to_the_llm():
    spoken: list[str] = []

    async def say(text: str) -> None:
        spoken.append(text)

    async def end(reason: str) -> None:
        pass

    manager = CallSafetyManager(
        call_id="c", say_fnc=say, end_call_fnc=end, silence_timeout=0.05, max_call_seconds=10.0,
    )
    manager.start()
    await asyncio.sleep(0.08)
    manager.stop()
    # An instruction to the LLM, which asks in the call's language: no fixed sentence
    assert spoken == [SILENCE_CHECK_INSTRUCTION]


@pytest.mark.asyncio
async def test_tool_confirmations_quote_no_telugu_in_an_english_call():
    from unittest.mock import AsyncMock

    from agent.tools import create_call_tools

    api = AsyncMock()
    tools = create_call_tools(call_id="c1", api_client=api, language_fn=lambda: "en-IN")
    by_name = {t.info.name if hasattr(t, "info") else t.__name__: t for t in tools}
    result = await by_name["send_on_whatsapp"](item="location")
    assert "WhatsApp" in result and "location details" in result
    assert not any(0x0C00 <= ord(c) <= 0x0C7F for c in result)

    te_tools = create_call_tools(call_id="c2", api_client=api)  # default: Telugu call, unchanged wording
    te_by_name = {t.info.name if hasattr(t, "info") else t.__name__: t for t in te_tools}
    assert "కాల్ ముగిసిన వెంటనే" in await te_by_name["send_on_whatsapp"](item="location")


def test_recording_notice_is_found_in_the_llm_words():
    assert mentions_recording_notice("This call is being recorded for quality.")
    assert mentions_recording_notice("ఈ కాల్ నాణ్యత కోసం రికార్డ్ చేయబడుతుంది అండి.")
    assert not mentions_recording_notice("Shall we book a visit?")


@pytest.mark.asyncio
async def test_rejection_apology_is_written_by_the_llm_in_the_caller_language():
    from unittest.mock import MagicMock

    from agent.call_stream.fakes import END_REPLY, ScriptedFakeLLM
    from agent.call_stream.session import CallStreamSession
    from agent.spoken_lines import REJECTION_INSTRUCTIONS, rejection_prompt

    assert set(REJECTION_INSTRUCTIONS) == {"busy", "unknown_number", "dnc", "no_profile"}
    assert "hi-IN" in rejection_prompt("busy", "hi-IN")
    session = CallStreamSession(ws=MagicMock(), llm_provider=ScriptedFakeLLM(), tts_provider=MagicMock())
    assert await session._rejection_words("dnc", "te-IN") == END_REPLY  # the (fake) LLM's words, not a fixed line
    # Without an LLM the caller hears silence, never a fixed sentence
    assert await CallStreamSession(ws=MagicMock(), tts_provider=MagicMock())._rejection_words("busy", "te-IN") == ""

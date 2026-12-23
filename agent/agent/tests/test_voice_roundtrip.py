"""Offline regressions for the 8 kHz bilingual voice evaluation."""
from types import SimpleNamespace

import pytest
from agent.evals.run import build_test_context, format_system_prompt
from agent.evals.voice_roundtrip import company_words_match
from agent.language_controller import LanguageController
from agent.main import EchoGuard, TeluguVoiceAgent, retry_empty_turn, spoken_name_spellings
from agent.providers.cartesia import call_voice, voice_for_cartesia_language
from agent.training_grounding import extract_prompt_facts, project_fact_answer, validate_response_claims
from livekit.agents import Agent, llm


@pytest.fixture
def facts():
    context = build_test_context()
    prompt = format_system_prompt(context)
    assert context["project_facts"] in prompt
    return extract_prompt_facts(prompt)


def test_language_from_transliterated_audio():
    controller = LanguageController(primary_language="te-IN")
    assert not controller.process_caller_turn("ఇంగ్లీష్ మీడియం స్కూల్ ఉందా?").switched
    assert controller.process_caller_turn("కెన్ యు ఎక్స్ప్లెయిన్ ఇన్ ఇంగ్లీష్ ప్లీజ్?").active_language == "en-IN"
    assert controller.process_caller_turn("Telugulo cheppandi, booking amount entha?").active_language == "te-IN"


def test_demo_voice_scope(monkeypatch):
    monkeypatch.delenv("NODE_ENV", raising=False)
    monkeypatch.setenv("TTS_PROVIDER", "cartesia")
    for name in ("CARTESIA_VOICE_TE", "CARTESIA_VOICE"):
        monkeypatch.delenv(name, raising=False)
    context = dict(build_test_context(), tenant_id="00000000-0000-0000-0000-000000000001")
    default = "kavitha_te_conversation"
    assert call_voice(context, default) == "vennela_te"
    assert call_voice(context, "divya") == "divya"
    assert call_voice(dict(context, tenant_id="another"), default) == default
    assert call_voice(dict(context, project="Other"), default) == default
    assert voice_for_cartesia_language("en", "vennela_te") == voice_for_cartesia_language("en")
    monkeypatch.setenv("CARTESIA_VOICE_TE", "divya")
    assert call_voice(context, default) == default


def test_company_word_check_preserves_telugu_vowels():
    name = "ఆరుణ్య డెవలపర్స్"
    assert company_words_match(name, "నేను ఆరుణ్య, డెవలపర్స్ నుంచి")
    assert not company_words_match(name, "నేను ఆరణ్య డెవలపర్స్ నుంచి")
    assert not company_words_match(name, "నేను ఆరుణ డెవలపర్స్ నుంచి")


@pytest.mark.asyncio
async def test_information_turns_skip_generation_but_actions_still_run(monkeypatch):
    context = build_test_context()
    prompt = format_system_prompt(context)
    worker = TeluguVoiceAgent(prompt, "test", None, EchoGuard(), None, None, None, context=context)
    calls = []

    async def generate(*args):
        calls.append(1)
        yield "handled by tools"

    monkeypatch.setattr(Agent.default, "llm_node", generate)
    chat = llm.ChatContext()
    chat.add_message(role="system", content=prompt)
    for question, expected in [
        ("2BHK స్టార్టింగ్ ప్రైస్ ఎంత?", "95 lakh"),
        ("నా బడ్జెట్ 85 లక్షలే అండి. ఆ రేటుకి వస్తుందా?", "ఎక్కువ"),
        ("Explain in English. Is parking included?", "verify"),
        ("Telugulo cheppandi. Booking amount entha? Ippude book cheyakandi.", "5 lakh"),
    ]:
        worker.language_controller.process_caller_turn(question)
        chat.add_message(role="user", content=question)
        reply = "".join([chunk async for chunk in worker.llm_node(chat, [], None)])
        assert expected in reply and not calls
        assert validate_response_claims(
            reply, worker._training_spec, language=worker.language_mode, caller_text=question,
            active_offering=worker._last_flat_type,
        ).approved
        chat.add_message(role="assistant", content=reply)
    chat.add_message(role="user", content="Book a site visit and send the 2 BHK price.")
    assert [chunk async for chunk in worker.llm_node(chat, [], None)] == ["handled by tools"]
    assert calls == [1]


def test_no_price_inference_across_projects_or_from_caller_budget(facts):
    assert project_fact_answer("2 BHK price?", facts, "en-IN") != project_fact_answer("3 BHK price?", facts, "en-IN")
    assert project_fact_answer("2 BHK price?", "", "en-IN") is None
    assert project_fact_answer("2 BHK price?", facts + "\n2 BHK price 45 lakh to 55 lakh", "en-IN") is None
    assert project_fact_answer("Compare 2 BHK and 3 BHK prices", facts, "en-IN") is None
    assert project_fact_answer("Stop calling, remove my number. 2 BHK price?", facts, "en-IN") is None


def test_price_range_and_no_pitch(facts):
    question = "2BHK స్టార్టింగ్ ప్రైస్ ఎంత?"
    reply = "ధర తొంభై ఐదు లక్షల నుంచి కోటి ఐదు లక్షల వరకు ఉంటుంది."
    result = validate_response_claims(reply + " సైట్ విజిట్ కి ఎప్పుడు వస్తారు?", facts, caller_text=question, language="te-IN")
    assert result.approved and result.spoken == reply
    for price in ("ఎనభై ఐదు లక్షల", "1.55 కోట్ల", "5 లక్షల"):
        bad = validate_response_claims(f"ప్రైస్ {price} నుంచి.", facts, caller_text=question, language="te-IN")
        assert bad.blocked and "95 lakh" in bad.spoken


def test_customer_budget_is_not_inventory(facts):
    result = validate_response_claims(
        "85 లక్షలకు వస్తుంది.", facts, language="te-IN", active_offering="2 BHK",
        caller_text="నా బడ్జెట్ 85 లక్షలే అండి, ఆ రేటుకి వస్తుందా?",
    )
    assert result.blocked and "95 lakh" in result.spoken and "ఎక్కువ" in result.spoken


def test_fee_and_parking(facts):
    for fee in ("పదిహేను వేలు", "95 లక్షలు"):
        assert validate_response_claims(f"బుకింగ్ అమౌంట్ {fee}.", facts).blocked
    assert validate_response_claims("బుకింగ్ అమౌంట్ 5 లక్షలు అండి.", facts).approved
    result = validate_response_claims(
        "Booking confirmed.", facts, language="te-IN",
        caller_text="Telugulo cheppandi, booking amount entha? Ippude book cheyakandi.",
    )
    assert result.blocked and "5 lakh" in result.spoken and "వివరాలు మాత్రమే" in result.spoken
    for claim in ("Parking is included.", "Parking is extra."):
        assert validate_response_claims(claim, facts, language="en-IN").blocked
    assert validate_response_claims("Parking is included.", "Parking is included in the price.").approved


def test_booking_fee_excludes_possession_year_but_not_alternative_fees():
    facts = build_test_context("S26")["project_facts"]
    question = "What is the booking amount?"
    assert "2 lakh" in project_fact_answer(question, facts, "en-IN")
    ambiguous = "Booking amount 2 lakh, or 3 lakh for a larger flat."
    assert "2 lakh" not in project_fact_answer(question, ambiguous, "en-IN")


@pytest.mark.asyncio
async def test_retry_only_empty_no_tool_replay():
    attempts = []

    async def generate():
        attempts.append(1)
        if len(attempts) == 2:
            yield "Hello"

    assert [c async for c in retry_empty_turn(generate, lambda: True, "en-IN")] == ["Hello"]
    tool = SimpleNamespace(delta=SimpleNamespace(content=None, tool_calls=["visit"]))

    async def invoke():
        yield tool

    assert [c async for c in retry_empty_turn(invoke, lambda: True, "en-IN")] == [tool]
    assert not [c async for c in retry_empty_turn(generate, lambda: False, "en-IN")]
    assert [c async for c in retry_empty_turn(generate, lambda: True, "te-IN")]
    goodbye = [c async for c in retry_empty_turn(generate, lambda: True, "te-IN", "ఇప్పటికి ఇంతే అండి")]
    assert len(goodbye) == 1 and "ధన్యవాదాలు" in goodbye[0]


@pytest.mark.asyncio
async def test_brand_pronunciation_is_call_specific(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    context = {"company_name": "Demo", "company_name_pronunciation_te": "డెమో"}
    assert await spoken_name_spellings(context) == {"Demo": "డెమో"}
    assert await spoken_name_spellings({"company_name": "Demo"}) == {}

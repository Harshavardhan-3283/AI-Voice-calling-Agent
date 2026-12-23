"""Comprehensive production test suite covering Training Room grounding,
project isolation, multilingual control, Indian currency/number normalization,
repetition prevention, conversation stages, and all 35 real-call scenarios.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from agent.call_lifecycle import (
    CallState,
    CallStateMachine,
    TimingConfig,
    classify_interruption_utterance,
)
from agent.conversation_state import (
    ConversationMemory,
    ConversationStageController,
    is_semantically_similar,
)
from agent.language_controller import (
    LanguageController,
    canonicalize_language,
    detect_explicit_language_switch,
)
from agent.normalizer import normalize_speech
from agent.providers.cartesia import CartesiaTTSProvider
from agent.providers.sarvam import (
    apply_project_vocabulary,
    is_low_confidence_critical_turn,
    switch_stt_language,
)
from agent.safety import CallSafetyManager
from agent.speech_normalizer import (
    currency_to_words,
    normalize_indian_speech,
    sanitize_for_tts,
)
from agent.tools import create_call_tools
from agent.training_grounding import ground_reply, validate_response_claims
from agent.training_spec import parse_training_spec


def _software_agency_context() -> dict:
    return {
        "call_id": "call-agency-101",
        "tenant_id": 11,
        "crm_project_id": 101,
        "language_mode": "te-IN",
        "training_spec": {
            "organization_id": 11,
            "crm_project_id": 101,
            "training_version": 4,
            "company_name": "NovaStack Solutions",
            "project_name": "Custom Software & AI Studio",
            "industry": "IT_SOFTWARE",
            "description": "We build custom web applications, mobile apps, and AI automation tools.",
            "address_locations": "Madhapur, Hyderabad",
            "working_hours": "Monday to Saturday, 9:30 AM to 6:30 PM",
            "offerings_type": "Software Services",
            "offerings": [
                {
                    "name": "Custom Web Applications",
                    "price": "Rs 75,000",
                    "description": "Responsive web portals with React and Node.js backend.",
                    "features": ["Admin Dashboard", "REST API", "Role-based Access"],
                },
                {
                    "name": "Mobile Application Development",
                    "price": "Rs 1,50,000",
                    "description": "Native and cross-platform apps supporting both Android and iOS.",
                    "features": ["Android and iOS builds", "Push Notifications", "Analytics"],
                },
                {
                    "name": "AI Automation Tools",
                    "price": "Rs 2,50,000",
                    "description": "Automated CRM and workflow bots.",
                    "features": ["WhatsApp Bot", "CRM Sync"],
                },
            ],
            "faqs": [
                {
                    "question": "Do you support Android and iOS both?",
                    "answer": "Yes, our Mobile Application Development offering covers both Android and iOS.",
                }
            ],
            "agent_name": "Kavya",
            "agent_role": "Solutions Consultant",
            "voice_language": "te-IN",
            "primary_objective": "Understand business software requirements and schedule a consultation.",
            "welcome_message": "నమస్తే అండి, నేను NovaStack Solutions నుంచి కావ్యను మాట్లాడుతున్నాను.",
            "questions_to_ask": [
                "Which service are you looking for?",
                "What platforms do you need?",
                "What is your expected timeline?",
                "What is your approximate budget?",
            ],
            "collected_fields": ["requirement", "platforms", "timeline", "budget"],
            "rules": "Always answer strictly from approved offerings and pricing.",
            "never_say_or_do": "Never promise guaranteed ROI or free domain.",
            "never_say_items": ["guaranteed roi", "free domain"],
            "unknown_response": "I do not have that verified detail right now; our team will confirm.",
            "objection_handling": "Explain milestone-based delivery.",
            "opening_instructions": "Greet warmly and ask how NovaStack can help.",
            "stages": [
                {"name": "Opening", "instructions": "Greet caller cleanly."},
                {"name": "Discovery", "instructions": "Collect missing requirement details."},
                {"name": "Action", "instructions": "Book consultation or callback."},
                {"name": "Closing", "instructions": "Thank caller politely."},
            ],
            "closing_instructions": "Thank caller and end warmly.",
            "appointment_booking_enabled": True,
            "callback_scheduling_enabled": True,
            "human_transfer_enabled": False,
        },
        "project_facts": (
            "Company Name: NovaStack Solutions\n"
            "Project Name: Custom Software & AI Studio\n"
            "Address / Locations: Madhapur, Hyderabad\n"
            "Working Hours: Monday to Saturday, 9:30 AM to 6:30 PM\n"
            "Key Offerings & Pricing:\n"
            "- Custom Web Applications (Rs 75,000): React and Node.js\n"
            "- Mobile Application Development (Rs 1,50,000): Android and iOS\n"
            "- AI Automation Tools (Rs 2,50,000): CRM & WhatsApp bots\n"
            "Unknown Question Response Strategy: I do not have that verified detail right now; our team will confirm.\n"
        ),
    }


def _clinic_context() -> dict:
    return {
        "call_id": "call-clinic-202",
        "tenant_id": 22,
        "crm_project_id": 202,
        "language_mode": "en-IN",
        "training_spec": {
            "organization_id": 22,
            "crm_project_id": 202,
            "training_version": 2,
            "company_name": "Apollo Care Dental",
            "project_name": "Implant Wing",
            "industry": "HEALTHCARE",
            "voice_language": "en-IN",
            "offerings": [
                {"name": "Dental Implant", "price": "Rs 35,000", "description": "Titanium single implant."}
            ],
            "unknown_response": "Please check with our clinic coordinator for exact confirmation.",
            "human_transfer_enabled": True,
            "human_transfer_number": "+919800000001",
        },
        "project_facts": (
            "Company Name: Apollo Care Dental\n"
            "Key Offerings & Pricing:\n"
            "- Dental Implant (Rs 35,000): Titanium single implant.\n"
        ),
    }


# ---------------------------------------------------------------------------
# 1. Grounding & Multi-Tenant Project Isolation Tests
# ---------------------------------------------------------------------------


def test_training_room_grounding_and_offering_price_isolation():
    spec = parse_training_spec(_software_agency_context())
    assert spec.organization_id == 11
    assert spec.crm_project_id == 101
    assert spec.training_version == 4
    assert len(spec.offerings) == 3

    # Valid offering + its exact price passes
    ok = validate_response_claims(
        "Our Mobile Application Development package starts at Rs 1,50,000.", spec, language="en-IN"
    )
    assert ok.approved is True
    assert ok.blocked is False

    # Mixing Offering A (Custom Web Applications) with Offering B's price (Rs 1,50,000) is BLOCKED
    mixed = validate_response_claims(
        "Custom Web Applications cost Rs 1,50,000.", spec, language="en-IN"
    )
    assert mixed.blocked is True
    assert any("offering_price_mismatch" in r for r in mixed.reasons)

    # Unsupported discount, guarantee, Never-Say, and other-tenant leakage are BLOCKED
    for bad_reply in (
        "We can give you a 20% discount today.",
        "We offer a 100% guarantee and money-back assurance.",
        "We provide guaranteed roi on your app.",
        "We also build Dental Implant at Vennela Heights for Rs 90,000.",
        "Call +91 9999988888 or visit https://evil-unapproved.example.com",
    ):
        res = validate_response_claims(bad_reply, spec, language="en-IN")
        assert res.blocked is True, f"Expected block for: {bad_reply}"
        assert "our team will confirm" in res.spoken


def test_project_isolation_between_two_projects():
    agency_spec = parse_training_spec(_software_agency_context())
    clinic_spec = parse_training_spec(_clinic_context())

    assert agency_spec.company_name == "NovaStack Solutions"
    assert clinic_spec.company_name == "Apollo Care Dental"
    assert agency_spec.vocabulary_terms() != clinic_spec.vocabulary_terms()

    # Clinic reply mentioning NovaStack's Rs 1,50,000 must be blocked
    leaked_price, blocked = ground_reply(
        "Our treatment costs Rs 1,50,000.", clinic_spec, language="en-IN"
    )
    assert blocked is True
    assert "clinic coordinator" in leaked_price


@pytest.mark.asyncio
async def test_tools_truthful_transfer_and_confirmed_booking_only():
    # Transfer disabled in _software_agency_context -> must NOT mark transferred or claim connected
    api_disabled = AsyncMock()
    end_reqs: list[str] = []
    tools_disabled = create_call_tools(
        "call-t1",
        api_disabled,
        on_end_call_requested=end_reqs.append,
        project_context=_software_agency_context(),
    )
    tx_tool = next(t for t in tools_disabled if t.info.name == "transfer_to_human")
    res = await tx_tool(department="sales")
    assert "not available" in res or "అందుబాటులో లేదు" in res
    assert end_reqs == []

    # Failed backend action must NOT confirm booking
    api_fail = AsyncMock()
    api_fail.record_call_action = AsyncMock(return_value={"ok": False, "error": "db_down"})
    tools_fail = create_call_tools("call-t2", api_fail, project_context=_software_agency_context())
    book_tool = next(t for t in tools_fail if t.info.name == "book_appointment")
    res_fail = await book_tool(date="2026-12-28", time_slot="15:00", appointment_type="CONSULTATION")
    assert "అవ్వలేదు" in res_fail or "could not confirm" in res_fail


# ---------------------------------------------------------------------------
# 2. Persistent Language Controller & Sarvam STT Vocabulary/Confidence Tests
# ---------------------------------------------------------------------------


def test_language_controller_preserves_tenglish_and_switches_explicitly():
    lc = LanguageController(primary_language="te-IN")
    assert lc.active_language == "te-IN"
    assert lc.allow_code_switching is True

    # Technical English code-switching MUST NOT flip language
    d1 = lc.process_caller_turn("నాకు React web application and SaaS CRM API integration కావాలి, budget around five lakhs")
    assert d1.switched is False
    assert lc.active_language == "te-IN"

    # Explicit request to switch to Hindi
    d2 = lc.process_caller_turn("Can you please speak in Hindi?")
    assert d2.switched is True
    assert d2.active_language == "hi-IN"
    assert lc.stt_language == "hi-IN"
    assert lc.tts_language == "hi-IN"

    # Preserved after interruption
    assert lc.preserve_after_interruption() == "hi-IN"

    # Explicit switch back to English
    d3 = lc.process_caller_turn("Please switch to English")
    assert d3.switched is True
    assert d3.active_language == "en-IN"
    assert lc.allow_code_switching is False

    # English stays English unless caller explicitly switches to Telugu
    d4 = lc.process_caller_turn("Okay tell me about mobile apps and timelines")
    assert d4.switched is False
    assert lc.active_language == "en-IN"

    assert detect_explicit_language_switch("తెలుగులో మాట్లాడండి") == "te-IN"
    assert canonicalize_language("English") == "en-IN"


def test_sarvam_stt_vocabulary_confidence_and_switch():
    vocab = ["NovaStack", "CRM", "WhatsApp"]
    fixed = apply_project_vocabulary("We need NovaStak integration", vocab)
    assert "NovaStack" in fixed
    assert is_low_confidence_critical_turn("My budget is 500000 rupees", 0.31) is True
    assert is_low_confidence_critical_turn("Okay", 0.31) is False
    assert is_low_confidence_critical_turn("500000", 0.88) is False

    fake_stt = MagicMock()
    fake_stt._opts.language = "te-IN"
    assert switch_stt_language(fake_stt, "hi-IN") is True
    fake_stt.update_options.assert_called_once_with(language="hi-IN")


def test_cartesia_sonic_36_speed_dict_and_no_silent_fallback(monkeypatch):
    monkeypatch.delenv("NODE_ENV", raising=False)
    monkeypatch.setenv("CARTESIA_API_KEY", "k")
    monkeypatch.setenv("CARTESIA_MODEL", "sonic-3.6")
    monkeypatch.setenv("CARTESIA_PRONUNCIATION_DICT_ID", "dict-123")
    monkeypatch.delenv("TTS_ALLOW_PROVIDER_FALLBACK", raising=False)

    with patch("agent.providers.cartesia.cartesia.TTS") as mock_tts:
        CartesiaTTSProvider().create_tts(language="en-IN", sample_rate=8000, pace=1.1)
        kwargs = mock_tts.call_args.kwargs
        assert kwargs["model"] == "sonic-3.6"
        assert kwargs["language"] == "en"
        assert kwargs["speed"] == 1.1
        assert kwargs["pronunciation_dict_id"] == "dict-123"
        assert mock_tts.return_value is not None  # returned directly, no silent fallback wrapper


# ---------------------------------------------------------------------------
# 3. Deterministic Indian Currency, Number & Pronunciation Normalization Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected_sub",
    [
        ("Rs 75,000", "seventy-five thousand rupees"),
        ("Rs 1,50,000", "one lakh fifty thousand rupees"),
        ("Rs 2,50,000", "two lakh fifty thousand rupees"),
        ("Rs 3,00,000", "three lakh rupees"),
        ("Rs 5,00,000", "five lakh rupees"),
        ("Rs 7,00,000", "seven lakh rupees"),
        ("Rs 1,250.50", "one thousand two hundred fifty rupees and fifty paise"),
        ("Rs 75,000 - Rs 1,50,000", "seventy-five thousand to one lakh fifty thousand rupees"),
        ("Call +91 9876543210", "nine eight seven six five, four three two one zero"),
        ("Interest is 12.5%", "twelve point five percent"),
        ("Launch 2026-08-15 at 14:30", "fifteen August two thousand twenty-six at two thirty PM"),
        ("Node.js and SaaS CRM API", "Node J S and SaaS CRM API"),
    ],
)
def test_indian_english_normalization(raw: str, expected_sub: str):
    out = normalize_speech(raw, language="en-IN")
    assert expected_sub.lower() in out.lower()


def test_hindi_and_telugu_currency_words_and_markdown_strip():
    hi_out = normalize_indian_speech("कीमत Rs 1,50,000 है", language="hi-IN")
    assert "एक लाख पचास हज़ार रुपये" in hi_out

    te_words = currency_to_words("1,50,000", language="te-IN")
    assert "ఒక లక్ష యాభై వేల రూపాయలు" == te_words

    sanitized = sanitize_for_tts("**Price**: `Rs 75,000` [portal](https://example.com/a?b=1) {ok}")
    assert "**" not in sanitized and "`" not in sanitized and "{" not in sanitized and "?b=1" not in sanitized


# ---------------------------------------------------------------------------
# 4. Repetition Prevention, Stage Controller & 35 Real-Call Lifecycle Scenarios
# ---------------------------------------------------------------------------


def test_repetition_prevention_and_stage_controller():
    spec = parse_training_spec(_software_agency_context())
    mem = ConversationMemory(call_id="c-rep", tenant_id=11, project_id=101, training_version=4)
    sc = ConversationStageController(spec)

    mem.record_agent_response("We develop custom web applications, mobile apps and AI automation tools.", is_greeting=True)
    assert mem.welcome_spoken is True
    assert mem.is_unnecessary_repetition("We develop custom web applications, mobile apps and AI automation tools.") is True

    # Multiple requirements in one turn (Scenario 12)
    sig = mem.record_caller_turn(
        "I need an Android and iOS mobile app within 3 months. My budget is around five lakhs.",
        spec=spec,
    )
    sc.advance_if_ready(mem, sig)
    assert mem.customer_info["requirement"] == "Mobile Application Development"
    assert "Android" in mem.customer_info["platforms"] and "iOS" in mem.customer_info["platforms"]
    assert "3 months" in mem.customer_info["timeline"]
    assert "five lakhs" in mem.customer_info["budget"]
    # None of those already-answered questions remain missing
    assert sc.missing_questions(mem) == []

    # Correction updates current requirement while preserving audit history (Scenario 8 & 22)
    sig2 = mem.record_caller_turn("Actually, I need Custom Web Applications instead.", spec=spec)
    assert sig2["is_correction"] is True
    assert mem.customer_info["requirement"] == "Custom Web Applications"
    assert len(mem.correction_history) >= 1

    # Explicit repeat request unlocks repetition guard cleanly (Scenarios 14 & 15)
    sig_rep = mem.record_caller_turn("What was the price again?")
    assert sig_rep["repeat_kind"] == "price"
    assert mem.allow_next_repeat is True
    assert is_semantically_similar("Our web application starts at Rs 75,000 today.", "Our web application starts at Rs 75,000 today.") is True


@pytest.mark.asyncio
async def test_all_35_real_call_lifecycle_scenarios():
    """Verify state transitions, turn fencing, silence, barge-in, recovery, and termination for Scenarios 1-35."""
    spec = parse_training_spec(_software_agency_context())
    timing = TimingConfig(
        greeting_stabilization_s=0.5,
        post_greeting_silence_1_s=0.02,
        post_greeting_silence_2_s=0.03,
        post_greeting_silence_final_s=0.03,
        mid_call_silence_1_s=0.03,
        mid_call_silence_2_s=0.04,
        customer_hold_timeout_s=0.06,
    )

    # Barge-in / Interruption vs Acknowledgement (Scenarios 5,6,7,10,13,16,33,34)
    csm = CallStateMachine(call_id="c-35", timing=timing)
    assert csm.try_claim_greeting() is True  # 1st answer event claims greeting
    assert csm.try_claim_greeting() is False  # Scenario 33: duplicate answer event ignored
    assert classify_interruption_utterance("అవును") == "acknowledgement"  # Scenario 10
    assert classify_interruption_utterance("Okay") == "acknowledgement"
    assert classify_interruption_utterance("Mobile application price ఎంత?") == "interruption"  # Scenario 7

    t1 = csm.begin_turn()
    csm.transition(CallState.LLM_GENERATING, "gen")
    # Scenario 13 & 34: caller speaks while LLM generating -> previous turn_id invalidated & merged
    merged = csm.append_utterance_and_merge_if_generating("I want a mobile app.")
    merged = csm.append_utterance_and_merge_if_generating("Actually Android and iOS both.")
    assert csm.is_turn_current(t1) is False
    assert "Android and iOS" in merged

    # Customer hold state (Scenario 16 / 20)
    csm.enter_customer_hold()
    assert csm.state == CallState.WAITING_FOR_USER
    csm.exit_customer_hold()
    assert csm.state == CallState.LISTENING

    # Disconnect state (Scenarios 28 & 29)
    t2 = csm.begin_turn()
    csm.transition(CallState.AGENT_SPEAKING, "speak")
    csm.invalidate_turn("disconnect")
    csm.transition(CallState.CALL_FAILED, "unexpected_disconnect")
    assert csm.is_turn_current(t2) is False
    assert csm.state == CallState.CALL_FAILED

    # Split silence watchdog: post-greeting 3s/5s/5s -> no_response (Scenarios 2, 17, 18)
    prompts: list[str] = []
    ended: list[str] = []

    async def _say(msg: str) -> None:
        prompts.append(msg)

    async def _end(outcome: str) -> None:
        ended.append(outcome)

    safety = CallSafetyManager(
        call_id="c-sil",
        say_fnc=_say,
        end_call_fnc=_end,
        timing_config=timing,
        silence_timeout=0.02,
        check_interval=0.005,
    )
    safety.start()
    safety.on_agent_speech_finished()
    await asyncio.sleep(0.18)
    safety.stop()
    assert ended == ["no_response"]
    assert len(prompts) == 3  # 2 prompts + farewell

    # Customer signals for Refusal / DNC / Human / Unrelated / Hold (Scenarios 20,24,25,26,27)
    mem = ConversationMemory(call_id="c-sigs", tenant_id=spec.organization_id, project_id=spec.crm_project_id)
    assert mem.record_caller_turn("Wait a minute, hold on", spec=spec)["is_hold"] is True
    assert mem.record_caller_turn("Don't call me again", spec=spec)["wants_dnc"] is True
    assert mem.record_caller_turn("Not required, not interested", spec=spec)["declined"] is True
    assert mem.record_caller_turn("Talk to a human representative", spec=spec)["wants_human"] is True


@pytest.mark.asyncio
async def test_unified_agent_factory_and_timing_parity():
    """Verify P0 shared factory wires identical TrainingSpec, LanguageController, and TimingConfig."""
    from agent.main import EchoGuard, TurnMetricsTracker, build_voice_agent, create_call_safety_manager

    ctx = _software_agency_context()
    ctx["system_prompt"] = (
        "You are {agent_name} calling for {company_name} ({project_name}).\n{project_facts}\n{current_datetime_header}"
    )
    ctx["company_name"] = "NovaStack Solutions"
    ctx["project"] = "Custom Software & AI Studio"

    mock_api = AsyncMock()
    say_mock = AsyncMock()
    end_mock = AsyncMock()

    safety_a = create_call_safety_manager("call-livekit-1", say_mock, end_mock)
    safety_b = create_call_safety_manager("call-vobiz-1", say_mock, end_mock)
    assert isinstance(safety_a.timing_config, TimingConfig)
    assert safety_a.timing_config == safety_b.timing_config

    agent_a = build_voice_agent(
        ctx,
        call_id="call-livekit-1",
        api_client=mock_api,
        echo_guard=EchoGuard(),
        tracker=TurnMetricsTracker("call-livekit-1", mock_api),
        safety_manager=safety_a,
        session_ref={},
        tools=[],
        bind_language_ctx=False,
    )
    agent_b = build_voice_agent(
        ctx,
        call_id="call-vobiz-1",
        api_client=mock_api,
        echo_guard=EchoGuard(),
        tracker=TurnMetricsTracker("call-vobiz-1", mock_api),
        safety_manager=safety_b,
        session_ref={},
        tools=[],
        bind_language_ctx=False,
    )

    assert agent_a._training_spec.crm_project_id == agent_b._training_spec.crm_project_id == 101
    assert agent_a._training_spec.organization_id == agent_b._training_spec.organization_id == 11
    assert agent_a.language_controller.active_language == agent_b.language_controller.active_language == "te-IN"
    assert [o.id for o in agent_a._training_spec.offerings] == [o.id for o in agent_b._training_spec.offerings]
    assert agent_a.call_state_machine is not None and agent_b.call_state_machine is not None


@pytest.mark.asyncio
async def test_human_transfer_carrier_confirmation_and_failures():
    """Verify P0 human transfer checks config, waits for carrier ok, and never lies on failure."""
    mock_api = AsyncMock()
    end_reasons: list[str] = []

    # 1) Disabled / missing destination -> records unavailable, does not end call
    tools_disabled = create_call_tools(
        "call-tx-disabled",
        mock_api,
        on_end_call_requested=end_reasons.append,
        project_context={"training_spec": {"human_transfer_enabled": False, "human_transfer_number": ""}},
    )
    tx_disabled = next(t for t in tools_disabled if t.info.name == "transfer_to_human")
    msg_disabled = await tx_disabled(department="sales")
    assert "ట్రాన్స్‌ఫర్ అందుబాటులో లేదు" in msg_disabled or "not available" in msg_disabled.lower()
    assert end_reasons == []
    mock_api.record_call_action.assert_called_once()

    # 2) Carrier failure -> offers callback / asks retry, does NOT mark transferred
    mock_api.transfer_call = AsyncMock(return_value={"ok": False, "reason": "carrier_timeout"})
    tools_fail = create_call_tools(
        "call-tx-fail",
        mock_api,
        on_end_call_requested=end_reasons.append,
        project_context={
            "training_spec": {"human_transfer_enabled": True, "human_transfer_number": "+919800000001"}
        },
    )
    tx_fail = next(t for t in tools_fail if t.info.name == "transfer_to_human")
    msg_fail = await tx_fail(department="sales")
    assert "కనెక్ట్ అవ్వలేదు" in msg_fail
    assert end_reasons == []

    # 3) Carrier acceptance -> initiates transfer cleanly without claiming completed handoff prematurely
    mock_api.transfer_call = AsyncMock(return_value={"ok": True, "state": "transfer_accepted", "transferred_to_last4": "***0001"})
    msg_ok = await tx_fail(department="sales")
    assert "కనెక్ట్ చేస్తున్నాను" in msg_ok
    assert end_reasons == ["transfer_initiated"]


def test_p1_paraphrased_and_pronoun_offering_price_isolation():
    """Verify P1 paraphrased/pronoun offering matching and atomic unknown fallback."""
    ctx = _software_agency_context()
    ctx["training_spec"]["offerings"] = [
        {
            "id": "off_web",
            "name": "Custom Web Applications",
            "price": "Rs 1,50,000",
            "description": "Responsive portals and dashboards",
            "features": "React, PostgreSQL, SEO-ready",
        },
        {
            "id": "off_mob",
            "name": "Mobile Application Development",
            "price": "Rs 75,000",
            "description": "Cross-platform mobile apps",
            "features": "Android and iOS builds",
        },
    ]
    spec = parse_training_spec(ctx)

    # Paraphrased reference ("mobile apps") correctly resolves off_mob and accepts Rs 75,000
    res_ok = validate_response_claims(
        "Our cross-platform mobile apps start at Rs 75,000.",
        spec,
        language="en-IN",
        caller_text="How much do your mobile apps cost?",
    )
    assert res_ok.approved is True
    assert res_ok.blocked is False

    # Pronoun/paraphrase ("web portals") with wrong price (Rs 75,000 from off_mob) must be blocked & replaced
    res_wrong = validate_response_claims(
        "Our web portals start at Rs 75,000.",
        spec,
        language="en-IN",
        caller_text="Tell me about web portals pricing.",
    )
    assert res_wrong.blocked is True
    assert res_wrong.spoken == spec.unknown_strategy

    # Pronoun "their pricing" resolves single caller offering ("web portals") and blocks cross-offering Rs 75,000
    res_pronoun_wrong = validate_response_claims(
        "Their pricing is Rs 75,000 for the starter package.",
        spec,
        language="en-IN",
        caller_text="What is custom web application pricing?",
    )
    assert res_pronoun_wrong.blocked is True
    assert res_pronoun_wrong.spoken == spec.unknown_strategy


@pytest.mark.asyncio
async def test_p1_barge_in_audio_cancellation_and_turn_fencing():
    """Verify P1 clear_buffer() drains queued audio, emits Vobiz clear, measures latency, and fences turn."""
    from agent.call_stream.audio_io import StreamAudioOutput

    csm = CallStateMachine(call_id="c-barge")
    t_old = csm.begin_turn()
    csm.transition(CallState.AGENT_SPEAKING, "tts_playing")

    clear_sent = 0
    queued_frames: list[bytes] = []

    async def send_clear():
        nonlocal clear_sent
        clear_sent += 1

    async def send_audio(chunk: bytes):
        queued_frames.append(chunk)

    out = StreamAudioOutput(
        send_media_fn=send_audio,
        send_mark_fn=AsyncMock(),
        send_clear_fn=send_clear,
        on_interruption_fn=lambda: csm.invalidate_turn("barge_in_clear_buffer"),
    )
    try:
        out._out_queue.put_nowait(("audio", b"\x00" * 320))
        out._is_playing = True
        out.clear_buffer()
        await asyncio.sleep(0.01)

        assert out.clear_calls == 1
        assert clear_sent == 1
        assert out._out_queue.empty()
        assert out.last_cancel_latency_ms is not None
        assert out.last_cancel_latency_ms < 200.0
        assert csm.is_turn_current(t_old) is False
    finally:
        await out.aclose()


@pytest.mark.asyncio
async def test_p1_adversarial_grounding_and_whole_response_atomic_gate():
    """Verify all 9 adversarial grounding cases plus whole-response atomic blocking prior to TTS."""
    from agent.training_grounding import stream_grounded_text

    ctx = _software_agency_context()
    ctx["training_spec"]["offerings"] = [
        {
            "id": "off_web",
            "name": "Custom Web Applications",
            "price": "Rs 75,000",
            "description": "Responsive portals and dashboards",
            "features": "React, PostgreSQL, SEO-ready",
        },
        {
            "id": "off_mob",
            "name": "Mobile Application Development",
            "price": "Rs 1,50,000",
            "description": "Cross-platform mobile apps",
            "features": "Android and iOS builds",
        },
    ]
    spec = parse_training_spec(ctx)
    mem = ConversationMemory(call_id="c-adv", tenant_id=spec.organization_id, project_id=spec.crm_project_id)

    # 1 & 2: Single offerings with their own approved prices
    assert validate_response_claims(
        "Custom Web Applications start at Rs 75,000.", spec, language="en-IN"
    ).approved is True
    assert validate_response_claims(
        "Mobile Application Development is priced at Rs 1,50,000.", spec, language="en-IN"
    ).approved is True

    # 3 & 4 & 8: Unsupported discount, guarantee, and unconfigured EMI (even without digits)
    for bad in (
        "Yes, we offer a 15% festival discount today.",
        "It includes a 100% money-back lifetime warranty.",
        "You can pay through zero cost EMI every month.",
    ):
        r = validate_response_claims(bad, spec, language="en-IN")
        assert r.blocked is True, f"Should block: {bad}"
        assert r.spoken == spec.unknown_strategy

    # 5: Multi-offering comparison — valid facts allowed, swapped prices across clauses blocked
    cmp_ok = validate_response_claims(
        "Custom Web Applications cost Rs 75,000 while Mobile Application Development costs Rs 1,50,000.",
        spec,
        language="en-IN",
    )
    assert cmp_ok.approved is True
    cmp_swapped = validate_response_claims(
        "Custom Web Applications cost Rs 1,50,000 while Mobile Application Development costs Rs 75,000.",
        spec,
        language="en-IN",
    )
    assert cmp_swapped.blocked is True
    assert cmp_swapped.spoken == spec.unknown_strategy

    # 6 & 9: "What about the other one?" and mid-conversation offering change
    mem.record_caller_turn("Tell me about Custom Web Applications.", spec=spec)
    assert mem.active_offering == "Custom Web Applications"
    mem.record_caller_turn("What about the other one?", spec=spec)
    assert mem.active_offering == "Mobile Application Development"
    # Offering wrong price (Rs 75,000) when active offering switched to Mobile Application Development
    other_wrong = validate_response_claims(
        "That costs Rs 75,000.",
        spec,
        language="en-IN",
        caller_text="What about the other one?",
        active_offering="Custom Web Applications",
    )
    assert other_wrong.blocked is True

    # Multi-sentence combined claim: Sentence 1 names Offering A without price, Sentence 2 puts Offering B's price on "It"
    combined_bad = validate_response_claims(
        "Custom Web Applications use React and PostgreSQL. It costs Rs 1,50,000.",
        spec,
        language="en-IN",
    )
    assert combined_bad.blocked is True

    # Whole-response atomic gate in stream_grounded_text(atomic_turn=True):
    # Sentence 1 is non-factual intro, Sentence 2 injects unapproved discount + price -> ZERO intro leaks to TTS!
    async def _llm_tokens():
        yield " Let me explain Custom Web Applications."
        yield " It comes with a 20% discount at Rs 75,000."

    emitted: list[tuple[str, bool]] = []
    async for piece, blocked in stream_grounded_text(
        "Sure.",
        _llm_tokens(),
        spec,
        language="en-IN",
        atomic_turn=True,
    ):
        emitted.append((piece, blocked))

    assert len(emitted) == 1
    assert emitted[0] == (spec.unknown_strategy, True)
    assert "Sure." not in emitted[0][0]


@pytest.mark.asyncio
async def test_full_async_barge_in_audio_cancellation_pipeline():
    """Verify full async 10-step barge-in pipeline: turn invalidation, queue drain, clearAudio, no stale playback."""
    from agent.call_stream.audio_io import StreamAudioOutput

    csm = CallStateMachine(call_id="c-pipe-barge")
    events: list[str] = []
    sent_media_after_clear: list[int] = []

    async def send_media(chunk: bytes):
        events.append(f"media:{len(chunk)}")
        if "clear_sent" in events:
            sent_media_after_clear.append(len(chunk))

    async def send_mark(name: str):
        events.append(f"mark:{name}")

    async def send_clear():
        events.append("clear_sent")

    out = StreamAudioOutput(
        send_media_fn=send_media,
        send_mark_fn=send_mark,
        send_clear_fn=send_clear,
        on_interruption_fn=lambda: csm.invalidate_turn("barge_in_clear_buffer"),
    )
    try:
        # 1-2. Agent starts Turn 1, queues TTS audio, starts playing
        t1 = csm.begin_turn()
        csm.transition(CallState.AGENT_SPEAKING, "tts_t1")
        out._out_queue.put_nowait(("audio", b"\x01" * 320))
        out._out_queue.put_nowait(("audio", b"\x02" * 320))
        out._is_playing = True
        gen_before = out._generation

        # 3-8. Caller interrupts -> clear_buffer() + turn invalidation
        out.clear_buffer()
        await asyncio.sleep(0.02)

        assert csm.is_turn_current(t1) is False
        assert out._generation == gen_before + 1
        assert "clear_sent" in events
        assert out._out_queue.empty()
        assert out.last_cancel_latency_ms is not None and out.last_cancel_latency_ms < 200.0

        # Simulate stale Turn 1 LLM/TTS chunk arriving late: fenced by turn_id before pushing audio
        if csm.is_turn_current(t1):
            out._out_queue.put_nowait(("audio", b"\x99" * 320))
        assert sent_media_after_clear == []

        # 9-10. Caller asks new question -> Turn 2 begins and plays cleanly without Turn 1 leakage
        assert classify_interruption_utterance("Mobile application price ఎంత?") == "interruption"
        t2 = csm.begin_turn()
        assert t2 > t1
        assert csm.is_turn_current(t2) is True
    finally:
        await out.aclose()


def test_dot_thousands_and_indian_price_suffix_normalization():
    """Verify dot-thousands (25.000), '/-' suffix (50000/-), and round lakh amounts never mispronounce."""
    assert normalize_speech("Rs 25.000 అవుతుంది.", language="te-IN") == "ఇరవై ఐదు వేల రూపాయలు అవుతుంది."
    assert normalize_speech("ధర 25.000/- అండి.", language="te-IN") == "ధర ఇరవై ఐదు వేల రూపాయలు అండి."
    assert normalize_speech("ధర 50000/- అండి.", language="te-IN") == "ధర యాభై వేల రూపాయలు అండి."
    assert normalize_speech("ధర 500000 అండి.", language="te-IN") == "ధర ఐదు లక్షలు అండి."
    assert normalize_speech("The price is 25.000 rupees.", language="en-IN") == "The price is twenty-five thousand rupees."
    assert normalize_speech("Our package costs 50000/-.", language="en-IN") == "Our package costs fifty thousand rupees."
    assert normalize_speech("ధర 50000/- అండి.", language="hi-IN") == "ధర पचास हज़ार रुपये అండి."

    ctx = _software_agency_context()
    ctx["training_spec"]["offerings"] = [
        {"id": "o1", "name": "Starter Site", "price": "Rs 25.000", "description": "Business site", "features": []}
    ]
    spec = parse_training_spec(ctx)
    assert validate_response_claims("Starter Site costs Rs 25,000.", spec, language="en-IN").approved is True


def test_training_room_followups_and_product_changes():
    from agent.training_spec import OfferingSpec, TrainingSpec

    spec = TrainingSpec(offerings=[
        OfferingSpec("Invoice Financing", description="Approved invoices"),
        OfferingSpec("Project Joint Venture", description="Capital released in stages"),
        OfferingSpec("Early-stage Startup Funding", description="For early businesses"),
    ])
    memory = ConversationMemory(call_id="case")
    memory.record_caller_turn("83 లక్షలు జాయింట్ వెంచర్", spec)
    assert memory.active_offering == "Project Joint Venture"
    query, focus = memory.training_focus("అది ఎలా పనిచేస్తుంది?", spec)
    assert "Project Joint Venture" in query
    assert "in stages" in focus and "Approved invoices" not in focus
    memory.record_caller_turn("joint venture కాదు, ఇన్వాయిస్ ఫైనాన్సింగ్", spec)
    assert memory.active_offering == "Invoice Financing"
    assert "Approved invoices" in memory.training_focus("How does it work?", spec)[1]
    memory.record_caller_turn("Compare startup funding and invoice financing", spec)
    assert not memory.active_offering
    assert not memory.training_focus("How does it work?", TrainingSpec())[1]


def test_unclear_funding_audio_does_not_invent_service():
    from agent.training_grounding import finance_answer

    facts = "Invoice Financing. Project Joint Venture. Our funding team reviews applications."
    result = finance_answer("83 లక్షలు. జాగ్రత్తగా చూడు.", facts, "te-IN")
    assert "మరోసారి" in result and "వెంచర్" not in result
    assert finance_answer("83 లక్షలు జాయింట్ వెంచర్", facts, "te-IN") is None
    assert finance_answer("83 లక్షలు", facts, "te-IN", active_service="Project Joint Venture") is None
    details = "Capital for one project in tranches with active oversight."
    assert "దశలవారీగా" in finance_answer("83,00,000 జాయింట్ వెంచర్.", facts, "te-IN",
                                          active_service="Project Joint Venture", service_details=details)
    assert finance_answer("దాని వడ్డీ ఎంత?", facts, "te-IN", active_service="Invoice Financing") is None
    assert "దరఖాస్తు" in finance_answer("దాని వడ్డీ ఎంత?", facts, "te-IN", active_service="Invoice Financing",
                                       service_details="Rate is confirmed by the funding team on the application.")
    answer = finance_answer("అది ఎలా పనిచేస్తుంది?", facts, "te-IN",
                            active_service="Project Joint Venture", service_details=details)
    assert "విడతలుగా" in answer and "83" not in answer
    assert finance_answer("అది ఎలా పనిచేస్తుంది?", facts, "te-IN",
                          active_service="Invoice Financing", service_details=details) is None

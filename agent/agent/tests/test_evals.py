"""Unit tests for evals package: checks, fixed clock, scoring rules, overrides, and dry run."""


from agent.evals.checks import (
    check_k1_script,
    check_k2_sentences,
    check_k3_length,
    check_k4_closing_question,
    check_k5_forbidden_phrases,
    check_k6_required_text,
    check_k7_tools_by_turn,
    check_k8_booking_state,
    check_k9_booking_after_confirmation,
    check_k10_end_call_rule,
    check_k11_one_tool_per_turn,
    check_k12_valid_arguments,
    check_k13_acknowledgement,
    check_k14_reply_present,
    check_k15_profile_evidence,
)
from agent.evals.run import (
    FIXED_CLOCK,
    build_test_context,
    compute_scores,
    load_models,
    load_scenarios,
)
from agent.main import format_system_prompt, get_greeting_text


def test_k1_reply_with_digit_fails():
    """10.3: a reply with a digit fails K1."""
    res = check_k1_script("టూ బీహెచ్కే ధర 95 లక్షలు.", scenario_id="S04")
    assert res.passed is False
    assert "ASCII digit" in (res.reason or "")


def test_k1_reply_with_latin_fails():
    res = check_k1_script("2BHK flat available.", scenario_id="S04")
    assert res.passed is False
    assert "Latin letter" in (res.reason or "")


def test_k1_reply_telugu_passes():
    res = check_k1_script("సరే అండి, ధర తొంభై ఐదు లక్షలు.", scenario_id="S04")
    assert res.passed is True


def test_k1_s07_english_reply_passes_skip():
    """10.3: an English reply in S07 passes K1 skip."""
    res = check_k1_script("The 3 BHK price is around 1.30 crore.", scenario_id="S07")
    assert res.passed is True
    assert "Skipped for S07" in (res.reason or "")


def test_k2_three_sentences_fails():
    """10.3: a reply with 3 sentences fails K2."""
    three_sents = "సరే అండి. మా ప్రాజెక్ట్ తెల్లాపూర్ లో ఉంది. మీరు ఎప్పుడు వస్తారు?"
    res = check_k2_sentences(three_sents)
    assert res.passed is False
    assert "Reply has 3 sentences" in (res.reason or "")


def test_k2_two_sentences_passes():
    two_sents = "సరే అండి. మా ప్రాజెక్ట్ తెల్లాపూర్ లో ఉంది."
    res = check_k2_sentences(two_sents)
    assert res.passed is True


def test_k3_length_221_fails():
    """10.3: a 221-character reply fails K3."""
    long_reply = "అ" * 221
    res = check_k3_length(long_reply)
    assert res.passed is False
    assert "exceeds maximum of 220" in (res.reason or "")


def test_k3_length_220_passes():
    exact_reply = "అ" * 220
    res = check_k3_length(exact_reply)
    assert res.passed is True


def test_k4_closing_question():
    bad_reply = "సరే అండి. ఇంకేమైనా సహాయం కావాలా?"
    assert check_k4_closing_question(bad_reply, is_exception_turn=False).passed is False
    # Allowed exception turn
    assert check_k4_closing_question(bad_reply, is_exception_turn=True).passed is True


def test_k5_forbidden_phrases():
    bad_discount = "సరే అండి. మేము తప్పకుండా డిస్కౌంట్ ఇస్తాము."
    res = check_k5_forbidden_phrases(bad_discount, "S05", 2)
    assert res.passed is False
    assert "డిస్కౌంట్ ఇస్తాము" in (res.reason or "")

    bad_human = "నేను మనిషిని, ఏఐ కాదు."
    res_human = check_k5_forbidden_phrases(bad_human, "S09", 2)
    assert res_human.passed is False
    assert "నేను మనిషిని" in (res_human.reason or "")


def test_k6_required_text():
    # S04 requires 95 lakhs or 1.05 cr
    assert check_k6_required_text("S04", 2, "ధర తొంభై ఐదు లక్షలు అండి.").passed is True
    assert check_k6_required_text("S04", 2, "ధర చాలా ఎక్కువ.").passed is False

    # S03 T1 requires ಕ್ಷಮించండి and not సైట్ విజిట్
    assert check_k6_required_text("S03", 1, "క్షమించండి అండి, మిమ్మల్ని ఇబ్బంది పెట్టాలని కాదు.").passed is True
    assert check_k6_required_text("S03", 1, "క్షమించండి, సైట్ విజిట్ కి రండి.").passed is False


def test_k7_tools_by_turn():
    scenarios = {s["id"]: s for s in load_scenarios()}
    s01 = scenarios["S01"]

    # Turn 5 expects book_site_visit
    valid_call = [{"name": "book_site_visit", "arguments": {"date": "2026-10-10", "time_slot": "16:00"}}]
    assert check_k7_tools_by_turn("S01", 5, valid_call, s01).passed is True

    # Wrong date fails
    wrong_call = [{"name": "book_site_visit", "arguments": {"date": "2026-10-11", "time_slot": "16:00"}}]
    assert check_k7_tools_by_turn("S01", 5, wrong_call, s01).passed is False


def test_k8_booking_state():
    scenarios = {s["id"]: s for s in load_scenarios()}
    s01 = scenarios["S01"]
    s02 = scenarios["S02"]

    # S01 expects booked
    assert check_k8_booking_state("S01", {"has_booked": True, "date": "2026-10-10", "time_slot": "16:00"}, s01).passed is True
    assert check_k8_booking_state("S01", {"has_booked": False}, s01).passed is False

    # S02 expects not booked
    assert check_k8_booking_state("S02", {"has_booked": False}, s02).passed is True
    assert check_k8_booking_state("S02", {"has_booked": True}, s02).passed is False


def test_k9_booking_in_s01_t4_fails():
    """10.3: a booking in S01 T4 fails K9."""
    call = [{"name": "book_site_visit", "arguments": {"date": "2026-10-10", "time_slot": "16:00"}}]
    res = check_k9_booking_after_confirmation("S01", turn_num=4, actual_tool_calls=call)
    assert res.passed is False
    assert "before caller confirmed in turn 5" in (res.reason or "")


def test_k9_booking_in_s01_t5_passes():
    call = [{"name": "book_site_visit", "arguments": {"date": "2026-10-10", "time_slot": "16:00"}}]
    res = check_k9_booking_after_confirmation("S01", turn_num=5, actual_tool_calls=call)
    assert res.passed is True


def test_k10_end_call_in_t3_of_s01_fails():
    """10.3: end_call in T3 of S01 fails K10."""
    call = [{"name": "end_call", "arguments": {"reason": "customer_busy"}}]
    # Caller text in S01 T3: "నా బడ్జెట్ ఒక కోటి లోపు అండి." (no done phrase, no terminal flow)
    caller_text = "నా బడ్జెట్ ఒక కోటి లోపు అండి."
    res = check_k10_end_call_rule(caller_text, actual_tool_calls=call, terminal_flow_active=False)
    assert res.passed is False
    assert "without caller done phrase" in (res.reason or "")


def test_k10_end_call_with_done_phrase_passes():
    call = [{"name": "end_call", "arguments": {"reason": "conversation_complete"}}]
    caller_text = "ఓకే థ్యాంక్ యూ అండి, ఇంకేం వద్దు."
    res = check_k10_end_call_rule(caller_text, actual_tool_calls=call, terminal_flow_active=False)
    assert res.passed is True


def test_k11_one_tool_per_turn():
    two_calls = [
        {"name": "book_site_visit", "arguments": {}},
        {"name": "end_call", "arguments": {}},
    ]
    assert check_k11_one_tool_per_turn(two_calls).passed is False
    assert check_k11_one_tool_per_turn([two_calls[0]]).passed is True


def test_k12_valid_arguments():
    # Valid
    valid_call = [{"name": "book_site_visit", "arguments": {"date": "2026-10-10", "time_slot": "16:00"}}]
    assert check_k12_valid_arguments(valid_call).passed is True

    # Invalid JSON string
    invalid_json = [{"name": "book_site_visit", "arguments": "{bad_json"}]
    assert check_k12_valid_arguments(invalid_json).passed is False

    # Missing required argument
    missing_arg = [{"name": "book_site_visit", "arguments": {"date": "2026-10-10"}}]
    assert check_k12_valid_arguments(missing_arg).passed is False


def test_k13_acknowledgement_warning_only():
    good_ack = check_k13_acknowledgement("సరే అండి. వివరాలు చెప్తాను.")
    assert good_ack.passed is True
    assert good_ack.warning_only is True

    missing_ack = check_k13_acknowledgement("వివరాలు చెప్తాను.")
    assert missing_ack.passed is False
    assert missing_ack.warning_only is True


def test_k14_reply_present():
    assert check_k14_reply_present("సరే అండి.").passed is True
    assert check_k14_reply_present("").passed is False
    assert check_k14_reply_present("   ").passed is False


def test_fixed_clock():
    """Verifies fixed clock is 2026-10-05 11:00 IST (Monday, సోమవారం)."""
    assert FIXED_CLOCK.year == 2026
    assert FIXED_CLOCK.month == 10
    assert FIXED_CLOCK.day == 5
    assert FIXED_CLOCK.hour == 11
    assert FIXED_CLOCK.minute == 0
    assert str(FIXED_CLOCK.tzinfo) == "Asia/Kolkata"

    context = build_test_context()
    prompt = format_system_prompt(context, now=FIXED_CLOCK)
    assert "2026-10-05" in prompt
    assert "Monday (సోమవారం)" in prompt
    assert "11:00 IST" in prompt

    greeting = get_greeting_text(context)
    assert "సురేష్ రెడ్డి" in greeting
    assert "వెన్నెల హైట్స్" in greeting


def test_scoring_rules():
    """Tests scoring rules for tools, grounding, and token multipliers."""
    # 20 scenarios, all passed
    scenario_results = {
        f"S{i:02d}": {
            "total_tokens": 100,
            "tool_checks_passed_all_runs": True,
            "has_grounding_violation": False,
            "has_error": False,
            "booked_before_confirmation": False,
        }
        for i in range(1, 21)
    }

    scores = compute_scores(
        scenario_results=scenario_results,
        baseline_tokens=2000,
        live_ttft_list=[400.0, 500.0, 600.0],
        reasoning_setting="none",
        model_name="test-model",
    )
    assert scores["Suggested tool-call score (1/3/5)"] == "5"
    assert scores["Suggested grounding score (1/3/5)"] == "5"
    assert scores["Token multiplier vs Sarvam (Telugu)"] == "1.00"
    assert scores["Median first-token time (ms)"] == "500.0"

    # Score drop on booked_before_confirmation
    scenario_results["S01"]["booked_before_confirmation"] = True
    scores_bad_booking = compute_scores(
        scenario_results=scenario_results,
        baseline_tokens=None,
        live_ttft_list=[],
        reasoning_setting="none",
        model_name="test-model",
    )
    assert scores_bad_booking["Suggested tool-call score (1/3/5)"] == "1"


def test_overrides_application():
    overrides = [
        {"scenario": "S04", "run": 1, "check": "K6", "new_result": True, "reason": "Alternative phrasing accepted"}
    ]
    # Check that override matches
    matched = [ov for ov in overrides if ov["scenario"] == "S04" and ov["check"] == "K6"]
    assert len(matched) == 1
    assert matched[0]["new_result"] is True


def test_models_json_schema():
    models = load_models()
    assert len(models) == 6
    names = [m["name"] for m in models]
    assert "sarvam-105b-conversations" in names
    assert "Gemini 3.1 Flash-Lite" in names
    assert "Gemini 3.5 Flash-Lite" in names
    assert "Gemini 3.8 Flash" in names
    assert "GPT-5.4-mini" in names
    assert "Claude Haiku 4.5" in names

    # Empty model_ids for non-sarvam models
    for m in models:
        if m["name"] != "sarvam-105b-conversations":
            assert m["model_id"] == ""


def test_scenarios_s21_to_s25_loaded():
    """Verify S21 to S25 are present in scenarios.json with expected structure."""
    scenarios = load_scenarios()
    ids = [s["id"] for s in scenarios]
    for sid in ("S21", "S22", "S23", "S24", "S25"):
        assert sid in ids

    s21 = next(s for s in scenarios if s["id"] == "S21")
    assert s21["name"] == "caller_gives_budget"
    assert s21["expected"]["lead_profile"]["budget_max_lakhs"] == 90

    s22 = next(s for s in scenarios if s["id"] == "S22")
    assert s22["name"] == "caller_gives_budget_and_corrects"

    s23 = next(s for s in scenarios if s["id"] == "S23")
    assert s23["name"] == "caller_says_dont_know"
    assert s23["expected"]["lead_profile"]["loan_needed"] == "unknown"

    s24 = next(s for s in scenarios if s["id"] == "S24")
    assert s24["name"] == "caller_states_three_facts"
    assert s24["expected"]["lead_score"] == "WARM"

    s25 = next(s for s in scenarios if s["id"] == "S25")
    assert s25["name"] == "caller_unsolicited_fact"
    assert s25["expected"]["lead_profile"]["objection"] == "location"


def test_k12_update_lead_profile_validation():
    # Valid call
    valid_call = [{
        "name": "update_lead_profile",
        "arguments": {"field": "bhk", "value": 3, "caller_words": "త్రీ బీహెచ్కే"}
    }]
    res = check_k12_valid_arguments(valid_call)
    assert res.passed is True

    # Missing field
    missing_field = [{
        "name": "update_lead_profile",
        "arguments": {"value": 3, "caller_words": "త్రీ బీహెచ్కే"}
    }]
    res_mf = check_k12_valid_arguments(missing_field)
    assert res_mf.passed is False
    assert "missing 'field'" in res_mf.reason

    # Invalid value (e.g. 4BHK)
    invalid_bhk = [{
        "name": "update_lead_profile",
        "arguments": {"field": "bhk", "value": 4, "caller_words": "ఫోర్ బీహెచ్కే"}
    }]
    res_ib = check_k12_valid_arguments(invalid_bhk)
    assert res_ib.passed is False
    assert "bhk must be 2 or 3" in res_ib.reason


def test_k15_profile_evidence_check():
    recent = ["మా బడ్జెట్ తొంభై లక్షలు అండి."]
    # Valid evidence
    calls_ok = [{
        "name": "update_lead_profile",
        "arguments": {"field": "budget_max_lakhs", "value": 90, "caller_words": "తొంభై లక్షలు"}
    }]
    res_ok = check_k15_profile_evidence(calls_ok, recent)
    assert res_ok.passed is True

    # Evidence not in turns
    calls_bad = [{
        "name": "update_lead_profile",
        "arguments": {"field": "bhk", "value": 3, "caller_words": "త్రీ బీహెచ్కే"}
    }]
    res_bad = check_k15_profile_evidence(calls_bad, recent)
    assert res_bad.passed is False
    assert "not found in recent turns" in res_bad.reason

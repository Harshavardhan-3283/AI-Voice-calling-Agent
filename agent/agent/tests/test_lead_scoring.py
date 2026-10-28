"""Unit tests for lead profile capture, validation, evidence matching, deterministic scoring, and sales summary."""

import json
import os

import pytest
from agent.api_client import ApiClient
from agent.lead_scoring import (
    build_sales_lead_summary,
    check_caller_evidence,
    compute_lead_score,
    validate_profile_field_and_value,
)
from agent.tools import (
    create_call_tools,
)


class DummyApiClient:
    def __init__(self, should_fail: bool = False):
        self.should_fail = should_fail
        self.recorded_actions = []
        self.saved_profiles = []

    async def record_call_action(self, call_id: str, action: str, payload: dict) -> bool:
        self.recorded_actions.append({"call_id": call_id, "action": action, "payload": payload})
        return True

    async def save_lead_profile(self, call_id: str, profile_payload: dict) -> bool:
        if self.should_fail:
            return False
        self.saved_profiles.append({"call_id": call_id, "payload": profile_payload})
        return True


# ==============================================================================
# 1. FIELD AND VALUE VALIDATION (R2.1, Edge Cases 9.1, 9.2, 9.3, 9.4)
# ==============================================================================

def test_validate_profile_fields_allowed_and_unknown():
    valid, err, val = validate_profile_field_and_value("unknown_field", "value")
    assert not valid
    assert "unknown field" in err


def test_validate_bhk_allowed_2_or_3():
    # 2 and 3 are allowed
    v2, _, val2 = validate_profile_field_and_value("bhk", 2)
    assert v2 and val2 == 2

    v3, _, val3 = validate_profile_field_and_value("bhk", "3BHK")
    assert v3 and val3 == 3

    # Edge case 9.1: 1BHK and 4BHK are rejected
    v1, err1, _ = validate_profile_field_and_value("bhk", 1)
    assert not v1
    assert "bhk must be 2 or 3" in err1

    v4, err4, _ = validate_profile_field_and_value("bhk", 4)
    assert not v4
    assert "bhk must be 2 or 3" in err4


def test_validate_budget_max_lakhs_bounds():
    # Bounds: 20 to 500
    # Lower bound
    v19, err19, _ = validate_profile_field_and_value("budget_max_lakhs", 19)
    assert not v19
    assert "between 20 and 500" in err19

    v20, _, val20 = validate_profile_field_and_value("budget_max_lakhs", 20)
    assert v20 and val20 == 20

    # Upper bound
    v500, _, val500 = validate_profile_field_and_value("budget_max_lakhs", 500)
    assert v500 and val500 == 500

    v501, err501, _ = validate_profile_field_and_value("budget_max_lakhs", 501)
    assert not v501

    # Edge case 9.3: 1.2 Cr expressed as 120 Lakhs
    v120, _, val120 = validate_profile_field_and_value("budget_max_lakhs", 120)
    assert v120 and val120 == 120


def test_validate_timeline_months_bounds():
    # Bounds: 0 to 60
    v_neg, err_neg, _ = validate_profile_field_and_value("timeline_months", -1)
    assert not v_neg

    v0, _, val0 = validate_profile_field_and_value("timeline_months", 0)
    assert v0 and val0 == 0

    v60, _, val60 = validate_profile_field_and_value("timeline_months", 60)
    assert v60 and val60 == 60

    v61, err61, _ = validate_profile_field_and_value("timeline_months", 61)
    assert not v61


def test_validate_loan_needed_values():
    for good in ("yes", "no", "unknown"):
        v, _, val = validate_profile_field_and_value("loan_needed", good)
        assert v and val == good

    # Edge case 9.2: "I don't know" mapped to "unknown"
    v_bad, err, _ = validate_profile_field_and_value("loan_needed", "maybe")
    assert not v_bad
    assert "loan_needed must be yes, no, or unknown" in err


def test_validate_visit_intent_values():
    for good in ("yes", "no", "maybe"):
        v, _, val = validate_profile_field_and_value("visit_intent", good)
        assert v and val == good

    v_bad, _, _ = validate_profile_field_and_value("visit_intent", "sure")
    assert not v_bad


def test_validate_objection_values():
    for good in ("price", "location", "possession", "approvals", "loan", "other"):
        v, _, val = validate_profile_field_and_value("objection", good)
        assert v and val == good

    v_bad, _, _ = validate_profile_field_and_value("objection", "bad_quality")
    assert not v_bad


def test_validate_decision_maker_values():
    # Edge case 9.4: "my father will decide" -> decision_maker="family"
    for good in ("self", "family", "unknown"):
        v, _, val = validate_profile_field_and_value("decision_maker", good)
        assert v and val == good

    v_bad, _, _ = validate_profile_field_and_value("decision_maker", "broker")
    assert not v_bad


# ==============================================================================
# 2. EVIDENCE SUBSTRING CHECK (R2.2)
# ==============================================================================

def test_check_caller_evidence_exact_and_punctuation_insensitive():
    recent = [
        "నమస్తే అండి.",
        "మా బడ్జెట్ తొంభై లక్షలు, లోపల కావాలి!",
    ]
    # Exact substring with whitespace / punctuation normalization
    assert check_caller_evidence("తొంభై లక్షలు", recent) is True
    assert check_caller_evidence("తొంభై లక్షలు,", recent) is True
    assert check_caller_evidence("నమస్తే", recent) is True

    # Not in text
    assert check_caller_evidence("కోటి రూపాయలు", recent) is False
    assert check_caller_evidence("", recent) is False


def test_check_caller_evidence_last_3_turns_limit():
    turns = [
        "turn 1: నా బడ్జెట్ 50 లక్షలు",  # 4th turn ago (older than last 3)
        "turn 2: టూ బీహెచ్కే చూస్తున్నాను",
        "turn 3: తెల్లాపూర్ లొకేషన్ బాగుంది",
        "turn 4: రేపు వస్తాను",
    ]
    last_3 = turns[-3:]

    # Found in last 3
    assert check_caller_evidence("టూ బీహెచ్కే", last_3) is True
    assert check_caller_evidence("తెల్లాపూర్ లొకేషన్", last_3) is True
    assert check_caller_evidence("రేపు వస్తాను", last_3) is True

    # NOT in last 3 (turn 1 is outside the window)
    assert check_caller_evidence("50 లక్షలు", last_3) is False


# ==============================================================================
# 3. TOOL EXECUTION, ROUND LIMIT & REPLACEMENT (R2.3, R2.4, Edge Case 9.5)
# ==============================================================================

@pytest.mark.asyncio
async def test_update_lead_profile_success_and_history():
    api = DummyApiClient()
    tools = create_call_tools("call_123", api)
    update_tool = next(t for t in tools if t.info.name == "update_lead_profile")

    # Turn 1
    tools.reset_turn("మా బడ్జెట్ ఎనభై లక్షలు అండి.")
    res1 = await update_tool(field="budget_max_lakhs", value=80, caller_words="ఎనభై లక్షలు")
    assert "budget_max_lakhs=80" in res1
    assert tools.context.lead_profile["budget_max_lakhs"] == 80
    assert len(tools.context.lead_profile["history"]) == 1
    assert tools.context.lead_profile["history"][0]["turn"] == 1
    assert tools.context.lead_profile["history"][0]["value"] == 80

    # Turn 2: Caller corrects mind (Edge case 9.5)
    tools.reset_turn("కాదండి, నా బడ్జెట్ ఒక కోటి రూపాయలు వరకు ఉంటుంది.")
    res2 = await update_tool(field="budget_max_lakhs", value=100, caller_words="ఒక కోటి రూపాయలు")
    assert "budget_max_lakhs=100" in res2
    # Later value replaces earlier value in top-level dict
    assert tools.context.lead_profile["budget_max_lakhs"] == 100
    # History preserves both entries with turn numbers
    assert len(tools.context.lead_profile["history"]) == 2
    assert tools.context.lead_profile["history"][1]["turn"] == 2
    assert tools.context.lead_profile["history"][1]["value"] == 100


@pytest.mark.asyncio
async def test_update_lead_profile_rejects_missing_evidence():
    api = DummyApiClient()
    tools = create_call_tools("call_123", api)
    update_tool = next(t for t in tools if t.info.name == "update_lead_profile")

    tools.reset_turn("నేను తెల్లాపూర్ గురించి అడుగుతున్నాను.")
    # Caller never mentioned 2BHK
    res = await update_tool(field="bhk", value=2, caller_words="టూ బీహెచ్కే")
    assert res == "evidence not found"
    assert "bhk" not in tools.context.lead_profile
    assert len(tools.context.lead_profile["history"]) == 0


@pytest.mark.asyncio
async def test_update_lead_profile_rejects_multiple_calls_per_round():
    api = DummyApiClient()
    tools = create_call_tools("call_123", api)
    update_tool = next(t for t in tools if t.info.name == "update_lead_profile")

    tools.reset_turn("మాకు త్రీ బీహెచ్కే కావాలి, బడ్జెట్ కోటి ముప్పై లక్షలు.")
    # First call in round succeeds
    res1 = await update_tool(field="bhk", value=3, caller_words="త్రీ బీహెచ్కే")
    assert "bhk=3" in res1

    # Second call in same round is rejected (R2.4: at most 1 call per round)
    res2 = await update_tool(field="budget_max_lakhs", value=130, caller_words="కోటి ముప్పై లక్షలు")
    assert "Rejected: at most 1 call" in res2
    assert "budget_max_lakhs" not in tools.context.lead_profile

    # Next round after reset succeeds
    tools.reset_round()
    res3 = await update_tool(field="budget_max_lakhs", value=130, caller_words="కోటి ముప్పై లక్షలు")
    assert "budget_max_lakhs=130" in res3
    assert tools.context.lead_profile["budget_max_lakhs"] == 130


# ==============================================================================
# 4. DETERMINISTIC SCORING RULES & BOUNDARIES (R4, Edge Case 9.6)
# ==============================================================================

def test_lead_score_under_20s_is_always_unscored():
    # Edge case 9.6: Duration < 20s must be UNSCORED regardless of criteria
    profile = {
        "bhk": 3,
        "budget_max_lakhs": 140,
        "timeline_months": 1,
        "visit_intent": "yes",
    }
    score_19s, reasons_19s = compute_lead_score(
        profile=profile,
        has_booked=True,
        duration_seconds=19,
    )
    assert score_19s == "UNSCORED"
    assert any("under 20 seconds" in r for r in reasons_19s)

    # At exactly 20s, full evaluation takes place -> HOT because site visit booked
    score_20s, reasons_20s = compute_lead_score(
        profile=profile,
        has_booked=True,
        duration_seconds=20,
    )
    assert score_20s == "HOT"


def test_lead_score_cold_rules_and_precedence():
    # 1. Not interested -> COLD
    s1, r1 = compute_lead_score(marked_not_interested=True, duration_seconds=30)
    assert s1 == "COLD"
    assert any("not interested" in r for r in r1)

    # 2. DNC -> COLD
    s2, r2 = compute_lead_score(added_to_dnc=True, duration_seconds=30)
    assert s2 == "COLD"
    assert any("dnc" in r for r in r2)

    # 3. visit_intent == "no" -> COLD
    s3, r3 = compute_lead_score(profile={"visit_intent": "no"}, duration_seconds=30)
    assert s3 == "COLD"
    assert any("visit intent is no" in r for r in r3)

    # Precedence: COLD precedes HOT (even if has_booked is True)
    s_prec, _ = compute_lead_score(
        profile={"visit_intent": "no"},
        has_booked=True,
        duration_seconds=40,
    )
    assert s_prec == "COLD"


def test_lead_score_hot_rules_and_boundaries():
    # Hot via booked site visit
    s_book, r_book = compute_lead_score(has_booked=True, duration_seconds=25)
    assert s_book == "HOT"
    assert "site visit booked" in r_book

    # Hot via qualified buyer: bhk + budget + timeline <= 3 + visit_intent == 'yes'
    # Boundary: timeline_months = 3 (HOT)
    prof_3m = {
        "bhk": 2,
        "budget_max_lakhs": 95,
        "timeline_months": 3,
        "visit_intent": "yes",
    }
    s_3m, r_3m = compute_lead_score(profile=prof_3m, duration_seconds=25)
    assert s_3m == "HOT"
    assert any("qualified buyer" in r for r in r_3m)

    # Boundary: timeline_months = 4 (NOT HOT -> drops to WARM)
    prof_4m = {
        "bhk": 2,
        "budget_max_lakhs": 95,
        "timeline_months": 4,
        "visit_intent": "yes",
    }
    s_4m, _ = compute_lead_score(profile=prof_4m, duration_seconds=25)
    assert s_4m == "WARM"

    # Boundary: visit_intent = "maybe" (NOT HOT -> drops to WARM)
    prof_maybe = {
        "bhk": 2,
        "budget_max_lakhs": 95,
        "timeline_months": 2,
        "visit_intent": "maybe",
    }
    s_maybe, _ = compute_lead_score(profile=prof_maybe, duration_seconds=25)
    assert s_maybe == "WARM"


def test_lead_score_warm_rules_and_boundaries():
    # Warm requires at least 2 of (bhk, budget_max_lakhs, timeline_months, visit_intent)
    # Exactly 2 set -> WARM
    prof_2 = {"bhk": 2, "budget_max_lakhs": 95}
    s_2, r_2 = compute_lead_score(profile=prof_2, duration_seconds=30)
    assert s_2 == "WARM"
    assert any("at least 2 criteria set" in r for r in r_2)

    # Exactly 1 set -> UNSCORED (boundary test!)
    prof_1 = {"bhk": 2}
    s_1, _ = compute_lead_score(profile=prof_1, duration_seconds=30)
    assert s_1 == "UNSCORED"

    # 0 criteria set -> UNSCORED
    s_0, _ = compute_lead_score(profile={}, duration_seconds=30)
    assert s_0 == "UNSCORED"


# ==============================================================================
# 5. POST-CALL SALES SUMMARY GENERATION (R5)
# ==============================================================================

def test_build_sales_lead_summary_omits_unset_fields():
    # Only bhk and budget are set. Everything else unset.
    summary = build_sales_lead_summary(
        name="Ramesh",
        score="WARM",
        profile={"bhk": 2, "budget_max_lakhs": 90},
        duration_seconds=45,
    )
    # Must include stored fields
    assert "Lead Ramesh is scored as WARM." in summary
    assert "Looking for 2 BHK." in summary
    assert "Maximum budget is 90 Lakhs." in summary
    assert "Call duration: 45 seconds." in summary

    # Must strictly omit unset fields
    assert "Timeline" not in summary
    assert "Home loan" not in summary
    assert "Objection" not in summary
    assert "Site visit booked" not in summary
    assert "Callback" not in summary


def test_build_sales_lead_summary_full_stored_fields():
    summary = build_sales_lead_summary(
        name="Priya",
        score="HOT",
        profile={
            "bhk": 3,
            "budget_max_lakhs": 140,
            "timeline_months": 2,
            "loan_needed": "yes",
            "objection": "possession",
            "visit_intent": "yes",
            "decision_maker": "family",
        },
        booking_state={
            "has_booked": True,
            "date": "2026-10-15",
            "time_slot": "15:00",
        },
        callback_state={
            "has_callback": True,
            "date": "2026-10-12",
            "time": "11:00",
        },
        duration_seconds=120,
        outcome="booked",
    )

    assert "Lead Priya is scored as HOT." in summary
    assert "Looking for 3 BHK." in summary
    assert "Maximum budget is 140 Lakhs." in summary
    assert "Timeline is 2 months." in summary
    assert "Home loan needed: Yes." in summary
    assert "Objection noted: possession." in summary
    assert "Site visit booked for 2026-10-15 at 15:00." in summary
    assert "Callback requested for 2026-10-12 at 11:00." in summary
    assert "Call duration: 120 seconds." in summary
    assert "Outcome: booked." in summary


# ==============================================================================
# 6. LOCAL FALLBACK ON UNREACHABLE API (Edge Case 9.7)
# ==============================================================================

@pytest.mark.asyncio
async def test_save_lead_profile_fallback_file_on_api_failure():
    # Use real ApiClient pointing to an invalid port to simulate network failure
    client = ApiClient(base_url="http://localhost:59999", max_retries=3, initial_backoff=0.01)

    call_id = "test_unreachable_call_999"
    payload = {
        "profile": {"bhk": 2, "budget_max_lakhs": 90},
        "score": "WARM",
        "score_reasons": ["at least 2 criteria set"],
        "last_summary": "Looking for 2 BHK. Maximum budget is 90 Lakhs.",
    }

    fallback_file = os.path.join(os.path.dirname(__file__), "..", "failed_profiles", f"{call_id}.json")
    if os.path.exists(fallback_file):
        os.remove(fallback_file)

    try:
        success = await client.save_lead_profile(call_id, payload)
        assert success is False
        assert os.path.exists(fallback_file)

        with open(fallback_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["score"] == "WARM"
        assert data["profile"]["bhk"] == 2
    finally:
        if os.path.exists(fallback_file):
            os.remove(fallback_file)
        await client.close()

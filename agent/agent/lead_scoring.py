"""Lead profile capture, deterministic scoring, and sales summary module.

Implements fixed, testable rules:
- Score rules: COLD, HOT, WARM, UNSCORED with deterministic reasons list.
- Post-call summary: strictly template-based English text derived solely from stored fields.
- Profile validation: strict bounds checking and caller turn evidence substring matching.
"""

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("voice_agent.lead_scoring")

ALLOWED_PROFILE_FIELDS = {
    "bhk",
    "budget_max_lakhs",
    "timeline_months",
    "loan_needed",
    "visit_intent",
    "objection",
    "decision_maker",
}

VALID_LOAN_NEEDED = {"yes", "no", "unknown"}
VALID_VISIT_INTENT = {"yes", "no", "maybe"}
VALID_OBJECTIONS = {"price", "location", "possession", "approvals", "loan", "other"}
VALID_DECISION_MAKERS = {"self", "family", "unknown"}


def normalize_evidence_text(s: str) -> str:
    """Normalizes text for substring evidence matching by stripping punctuation and extra whitespace."""
    if not s:
        return ""
    # Strip zero-width non-joiner and joiner
    cleaned = s.replace("\u200c", "").replace("\u200d", "")
    # Remove all punctuation (both Latin and Indic/Telugu: dots, commas, ?, !, danda, quotes, hyphens, etc.)
    cleaned = re.sub(r"[^\w\s]", " ", cleaned)
    # Collapse multiple whitespace and convert to lowercase
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def validate_profile_field_and_value(field: str, value: Any) -> Tuple[bool, Optional[str], Optional[Any]]:
    """Validates that field is allowed and value matches schema requirements.

    Returns:
        (is_valid, error_message, parsed_value)
    """
    f = (field or "").strip().lower()
    if f not in ALLOWED_PROFILE_FIELDS:
        return False, f"unknown field '{field}'", None

    if f == "bhk":
        # Must be 2 or 3
        try:
            # Handle string like '2BHK', '2', or int 2
            val_str = str(value).lower().replace("bhk", "").strip()
            val_int = int(val_str)
            if val_int in (2, 3):
                return True, None, val_int
        except (ValueError, TypeError):
            pass
        return False, "bhk must be 2 or 3", None

    elif f == "budget_max_lakhs":
        # Integer 20 to 500
        try:
            val_int = int(value)
            if 20 <= val_int <= 500:
                return True, None, val_int
        except (ValueError, TypeError):
            pass
        return False, "budget_max_lakhs must be integer between 20 and 500", None

    elif f == "timeline_months":
        # Integer 0 to 60
        try:
            val_int = int(value)
            if 0 <= val_int <= 60:
                return True, None, val_int
        except (ValueError, TypeError):
            pass
        return False, "timeline_months must be integer between 0 and 60", None

    elif f == "loan_needed":
        v_str = str(value).strip().lower()
        if v_str in VALID_LOAN_NEEDED:
            return True, None, v_str
        return False, "loan_needed must be yes, no, or unknown", None

    elif f == "visit_intent":
        v_str = str(value).strip().lower()
        if v_str in VALID_VISIT_INTENT:
            return True, None, v_str
        return False, "visit_intent must be yes, no, or maybe", None

    elif f == "objection":
        v_str = str(value).strip().lower()
        if v_str in VALID_OBJECTIONS:
            return True, None, v_str
        return False, "objection must be price, location, possession, approvals, loan, or other", None

    elif f == "decision_maker":
        v_str = str(value).strip().lower()
        if v_str in VALID_DECISION_MAKERS:
            return True, None, v_str
        return False, "decision_maker must be self, family, or unknown", None

    return False, f"unhandled field '{field}'", None


def check_caller_evidence(caller_words: str, recent_turns: List[str]) -> bool:
    """Verifies that caller_words is an exact substring of one of the caller's last 3 turns.

    Comparison is done after trimming spaces and ignoring punctuation.
    """
    clean_evidence = normalize_evidence_text(caller_words)
    if not clean_evidence:
        return False

    for turn_text in recent_turns:
        clean_turn = normalize_evidence_text(turn_text)
        if clean_evidence in clean_turn:
            return True

    return False


def compute_lead_score(
    profile: Optional[Dict[str, Any]] = None,
    has_booked: bool = False,
    marked_not_interested: bool = False,
    added_to_dnc: bool = False,
    outcome: Optional[str] = None,
    duration_seconds: Optional[int] = None,
) -> Tuple[str, List[str]]:
    """Computes deterministic lead score (COLD, HOT, WARM, UNSCORED) and decision reasons.

    Rules in strict precedence:
    1. Calls shorter than 20 s -> UNSCORED.
    2. COLD: lead marked not interested, or added to DNC, or visit_intent is 'no'.
    3. HOT: site visit is booked, OR (budget_max_lakhs and bhk are both set AND timeline_months <= 3 AND visit_intent == 'yes').
    4. WARM: at least 2 of bhk, budget_max_lakhs, timeline_months, visit_intent are set and not COLD or HOT.
    5. UNSCORED: everything else.
    """
    prof = profile or {}
    out = (outcome or "").strip().lower()

    # Rule 4 boundary: calls shorter than 20 s are UNSCORED
    if duration_seconds is not None and duration_seconds < 20:
        return "UNSCORED", [f"call duration under 20 seconds ({duration_seconds}s)"]

    # Rule 1: COLD
    cold_reasons = []
    if marked_not_interested or out == "not_interested":
        cold_reasons.append("lead marked not interested")
    if added_to_dnc or out == "dnc":
        cold_reasons.append("lead added to dnc")
    if str(prof.get("visit_intent", "")).lower() == "no":
        cold_reasons.append("visit intent is no")

    if cold_reasons:
        return "COLD", cold_reasons

    # Rule 2: HOT
    hot_reasons = []
    if has_booked or out == "booked":
        hot_reasons.append("site visit booked")
    else:
        has_budget = prof.get("budget_max_lakhs") is not None
        has_bhk = prof.get("bhk") is not None
        tl = prof.get("timeline_months")
        timeline_ok = (tl is not None and tl <= 3)
        visit_yes = (str(prof.get("visit_intent", "")).lower() == "yes")

        if has_budget and has_bhk and timeline_ok and visit_yes:
            hot_reasons.append(
                f"qualified buyer: bhk={prof.get('bhk')}, budget={prof.get('budget_max_lakhs')}L, "
                f"timeline={tl}m <= 3m, visit_intent=yes"
            )

    if hot_reasons:
        return "HOT", hot_reasons

    # Rule 3: WARM
    warm_candidates = ["bhk", "budget_max_lakhs", "timeline_months", "visit_intent"]
    set_fields = [k for k in warm_candidates if prof.get(k) is not None]
    if len(set_fields) >= 2:
        return "WARM", [f"at least 2 criteria set ({len(set_fields)}/4: {', '.join(set_fields)})"]

    # Rule 4: UNSCORED
    return "UNSCORED", ["insufficient criteria to qualify lead"]


def build_sales_lead_summary(
    name: Optional[str] = None,
    score: Optional[str] = None,
    profile: Optional[Dict[str, Any]] = None,
    booking_state: Optional[Dict[str, Any]] = None,
    callback_state: Optional[Dict[str, Any]] = None,
    duration_seconds: Optional[int] = None,
    outcome: Optional[str] = None,
) -> str:
    """Builds English post-call summary for the sales team strictly from stored fields.

    Only fields that are set are included. Omit any unset field completely.
    Never writes a sentence about anything that is not stored.
    """
    sentences: List[str] = []
    prof = profile or {}

    # 1. Name & Score
    lead_name = (name or "").strip()
    sc = (score or "").strip().upper()
    if lead_name and sc:
        sentences.append(f"Lead {lead_name} is scored as {sc}.")
    elif lead_name:
        sentences.append(f"Lead name is {lead_name}.")
    elif sc:
        sentences.append(f"Lead score is {sc}.")

    # 2. BHK
    bhk_val = prof.get("bhk")
    if bhk_val is not None:
        sentences.append(f"Looking for {bhk_val} BHK.")

    # 3. Budget
    budget_val = prof.get("budget_max_lakhs")
    if budget_val is not None:
        sentences.append(f"Maximum budget is {budget_val} Lakhs.")

    # 4. Timeline
    timeline_val = prof.get("timeline_months")
    if timeline_val is not None:
        sentences.append(f"Timeline is {timeline_val} months.")

    # 5. Loan
    loan_val = prof.get("loan_needed")
    if loan_val is not None:
        loan_clean = str(loan_val).strip().lower()
        loan_str = "Yes" if loan_clean == "yes" else ("No" if loan_clean == "no" else "Unknown")
        sentences.append(f"Home loan needed: {loan_str}.")

    # 6. Objections
    obj_val = prof.get("objection")
    if obj_val:
        sentences.append(f"Objection noted: {obj_val}.")

    # 7. Visit intent
    v_intent = prof.get("visit_intent")
    if v_intent:
        sentences.append(f"Visit intent: {v_intent}.")

    # 8. Decision maker
    d_maker = prof.get("decision_maker")
    if d_maker:
        sentences.append(f"Decision maker: {d_maker}.")

    # 9. Site Visit date and time
    b_state = booking_state or {}
    if b_state.get("has_booked"):
        v_date = b_state.get("date")
        v_time = b_state.get("time_slot") or b_state.get("time")
        if v_date and v_time:
            sentences.append(f"Site visit booked for {v_date} at {v_time}.")
        elif v_date:
            sentences.append(f"Site visit booked for {v_date}.")
        elif v_time:
            sentences.append(f"Site visit booked at {v_time}.")

    # 8. Callback time
    cb_state = callback_state or {}
    if cb_state.get("has_callback"):
        c_date = cb_state.get("date")
        c_time = cb_state.get("time")
        if c_date and c_time:
            sentences.append(f"Callback requested for {c_date} at {c_time}.")
        elif c_time:
            sentences.append(f"Callback requested at {c_time}.")

    # 9. Call duration
    if duration_seconds is not None and duration_seconds > 0:
        sentences.append(f"Call duration: {duration_seconds} seconds.")

    # 10. Outcome
    if outcome:
        sentences.append(f"Outcome: {outcome}.")

    return " ".join(sentences)

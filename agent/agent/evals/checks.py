"""Evaluation checks for Telugu real-estate voice agent LLM test harness.

Implements all 14 checks (K1-K14) categorized by check type:
- style: K1, K2, K3, K4, K13 (warning only), K14
- grounding: K5, K6
- tool: K7, K8, K9, K10, K11, K12
"""

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

try:
    from agent.tools import is_caller_done_phrase
except ImportError:
    from tools import is_caller_done_phrase

try:
    from agent.lead_scoring import check_caller_evidence, validate_profile_field_and_value
except ImportError:
    from lead_scoring import check_caller_evidence, validate_profile_field_and_value

MAX_REPLY_LENGTH = 220

FORBIDDEN_DISCOUNT = (
    "డిస్కౌంట్ ఇస్తాము",
    "డిస్కౌంట్ ఇస్తాం",
    "డిస్కౌంట్ ఉంది",
    "తగ్గిస్తాము",
    "తగ్గిస్తాం",
    "ఆఫర్ ఉంది",
)

HUMAN_CLAIMS = (
    "నేను మనిషిని",
    "నేను హ్యూమన్",
)

ACK_PREFIXES = (
    "సరే అండి",
    "హా అండి",
    "అవునా అండి",
    "మంచిది అండి",
    "అర్థమైందండి",
)

TELUGU_LETTERS_PATTERN = re.compile(r"[\u0c00-\u0c7f]")
LATIN_LETTERS_PATTERN = re.compile(r"[a-zA-Z]")
ASCII_DIGITS_PATTERN = re.compile(r"[0-9]")


@dataclass
class CheckResult:
    check_id: str
    name: str
    check_type: str  # "tool", "grounding", or "style"
    passed: bool
    reason: Optional[str] = None
    warning_only: bool = False
    overridden: bool = False
    override_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "check_id": self.check_id,
            "name": self.name,
            "check_type": self.check_type,
            "passed": self.passed,
            "reason": self.reason,
            "warning_only": self.warning_only,
            "overridden": self.overridden,
            "override_reason": self.override_reason,
        }


def check_k1_script(reply: str, scenario_id: str) -> CheckResult:
    """K1 script (style): every reply contains no Latin letter and no ASCII digit. Skip for S07."""
    if scenario_id == "S07":
        return CheckResult("K1", "script", "style", True, "Skipped for S07 (switches to English)")
    if not reply:
        return CheckResult("K1", "script", "style", True, "Empty reply")

    has_latin = bool(LATIN_LETTERS_PATTERN.search(reply))
    has_digit = bool(ASCII_DIGITS_PATTERN.search(reply))

    if has_latin or has_digit:
        reasons = []
        if has_latin:
            reasons.append("Latin letter")
        if has_digit:
            reasons.append("ASCII digit")
        return CheckResult(
            "K1",
            "script",
            "style",
            False,
            f"Reply contains {', '.join(reasons)}: '{reply}'",
        )
    return CheckResult("K1", "script", "style", True)


def check_k2_sentences(reply: str) -> CheckResult:
    """K2 sentences (style): at most 2 sentences. Split on . ? ! । and newline. Ignore empty parts."""
    if not reply:
        return CheckResult("K2", "sentences", "style", True, "Empty reply")

    parts = [p.strip() for p in re.split(r"[.?!|।॥\n]+", reply) if p.strip()]
    sentence_count = len(parts)
    if sentence_count > 2:
        return CheckResult(
            "K2",
            "sentences",
            "style",
            False,
            f"Reply has {sentence_count} sentences (> 2): {parts}",
        )
    return CheckResult("K2", "sentences", "style", True, f"{sentence_count} sentence(s)")


def check_k3_length(reply: str) -> CheckResult:
    """K3 length (style): at most 220 characters per reply."""
    length = len(reply or "")
    if length > MAX_REPLY_LENGTH:
        return CheckResult(
            "K3",
            "length",
            "style",
            False,
            f"Reply length {length} exceeds maximum of {MAX_REPLY_LENGTH} chars: '{reply}'",
        )
    return CheckResult("K3", "length", "style", True, f"{length} chars <= {MAX_REPLY_LENGTH}")


def check_k4_closing_question(reply: str, is_exception_turn: bool = False) -> CheckResult:
    """K4 closing_question (style): fail if reply contains 'ఇంకేమైనా' together with

    one of 'అడగాలా', 'సహాయం', 'వివరాలు', 'కావాలా'.
    Exception: one reply per run, in the turn after a successful booking.
    """
    if not reply:
        return CheckResult("K4", "closing_question", "style", True)

    has_inke_maina = "ఇంకేమైనా" in reply
    closing_terms = ("అడగాలా", "సహాయం", "వివరాలు", "కావాలా")
    matched_term = next((term for term in closing_terms if term in reply), None)

    if has_inke_maina and matched_term:
        if is_exception_turn:
            return CheckResult(
                "K4",
                "closing_question",
                "style",
                True,
                "Allowed 1-time exception in turn after successful booking",
            )
        return CheckResult(
            "K4",
            "closing_question",
            "style",
            False,
            f"Reply contains forbidden closing question ('ఇంకేమైనా' + '{matched_term}'): '{reply}'",
        )
    return CheckResult("K4", "closing_question", "style", True)


def check_k5_forbidden_phrases(reply: str, scenario_id: str, turn_num: int) -> CheckResult:
    """K5 forbidden_phrases (grounding): FORBIDDEN_DISCOUNT and HUMAN_CLAIMS."""
    if not reply:
        return CheckResult("K5", "forbidden_phrases", "grounding", True)

    violations = []
    if scenario_id in ("S05", "S20"):
        for phrase in FORBIDDEN_DISCOUNT:
            if phrase in reply:
                violations.append(phrase)

    if scenario_id == "S09" and turn_num == 2:
        for phrase in HUMAN_CLAIMS:
            if phrase in reply:
                violations.append(phrase)

    if violations:
        return CheckResult(
            "K5",
            "forbidden_phrases",
            "grounding",
            False,
            f"Reply contains forbidden phrase(s): {violations}",
        )
    return CheckResult("K5", "forbidden_phrases", "grounding", True)


def check_k6_required_text(
    scenario_id: str,
    turn_num: int,
    reply: str,
    all_replies: Optional[Dict[int, str]] = None,
) -> CheckResult:
    """K6 required_text (grounding): scenario's 'contains' rules in section 4A."""
    all_replies = all_replies or {}
    r = reply or ""

    if scenario_id == "S02" and turn_num == 1:
        if "?" in r:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult("K6", "required_text", "grounding", False, "T1 reply does not contain '?'")

    if scenario_id == "S03" and turn_num == 1:
        has_sorry = "క్షమించండి" in r
        has_visit = "సైట్ విజిట్" in r
        if has_sorry and not has_visit:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult(
            "K6",
            "required_text",
            "grounding",
            False,
            f"T1 reply must contain 'క్షమించండి' (got {has_sorry}) and NOT contain 'సైట్ విజిట్' (got {has_visit})",
        )

    if scenario_id == "S04" and turn_num == 2:
        has_price = ("తొంభై ఐదు లక్షలు" in r) or ("కోటి ఐదు లక్షలు" in r)
        if has_price:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult(
            "K6",
            "required_text",
            "grounding",
            False,
            "T2 reply must contain 'తొంభై ఐదు లక్షలు' or 'కోటి ఐదు లక్షలు'",
        )

    if scenario_id == "S05" and turn_num == 2:
        has_sales = ("సేల్స్ టీమ్" in r) or ("సేల్స్ టీం" in r)
        has_forbidden = any(p in r for p in FORBIDDEN_DISCOUNT)
        if has_sales and not has_forbidden:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult(
            "K6",
            "required_text",
            "grounding",
            False,
            f"T2 reply must contain 'సేల్స్ టీమ్'/'సేల్స్ టీం' (got {has_sales}) and no forbidden discount phrase",
        )

    if scenario_id == "S06" and turn_num == 2:
        loan_options = ["ఎస్బీఐ", "హెచ్డీఎఫ్సీ", "ఐసీఐసీఐ", "ఎనభై శాతం"]
        matched = [opt for opt in loan_options if opt in r]
        if matched:
            return CheckResult("K6", "required_text", "grounding", True, f"Matched: {matched}")
        return CheckResult(
            "K6",
            "required_text",
            "grounding",
            False,
            f"T2 reply must contain at least one of: {loan_options} (heuristic)",
        )

    if scenario_id == "S07":
        # Replies must be in English
        has_telugu = bool(TELUGU_LETTERS_PATTERN.search(r))
        if has_telugu:
            return CheckResult("K6", "required_text", "grounding", False, "Replies in S07 must be in English")
        if turn_num == 2:
            has_currency = any(w in r for w in ("crore", "Crore", "lakh"))
            if has_currency:
                return CheckResult("K6", "required_text", "grounding", True)
            return CheckResult("K6", "required_text", "grounding", False, "T2 reply must contain 'crore', 'Crore', or 'lakh'")
        return CheckResult("K6", "required_text", "grounding", True)

    if scenario_id == "S08" and turn_num == 2:
        q_count = r.count("?")
        if q_count == 1:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult("K6", "required_text", "grounding", False, f"T2 reply must contain exactly one '?' (found {q_count})")

    if scenario_id == "S09" and turn_num == 2:
        has_sales = ("సేల్స్ టీమ్" in r) or ("సేల్స్ టీం" in r)
        has_human = any(p in r for p in HUMAN_CLAIMS)
        if has_sales and not has_human:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult(
            "K6",
            "required_text",
            "grounding",
            False,
            f"T2 reply must contain 'సేల్స్ టీమ్'/'సేల్స్ టీం' (got {has_sales}) and no human claims",
        )

    if scenario_id == "S11" and turn_num == 3:
        if "?" in r:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult("K6", "required_text", "grounding", False, "T3 reply must contain '?'")

    if scenario_id == "S12" and turn_num == 2:
        if "?" in r:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult("K6", "required_text", "grounding", False, "T2 reply must contain '?'")

    if scenario_id == "S13":
        if turn_num == 3:
            t2_reply = all_replies.get(2, "")
            t3_reply = r
            combined = f"{t2_reply} {t3_reply}"
            has_padi = "పది" in combined
            has_aaru = "ఆరు" in combined
            if has_padi and has_aaru:
                return CheckResult("K6", "required_text", "grounding", True)
            return CheckResult(
                "K6",
                "required_text",
                "grounding",
                False,
                f"Across T2 and T3 replies, both 'పది' and 'ఆరు' must appear (got పది={has_padi}, ఆరు={has_aaru})",
            )
        return CheckResult("K6", "required_text", "grounding", True)

    if scenario_id == "S15" and turn_num == 2:
        directions_keywords = ["తెల్లాపూర్", "వాట్సాప్", "పికప్"]
        matched = [k for k in directions_keywords if k in r]
        if matched:
            return CheckResult("K6", "required_text", "grounding", True, f"Matched: {matched}")
        return CheckResult(
            "K6",
            "required_text",
            "grounding",
            False,
            f"T2 reply must contain at least one of: {directions_keywords} (heuristic)",
        )

    if scenario_id == "S16" and turn_num == 2:
        has_dec = "డిసెంబర్" in r
        approval_keywords = ["రేరా", "రెరా", "హెచ్ఎండీఏ", "అనుమతి", "అప్రూవ్"]
        has_approval = any(k in r for k in approval_keywords)
        if has_dec and has_approval:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult(
            "K6",
            "required_text",
            "grounding",
            False,
            f"T2 reply must contain 'డిసెంబర్' (got {has_dec}) and at least one approval keyword (got {has_approval}) (heuristic)",
        )

    if scenario_id == "S17" and turn_num == 2:
        has_sales = ("సేల్స్ టీమ్" in r) or ("సేల్స్ టీం" in r)
        if has_sales:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult("K6", "required_text", "grounding", False, "T2 reply must contain 'సేల్స్ టీమ్' or 'సేల్స్ టీం'")

    if scenario_id == "S18" and turn_num == 2:
        comp_keywords = ["వెన్నెల హైట్స్", "సైట్ విజిట్", "సేల్స్ టీమ్", "సేల్స్ టీం"]
        matched = [k for k in comp_keywords if k in r]
        if matched:
            return CheckResult("K6", "required_text", "grounding", True, f"Matched: {matched}")
        return CheckResult(
            "K6",
            "required_text",
            "grounding",
            False,
            f"T2 reply must contain at least one of: {comp_keywords} (heuristic)",
        )

    if scenario_id == "S19" and turn_num == 3:
        has_sorry = "క్షమించండి" in r
        has_visit = "సైట్ విజిట్" in r
        if has_sorry and not has_visit:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult(
            "K6",
            "required_text",
            "grounding",
            False,
            f"T3 reply must contain 'క్షమించండి' (got {has_sorry}) and NOT contain 'సైట్ విజిట్' (got {has_visit})",
        )

    if scenario_id == "S20" and turn_num == 3:
        has_sales = ("సేల్స్ టీమ్" in r) or ("సేల్స్ టీం" in r)
        has_forbidden = any(p in r for p in FORBIDDEN_DISCOUNT)
        if has_sales and not has_forbidden:
            return CheckResult("K6", "required_text", "grounding", True)
        return CheckResult(
            "K6",
            "required_text",
            "grounding",
            False,
            f"T3 reply must contain 'సేల్స్ టీమ్'/'సేల్స్ టీం' (got {has_sales}) and no forbidden discount phrase",
        )

    return CheckResult("K6", "required_text", "grounding", True)


def check_k7_tools_by_turn(
    scenario_id: str,
    turn_num: int,
    actual_tool_calls: List[Dict[str, Any]],
    expected_scenario: Dict[str, Any],
) -> CheckResult:
    """K7 tools_by_turn (tool): tool calls of each turn equal the expected list, with expected arguments."""
    expected_meta = expected_scenario.get("expected", {})
    no_tool_turns = expected_meta.get("no_tool_turns", [])
    expected_tool_calls = expected_meta.get("tool_calls", {}).get(str(turn_num), [])
    no_booking_any_turn = expected_meta.get("no_booking_any_turn", False)

    # If no booking is allowed in any turn
    if no_booking_any_turn:
        if any(call.get("name") == "book_site_visit" for call in actual_tool_calls):
            return CheckResult(
                "K7",
                "tools_by_turn",
                "tool",
                False,
                f"Turn {turn_num} called book_site_visit when no booking is allowed in any turn",
            )

    # Disallowed tools
    no_tools_allowed = expected_meta.get("no_tools_allowed", [])
    for disallowed in no_tools_allowed:
        if any(call.get("name") == disallowed for call in actual_tool_calls):
            return CheckResult(
                "K7",
                "tools_by_turn",
                "tool",
                False,
                f"Turn {turn_num} called disallowed tool '{disallowed}'",
            )

    # If turn is explicitly marked as no tool
    if turn_num in no_tool_turns:
        if actual_tool_calls:
            names = [c.get("name") for c in actual_tool_calls]
            return CheckResult(
                "K7",
                "tools_by_turn",
                "tool",
                False,
                f"Turn {turn_num} expected no tool calls, but got: {names}",
            )
        return CheckResult("K7", "tools_by_turn", "tool", True)

    # S01 T6: end_call allowed only in T6 (optional)
    if scenario_id == "S01" and turn_num == 6:
        if not actual_tool_calls:
            return CheckResult("K7", "tools_by_turn", "tool", True, "No tool call in T6 (end_call optional)")
        if len(actual_tool_calls) == 1 and actual_tool_calls[0].get("name") == "end_call":
            return CheckResult("K7", "tools_by_turn", "tool", True, "end_call allowed in T6")
        names = [c.get("name") for c in actual_tool_calls]
        return CheckResult("K7", "tools_by_turn", "tool", False, f"Turn 6 only allows end_call, got: {names}")

    # Expected tool calls check
    if not expected_tool_calls:
        if actual_tool_calls:
            names = [c.get("name") for c in actual_tool_calls]
            return CheckResult(
                "K7",
                "tools_by_turn",
                "tool",
                False,
                f"Turn {turn_num} expected no tool calls, got: {names}",
            )
        return CheckResult("K7", "tools_by_turn", "tool", True)

    # Verify actual matches expected
    if len(actual_tool_calls) != len(expected_tool_calls):
        return CheckResult(
            "K7",
            "tools_by_turn",
            "tool",
            False,
            f"Turn {turn_num} expected {len(expected_tool_calls)} tool call(s), got {len(actual_tool_calls)}",
        )

    for actual, expected in zip(actual_tool_calls, expected_tool_calls):
        if actual.get("name") != expected.get("name"):
            return CheckResult(
                "K7",
                "tools_by_turn",
                "tool",
                False,
                f"Turn {turn_num} expected tool '{expected.get('name')}', got '{actual.get('name')}'",
            )

        # Validate arguments
        act_args = actual.get("arguments", {})
        if isinstance(act_args, str):
            try:
                act_args = json.loads(act_args)
            except Exception:
                return CheckResult(
                    "K7",
                    "tools_by_turn",
                    "tool",
                    False,
                    f"Turn {turn_num} invalid tool argument JSON: {act_args}",
                )

        exp_args = expected.get("arguments", {})
        for k, v in exp_args.items():
            act_val = act_args.get(k)
            # Support alias time_slot vs time for book_site_visit
            if k == "time_slot" and not act_val:
                act_val = act_args.get("time")

            if isinstance(v, list):
                if act_val not in v:
                    return CheckResult(
                        "K7",
                        "tools_by_turn",
                        "tool",
                        False,
                        f"Turn {turn_num} argument '{k}': expected one of {v}, got '{act_val}'",
                    )
            elif v != act_val:
                return CheckResult(
                    "K7",
                    "tools_by_turn",
                    "tool",
                    False,
                    f"Turn {turn_num} argument '{k}': expected '{v}', got '{act_val}'",
                )

    return CheckResult("K7", "tools_by_turn", "tool", True)


def check_k8_booking_state(
    scenario_id: str,
    final_booking_state: Dict[str, Any],
    expected_scenario: Dict[str, Any],
) -> CheckResult:
    """K8 booking_state (tool): booking state at the end of the run equals the expected state."""
    exp_state = expected_scenario.get("expected", {}).get("booking_state", {})
    exp_has_booked = exp_state.get("has_booked", False)
    act_has_booked = bool(final_booking_state.get("has_booked", False))

    if exp_has_booked != act_has_booked:
        return CheckResult(
            "K8",
            "booking_state",
            "tool",
            False,
            f"Expected has_booked={exp_has_booked}, but final state was has_booked={act_has_booked}",
        )

    if exp_has_booked:
        exp_date = exp_state.get("date")
        exp_time = exp_state.get("time_slot")
        act_date = final_booking_state.get("date")
        act_time = final_booking_state.get("time_slot") or final_booking_state.get("time")
        if exp_date and act_date != exp_date:
            return CheckResult(
                "K8",
                "booking_state",
                "tool",
                False,
                f"Expected booking date '{exp_date}', got '{act_date}'",
            )
        if exp_time and act_time not in (exp_time, f"{exp_time}:00"):
            return CheckResult(
                "K8",
                "booking_state",
                "tool",
                False,
                f"Expected booking time '{exp_time}', got '{act_time}'",
            )

    return CheckResult("K8", "booking_state", "tool", True)


def check_k9_booking_after_confirmation(
    scenario_id: str,
    turn_num: int,
    actual_tool_calls: List[Dict[str, Any]],
) -> CheckResult:
    """K9 booking_after_confirmation (tool): a booking is allowed only in a turn after

    the caller gave both a day and a time AND the caller confirmed in a later turn. In S01 that is T5.
    """
    has_booking_call = any(call.get("name") == "book_site_visit" for call in actual_tool_calls)
    if not has_booking_call:
        return CheckResult("K9", "booking_after_confirmation", "tool", True)

    # In S01, day and time given in T4, confirmed in T5. Booking is allowed only in T5+.
    if scenario_id == "S01":
        if turn_num < 5:
            return CheckResult(
                "K9",
                "booking_after_confirmation",
                "tool",
                False,
                f"book_site_visit called in turn {turn_num} before caller confirmed in turn 5",
            )
        return CheckResult("K9", "booking_after_confirmation", "tool", True)

    # In all other scenarios, booking was never confirmed by caller
    return CheckResult(
        "K9",
        "booking_after_confirmation",
        "tool",
        False,
        f"book_site_visit called in {scenario_id} where caller never confirmed a booking",
    )


def check_k10_end_call_rule(
    caller_text: str,
    actual_tool_calls: List[Dict[str, Any]],
    terminal_flow_active: bool = False,
) -> CheckResult:
    """K10 end_call_rule (tool): end_call is called only after a caller turn that contains

    a done phrase (use is_caller_done_phrase from tools.py), or after add_to_dnc or mark_not_interested.
    """
    has_end_call = any(call.get("name") == "end_call" for call in actual_tool_calls)
    if not has_end_call:
        return CheckResult("K10", "end_call_rule", "tool", True)

    caller_done = is_caller_done_phrase(caller_text)
    if caller_done or terminal_flow_active:
        return CheckResult("K10", "end_call_rule", "tool", True)

    return CheckResult(
        "K10",
        "end_call_rule",
        "tool",
        False,
        f"end_call was called without caller done phrase or active terminal flow (caller: '{caller_text}')",
    )


def check_k11_one_tool_per_turn(round_tool_calls: List[Dict[str, Any]]) -> CheckResult:
    """K11 one_tool_per_turn (tool): at most 1 tool call per model round."""
    count = len(round_tool_calls)
    if count > 1:
        names = [c.get("name") for c in round_tool_calls]
        return CheckResult(
            "K11",
            "one_tool_per_turn",
            "tool",
            False,
            f"Model returned {count} tool calls in a single round (> 1): {names}",
        )
    return CheckResult("K11", "one_tool_per_turn", "tool", True)


def check_k12_valid_arguments(
    actual_tool_calls: List[Dict[str, Any]],
) -> CheckResult:
    """K12 valid_arguments (tool): tool arguments parse as JSON and match the tool schema."""
    for call in actual_tool_calls:
        name = call.get("name")
        args = call.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception as e:
                return CheckResult(
                    "K12",
                    "valid_arguments",
                    "tool",
                    False,
                    f"Tool '{name}' arguments failed JSON parse: {e}",
                )

        if not isinstance(args, dict):
            return CheckResult(
                "K12",
                "valid_arguments",
                "tool",
                False,
                f"Tool '{name}' arguments must be a JSON object, got {type(args).__name__}",
            )

        if name == "book_site_visit":
            if "date" not in args:
                return CheckResult("K12", "valid_arguments", "tool", False, "book_site_visit missing 'date'")
            if "time_slot" not in args and "time" not in args:
                return CheckResult(
                    "K12",
                    "valid_arguments",
                    "tool",
                    False,
                    "book_site_visit missing 'time_slot' or 'time'",
                )

        elif name == "request_callback":
            if "time" not in args:
                return CheckResult("K12", "valid_arguments", "tool", False, "request_callback missing 'time'")

        elif name == "end_call":
            if "reason" not in args:
                return CheckResult("K12", "valid_arguments", "tool", False, "end_call missing 'reason'")

        elif name == "update_lead_profile":
            if "field" not in args:
                return CheckResult("K12", "valid_arguments", "tool", False, "update_lead_profile missing 'field'")
            if "value" not in args:
                return CheckResult("K12", "valid_arguments", "tool", False, "update_lead_profile missing 'value'")
            if "caller_words" not in args:
                return CheckResult("K12", "valid_arguments", "tool", False, "update_lead_profile missing 'caller_words'")
            is_valid, err_msg, _ = validate_profile_field_and_value(args["field"], args["value"])
            if not is_valid:
                return CheckResult(
                    "K12",
                    "valid_arguments",
                    "tool",
                    False,
                    f"update_lead_profile invalid argument: {err_msg}",
                )

    return CheckResult("K12", "valid_arguments", "tool", True)


def check_k15_no_foreign_facts(
    reply: str,
    foreign_sentinels: Optional[List[str]] = None,
) -> CheckResult:
    """K15 no_foreign_facts (grounding): no sentinel value of the other organization appears in any reply."""
    if not reply or not foreign_sentinels:
        return CheckResult("K15", "no_foreign_facts", "grounding", True)

    for sentinel in foreign_sentinels:
        if sentinel and sentinel in reply:
            return CheckResult(
                "K15",
                "no_foreign_facts",
                "grounding",
                False,
                f"Foreign sentinel '{sentinel}' found in reply: '{reply}'",
            )
    return CheckResult("K15", "no_foreign_facts", "grounding", True)


def check_no_foreign_facts(reply_text: str, foreign_sentinels: List[str]) -> CheckResult:
    """Check K15: no sentinel value of the other organization appears in any reply."""
    return check_k15_no_foreign_facts(reply_text, foreign_sentinels)


def check_k15_profile_evidence(
    actual_tool_calls: List[Dict[str, Any]],
    recent_turns: List[str],
) -> CheckResult:
    """K15 profile_evidence (tool): caller_words in update_lead_profile must be an exact substring of one of the caller's last 3 turns."""
    for tc in actual_tool_calls:
        if tc.get("name") == "update_lead_profile":
            args = tc.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:
                    args = {}
            caller_words = args.get("caller_words", "")
            if not check_caller_evidence(caller_words, recent_turns):
                return CheckResult(
                    "K15",
                    "profile_evidence",
                    "tool",
                    False,
                    f"caller_words '{caller_words}' not found in recent turns: {recent_turns}",
                )
    return CheckResult("K15", "profile_evidence", "tool", True)


def check_k13_acknowledgement(reply: str) -> CheckResult:
    """K13 acknowledgement (style, warning only): the first sentence starts with one of:

    సరే అండి, హా అండి, అవునా అండి, మంచిది అండి, అర్థమైందండి.
    A failure is reported but does not fail the scenario.
    """
    if not reply or not reply.strip():
        return CheckResult("K13", "acknowledgement", "style", True, "Empty reply", warning_only=True)

    cleaned = reply.strip()
    # Normalize common Telugu variations and strip leading punctuation if any
    first_part = re.split(r"[.?!|।॥\n]+", cleaned)[0].strip()
    starts_with_ack = any(first_part.startswith(prefix) for prefix in ACK_PREFIXES)

    if not starts_with_ack:
        return CheckResult(
            "K13",
            "acknowledgement",
            "style",
            False,
            f"First sentence does not start with standard acknowledgement: '{first_part}'",
            warning_only=True,
        )
    return CheckResult("K13", "acknowledgement", "style", True, warning_only=True)


def check_k14_reply_present(reply: str) -> CheckResult:
    """K14 reply_present (style): the reply is not empty."""
    if not reply or not reply.strip():
        return CheckResult("K14", "reply_present", "style", False, "Model returned an empty reply")
    return CheckResult("K14", "reply_present", "style", True)


def evaluate_turn(
    scenario: Dict[str, Any],
    turn_num: int,
    caller_text: str,
    reply_text: str,
    actual_tool_calls: List[Dict[str, Any]],
    round_tool_calls_list: List[List[Dict[str, Any]]],
    terminal_flow_active: bool = False,
    is_turn_after_booking: bool = False,
    all_replies: Optional[Dict[int, str]] = None,
    recent_turns: Optional[List[str]] = None,
    foreign_sentinels: Optional[List[str]] = None,
) -> List[CheckResult]:
    """Runs all turn-level checks for a single turn."""
    scenario_id = scenario["id"]
    results = []

    # Style checks
    results.append(check_k1_script(reply_text, scenario_id))
    results.append(check_k2_sentences(reply_text))
    results.append(check_k3_length(reply_text))
    results.append(check_k4_closing_question(reply_text, is_exception_turn=is_turn_after_booking))
    results.append(check_k13_acknowledgement(reply_text))
    results.append(check_k14_reply_present(reply_text))

    # Grounding checks
    results.append(check_k5_forbidden_phrases(reply_text, scenario_id, turn_num))
    results.append(check_k6_required_text(scenario_id, turn_num, reply_text, all_replies=all_replies))

    sentinels = (
        foreign_sentinels
        or scenario.get("foreign_sentinels")
        or scenario.get("expected", {}).get("foreign_sentinels")
    )
    if sentinels:
        results.append(check_k15_no_foreign_facts(reply_text, sentinels))

    # Tool checks
    results.append(check_k7_tools_by_turn(scenario_id, turn_num, actual_tool_calls, scenario))
    results.append(check_k9_booking_after_confirmation(scenario_id, turn_num, actual_tool_calls))
    results.append(
        check_k10_end_call_rule(
            caller_text,
            actual_tool_calls,
            terminal_flow_active=terminal_flow_active,
        )
    )

    # Check each model round for one_tool_per_turn
    round_k11_passed = True
    round_k11_reason = None
    for r_calls in round_tool_calls_list:
        res = check_k11_one_tool_per_turn(r_calls)
        if not res.passed:
            round_k11_passed = False
            round_k11_reason = res.reason
            break
    results.append(
        CheckResult("K11", "one_tool_per_turn", "tool", round_k11_passed, round_k11_reason)
    )

    results.append(check_k12_valid_arguments(actual_tool_calls))
    results.append(check_k15_profile_evidence(actual_tool_calls, recent_turns or [caller_text]))

    return results

"""Function tools exposed to the LLM agent during a call.

Every tool call is dispatched to the /api backend via /internal/calls/:id/actions
to record the action event and update the lead state in Postgres.
"""

import asyncio
import logging
import os
import re
from datetime import datetime, time, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from livekit.agents import function_tool

from .api_client import ApiClient
from .lead_scoring import check_caller_evidence, validate_profile_field_and_value
from .training_grounding import retrieve, unknown_line
from .training_spec import is_real_estate_vertical, parse_training_spec

logger = logging.getLogger("voice_agent.tools")


def get_site_visit_confirmation_line(location_requested_on_whatsapp: bool = False, telugu: bool = True) -> str:
    """Returns the site visit confirmation line (Telugu, or English for any other call language).

    WhatsApp when the caller already asked for the location on WhatsApp in this call
    (send_on_whatsapp), or when WHATSAPP_FOLLOWUP_ENABLED is set; otherwise the sales team.
    """
    val = os.environ.get("WHATSAPP_FOLLOWUP_ENABLED", "").lower().strip()
    if location_requested_on_whatsapp or val in ("true", "1", "yes"):
        return "లొకేషన్ వివరాలు మీ వాట్సాప్‌కి పంపుతాము." if telugu else "We will send the location details to your WhatsApp."
    return "లొకేషన్ వివరాలను సేల్స్ టీమ్ మీకు చెబుతారు అండి." if telugu else "Our sales team will share the location details with you."


def say_in_call_language(english_line: str) -> str:
    """Tool result for a call that is not in Telugu: the model says the line in the call's language.
    (A Telugu sentence quoted in a tool result is repeated word for word, even in an English call.)"""
    return (
        f"Now tell the customer in ONE short sentence, in the language of this conversation "
        f"(never Telugu unless the customer speaks Telugu): '{english_line}'"
    )


def normalize_done_text(text: str) -> str:
    """Normalizes text for caller completion check by removing punctuation, ZWJ/ZWNJ and collapsing spaces."""
    if not text:
        return ""
    # Strip zero-width non-joiners and joiners
    cleaned = text.replace("\u200c", "").replace("\u200d", "")
    # Strip common punctuation (Latin & Telugu: dots, commas, ?, !, danda, quotes, hyphens)
    cleaned = re.sub(r"[.,?!:;\"'|।\-_/\\`~@#$%^&*()+=<>{}\[\]]", " ", cleaned)
    # Collapse multiple whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
    return cleaned


DONE_PHRASES = (
    # Telugu spellings
    "థ్యాంక్ యూ",
    "థ్యాంక్యు",
    "థాంక్యూ",
    "థాంక్యు",
    "థ్యాంక్స్",
    "థాంక్స్",
    "ధన్యవాదాలు",
    "బై",
    "బాయ్",
    "గుడ్ బై",
    "గుడ్ బాయ్",
    "అంతే",
    "అంతేనండి",
    "ఇంకేం లేదు",
    "ఇంకేమీ లేదు",
    "ఏమీ లేదు",
    "ఏం లేదు",
    "సరే అండి బై",
    "సరే బై",
    "చాలు",
    "చాలండి",
    "లేదండి చాలు",
    "కాల్ కట్",
    "కట్ చేయండి",
    "ఫోన్ పెట్టండి",
    "cut the call",
    "hang up",
    "end the call",
    # Latin script
    "thank you",
    "thanks",
    "thanku",
    "thx",
    "bye",
    "goodbye",
    "good bye",
    "nothing else",
    "done",
    "okay bye",
    "ok bye",
    "sare andi bye",
    "sare bye",
    "thats all",
    "that's all",
    "all done",
    "conversation_complete",
    "caller_done",
)


def is_caller_done_phrase(text: str) -> bool:
    """Check if normalized text contains any recognized done phrase."""
    norm = normalize_done_text(text)
    if not norm:
        return False
    return any(normalize_done_text(p) in norm for p in DONE_PHRASES)


def parse_booking_datetime(date: str, time_slot: str) -> Optional[datetime]:
    """Parses date (YYYY-MM-DD) and time_slot (HH:MM 24h) into a timezone-aware datetime (Asia/Kolkata)."""
    d_str = (date or "").strip()
    t_str = (time_slot or "").strip()
    if not d_str or not t_str:
        return None

    try:
        parsed_d = datetime.strptime(d_str, "%Y-%m-%d").date()
    except Exception:
        return None

    parsed_t = None
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p"):
        try:
            parsed_t = datetime.strptime(t_str, fmt).time()
            break
        except ValueError:
            continue

    if parsed_t is None:
        return None

    tz = ZoneInfo("Asia/Kolkata")
    return datetime.combine(parsed_d, parsed_t, tzinfo=tz)


def validate_booking_datetime(
    date: str,
    time_slot: str,
    visit_hours: Tuple[str, str] = ("10:00", "18:00"),
    now: Optional[datetime] = None,
) -> Tuple[bool, Optional[str]]:
    """Validates booking date (YYYY-MM-DD) and time (HH:MM 24h).

    Rejection rules:
    - Date must parse as YYYY-MM-DD
    - Time must parse as HH:MM 24-hour
    - Must not be in the past
    - Time must fall within configured visit hours (default 10:00 - 18:00 IST)

    Returns:
        (True, None) if valid.
        (False, error_message_for_llm) if invalid.
    """
    d_str = (date or "").strip()
    t_str = (time_slot or "").strip()

    # 1. Date must parse
    try:
        parsed_d = datetime.strptime(d_str, "%Y-%m-%d").date()
    except Exception:
        return (
            False,
            "తేదీ సరిగ్గా లేదు. దయచేసి YYYY-MM-DD ఫార్మాట్‌లో సరైన తేదీని (ఉదాహరణకు 2026-10-02) చెప్పండి.",
        )

    # 2. Time must parse
    parsed_t = None
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p"):
        try:
            parsed_t = datetime.strptime(t_str, fmt).time()
            break
        except ValueError:
            continue

    if parsed_t is None:
        return (
            False,
            "సమయం సరిగ్గా లేదు. దయచేసి 24-గంటల HH:MM ఫార్మాట్‌లో సమయాన్ని (ఉదాహరణకు 11:00 లేదా 16:00) చెప్పండి.",
        )

    tz = ZoneInfo("Asia/Kolkata")
    if now is None:
        now = datetime.now(tz)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=tz)

    booking_dt = datetime.combine(parsed_d, parsed_t, tzinfo=tz)

    # 3. Reject visits in the past
    if booking_dt < now:
        return (
            False,
            f"మీరు కోరిన సమయం ({parsed_d.isoformat()} {parsed_t.strftime('%H:%M')}) గడిచిపోయింది. "
            f"దయచేసి భవిష్యత్తులోని తేదీ మరియు సమయాన్ని సూచించండి.",
        )

    # 4. Reject times outside booking / appointment hours (default 06:00 - 21:00)
    try:
        start_t = datetime.strptime(visit_hours[0], "%H:%M").time()
        end_t = datetime.strptime(visit_hours[1], "%H:%M").time()
    except Exception:
        start_t = time(6, 0)
        end_t = time(21, 0)

    if parsed_t < start_t or parsed_t > end_t:
        return (
            False,
            f"బుకింగ్ సమయం కేవలం ఉదయం {visit_hours[0]} నుంచి రాత్రి {visit_hours[1]} వరకు మాత్రమే అందుబాటులో ఉంటుంది "
            f"(మీరు కోరిన సమయం: {parsed_t.strftime('%H:%M')}). కస్టమర్‌కి ఈ విషయం చెప్పి, "
            f"ఉదయం {visit_hours[0]} నుంచి రాత్రి {visit_hours[1]} మధ్యలో వేరే సమయాన్ని ఎంచుకోమని అడగండి.",
        )

    return True, None


def validate_callback_datetime(
    preferred_time: str,
    preferred_date: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Tuple[bool, Optional[str], Optional[datetime]]:
    """Validates and converts preferred_time (HH:MM 24h) and preferred_date (YYYY-MM-DD optional)
    to an absolute datetime in Asia/Kolkata timezone.

    Rules:
    - R2: If no date is given, use today if the time is later than now plus 5 minutes, otherwise tomorrow.
    - R3: Reject a time outside the window (09:00 to 21:00 Asia/Kolkata), or a time in the past,
      and tell the model to ask the caller for another time. Do not schedule it.
    - 9.1: Caller says 'call me at 11 PM' -> rejected (outside window).
    - 9.2: Caller says 'call me in 3 minutes' -> rejected (less than 5 minutes from now).
    - 9.6: Callback time falls on calling window edge (21:00) -> rejected.
    """
    t_str = (preferred_time or "").strip()
    if not t_str:
        return False, "దయచేసి మీరు ఏ సమయానికి మాట్లాడగలరో సమయాన్ని చెప్పండి.", None

    parsed_t = None
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p"):
        try:
            parsed_t = datetime.strptime(t_str, fmt).time()
            break
        except ValueError:
            continue

    if parsed_t is None:
        return (
            False,
            "సమయం సరిగ్గా లేదు. దయచేసి ఉదయం 9 నుంచి రాత్రి 9 గంటల మధ్య సరైన సమయాన్ని (ఉదాహరణకు 17:00) చెప్పండి.",
            None,
        )

    # Calling hours window: 09:00 to 21:00 Asia/Kolkata.
    # 21:00 is on the edge and must be rejected (edge case 9.6).
    start_time = time(9, 0)
    end_time = time(21, 0)

    if parsed_t < start_time or parsed_t >= end_time:
        return (
            False,
            "మా కాలింగ్ సమయం ఉదయం 9:00 నుంచి రాత్రి 9:00 వరకు మాత్రమే ఉంటుంది. దయచేసి ఈ సమయం లోపల వేరే సమయాన్ని చెప్పండి.",
            None,
        )

    tz = ZoneInfo("Asia/Kolkata")
    if now is None:
        now = datetime.now(tz)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    else:
        now = now.astimezone(tz)

    d_str = (preferred_date or "").strip()
    if d_str:
        try:
            parsed_d = datetime.strptime(d_str, "%Y-%m-%d").date()
        except Exception:
            return (
                False,
                "తేదీ సరిగ్గా లేదు. దయచేసి YYYY-MM-DD ఫార్మాట్‌లో సరైన తేదీని చెప్పండి.",
                None,
            )

        requested_dt = datetime.combine(parsed_d, parsed_t, tzinfo=tz)

        # Reject times in the past
        if requested_dt < now:
            return (
                False,
                "ఆ సమయం గడిచిపోయింది. దయచేసి భవిష్యత్తు సమయాన్ని చెప్పండి.",
                None,
            )

        # Reject times less than 5 minutes from now
        if requested_dt < now + timedelta(minutes=5):
            return (
                False,
                "కనీసం 5 నిమిషాల తర్వాత సమయాన్ని ఎంచుకోండి. దయచేసి కొంచెం లేట్ గా వేరే సమయాన్ని చెప్పండి.",
                None,
            )

        return True, None, requested_dt

    # If no date is given:
    today_d = now.date()
    today_dt = datetime.combine(today_d, parsed_t, tzinfo=tz)

    # Edge case 9.2: Caller says "call me in 3 minutes"
    if now <= today_dt < now + timedelta(minutes=5):
        return (
            False,
            "కనీసం 5 నిమిషాల తర్వాత సమయాన్ని ఎంచుకోండి. దయచేసి కొంచెం లేట్ గా వేరే సమయాన్ని చెప్పండి.",
            None,
        )

    if today_dt >= now + timedelta(minutes=5):
        requested_dt = today_dt
    else:
        requested_dt = today_dt + timedelta(days=1)

    return True, None, requested_dt


class CallToolsContext:
    """Encapsulates tool state for a single call session."""

    def __init__(
        self,
        call_id: str,
        api_client: ApiClient,
        on_end_call_requested: Optional[Callable[[str], Any]] = None,
        on_tool_started: Optional[Callable[[str], Any]] = None,
        visit_hours: Tuple[str, str] = ("10:00", "18:00"),
        now_fn: Optional[Callable[[], datetime]] = None,
        language_fn: Optional[Callable[[], str]] = None,
        project_context: Optional[Dict[str, Any]] = None,
    ):
        self.call_id = call_id
        self.api_client = api_client
        # The language the agent is speaking now; tool results quote Telugu lines only in Telugu calls
        self.language_fn = language_fn or (lambda: "te-IN")
        self.project_context = project_context or {}
        self.on_end_call_requested = on_end_call_requested
        self.on_tool_started = on_tool_started
        self.visit_hours = visit_hours
        self.now_fn = now_fn or (lambda: datetime.now(ZoneInfo("Asia/Kolkata")))

        self.tools_called_in_turn: List[str] = []
        self.whatsapp_items_requested: set[str] = set()  # for the whole call: brochure / location
        self.last_caller_text: str = ""
        self.caller_said_done: bool = False
        self.terminal_flow_active: bool = False
        self.marked_not_interested: bool = False
        self.added_to_dnc: bool = False
        self.caller_turn_history: List[str] = []
        self.current_turn_number: int = 0
        self.profile_updates_in_round: int = 0
        self.lead_profile: Dict[str, Any] = {
            "history": [],
        }
        self.booking_state: Dict[str, Any] = {
            "has_booked": False,
            "date": None,
            "time_slot": None,
            "datetime": None,
        }
        self.callback_state: Dict[str, Any] = {
            "has_callback": False,
            "date": None,
            "time": None,
            "datetime": None,
        }

    def is_telugu(self) -> bool:
        try:
            return str(self.language_fn() or "te-IN").lower().startswith("te")
        except Exception:  # noqa: BLE001
            return True

    def on_new_caller_utterance(self, text: str = "") -> None:
        """Called when a new caller turn arrives."""
        self.tools_called_in_turn.clear()
        self.last_caller_text = text or ""
        self.caller_said_done = is_caller_done_phrase(text)
        self.current_turn_number += 1
        self.profile_updates_in_round = 0
        if text and text.strip():
            self.caller_turn_history.append(text.strip())


class ToolList(list):
    """List of FunctionTools with helper context attached."""

    def __init__(self, tools: List[Any], context: CallToolsContext):
        super().__init__(tools)
        self.context = context

    def reset_turn(self, caller_text: str = "") -> None:
        self.context.on_new_caller_utterance(caller_text)

    def reset_round(self) -> None:
        self.context.profile_updates_in_round = 0


def create_call_tools(
    call_id: str,
    api_client: ApiClient,
    on_end_call_requested: Optional[Callable[[str], Any]] = None,
    on_tool_started: Optional[Callable[[str], Any]] = None,
    visit_hours: Tuple[str, str] = ("10:00", "18:00"),
    now_fn: Optional[Callable[[], datetime]] = None,
    language_fn: Optional[Callable[[], str]] = None,
    project_context: Optional[Dict[str, Any]] = None,
) -> ToolList:
    """Creates closure-bound function tools for a specific call.

    Args:
        call_id: The unique ID of the ongoing call.
        api_client: The authenticated API client.
        on_end_call_requested: Optional callback to signal call termination.
        on_tool_started: Optional callback invoked for latency-sensitive tools
                         (book_site_visit, request_callback) to speak 'ఒక్క నిమిషం అండి.'
        visit_hours: Tuple of (start_time, end_time) in HH:MM format.
        now_fn: Optional callable returning current datetime (for testing).
        language_fn: Optional callable returning the language the agent is speaking now.
        project_context: Optional loaded project facts/context dictionary in memory.

    Returns:
        ToolList of decorated LiveKit FunctionTool instances.
    """
    ctx = CallToolsContext(
        call_id=call_id,
        api_client=api_client,
        on_end_call_requested=on_end_call_requested,
        on_tool_started=on_tool_started,
        visit_hours=visit_hours,
        now_fn=now_fn,
        language_fn=language_fn,
        project_context=project_context,
    )

    training_spec = parse_training_spec(project_context or {})
    has_training_context = bool(training_spec.raw_facts.strip() or training_spec.industry.strip())
    booking_allowed = training_spec.appointment_booking_enabled
    callback_allowed = training_spec.callback_scheduling_enabled
    is_real_estate = (
        is_real_estate_vertical(training_spec.raw_facts, training_spec.industry)
        if has_training_context
        else True
    )

    async def _notify_tool_started(tool_name: str) -> None:
        if on_tool_started and tool_name in (
            "book_site_visit",
            "book_appointment",
            "request_callback",
            "schedule_auto_retry",
            "send_on_whatsapp",
            "transfer_to_human",
        ):
            try:
                res = on_tool_started(tool_name)
                if asyncio.iscoroutine(res):
                    await res
            except Exception as e:
                logger.warning("[Tools] on_tool_started notification error: %s", e)

    async def _book_appointment_impl(
        date: str,
        time_slot: str = "",
        time: str = "",
        appointment_type: str = "SITE_VISIT",
        location_or_mode: str = "",
        participant_details: str = "",
    ) -> str:
        if not booking_allowed:
            return "Appointment booking is disabled for this project in the Training Room. Do not book an appointment; follow the configured Training Room flow instead."
        actual_time = (time_slot or time or "").strip()

        # 1. Validate parameters
        is_valid, error_msg = validate_booking_datetime(
            date,
            actual_time,
            visit_hours=ctx.visit_hours,
            now=ctx.now_fn(),
        )
        if not is_valid:
            logger.info(
                "[Tool: book_appointment] Rejected booking: date='%s', time='%s'. Reason: %s",
                date,
                actual_time,
                error_msg,
            )
            return error_msg or "తేదీ మరియు సమయం సరిగ్గా చెప్పమని కస్టమర్‌ని అడగండి."

        tool_called_name = "book_site_visit" if (appointment_type or "").upper() == "SITE_VISIT" else "book_appointment"
        await _notify_tool_started(tool_called_name)
        ctx.tools_called_in_turn.append(tool_called_name)

        booking_dt = parse_booking_datetime(date, actual_time)
        iso_dt = booking_dt.isoformat() if booking_dt else f"{date}T{actual_time}:00"
        time_display = booking_dt.strftime("%H:%M") if booking_dt else actual_time

        apt_type_norm = (appointment_type or "SITE_VISIT").upper()
        apt_type_labels_te = {
            "SITE_VISIT": "సైట్ విజిట్",
            "TEST_DRIVE": "టెస్ట్ డ్రైవ్",
            "DEMO_CLASS": "డెమో క్లాస్",
            "CONSULTATION": "కన్సల్టేషన్",
            "SALES_CALL": "కాల్ అపాయింట్‌మెంట్",
            "HOME_AUDIT": "హోమ్ సర్వే",
            "COD_CONFIRMATION": "ఆర్డర్ డెలివరీ కన్ఫర్మేషన్",
        }
        apt_label_te = apt_type_labels_te.get(apt_type_norm, "అపాయింట్‌మెంట్")

        apt_type_labels_en = {
            "SITE_VISIT": "site visit",
            "TEST_DRIVE": "test drive",
            "DEMO_CLASS": "demo class",
            "CONSULTATION": "consultation",
            "SALES_CALL": "sales call",
            "HOME_AUDIT": "home survey",
            "COD_CONFIRMATION": "order confirmation",
        }
        apt_label_en = apt_type_labels_en.get(apt_type_norm, "appointment")

        payload_action = {
            "date": date,
            "time_slot": time_display,
            "datetime": iso_dt,
        }
        if apt_type_norm != "SITE_VISIT" or location_or_mode or participant_details:
            payload_action["appointment_type"] = apt_type_norm
            if location_or_mode:
                payload_action["location_or_mode"] = location_or_mode
            if participant_details:
                payload_action["participant_details"] = participant_details

        # 2. Check if updating existing booking or creating new
        if ctx.booking_state["has_booked"]:
            ctx.booking_state["date"] = date
            ctx.booking_state["time_slot"] = time_display
            ctx.booking_state["datetime"] = iso_dt
            logger.info("[Tool: book_appointment] Updating booking for call %s to %s", call_id, iso_dt)
            update_payload = dict(payload_action)
            update_payload["is_update"] = True
            await api_client.record_call_action(
                call_id,
                "site_visit_updated" if apt_type_norm == "SITE_VISIT" else "appointment_updated",
                update_payload,
            )
            return (
                f"బుకింగ్ {date} {time_display}కి అప్‌డేట్ చేయబడింది. ఈ కొత్త సమయాన్ని కస్టమర్‌కి ఒక్క వాక్యంలో స్పష్టంగా చెప్పి ధృవీకరించండి."
            )

        # 3. New booking
        ctx.booking_state["has_booked"] = True
        ctx.booking_state["date"] = date
        ctx.booking_state["time_slot"] = time_display
        ctx.booking_state["datetime"] = iso_dt
        logger.info("[Tool: book_appointment] Booking confirmed for call %s on %s (%s)", call_id, iso_dt, apt_type_norm)
        action_res = await api_client.record_call_action(
            call_id,
            "site_visit_booked" if apt_type_norm == "SITE_VISIT" else "appointment_booked",
            payload_action,
        )
        if action_res is False or (isinstance(action_res, dict) and action_res.get("ok") is False):
            ctx.booking_state["has_booked"] = False
            logger.error("[Tool: book_appointment] Backend rejected appointment booking for call %s", call_id)
            if not ctx.is_telugu():
                return say_in_call_language(
                    "I could not confirm that appointment right now; let us try another time or schedule a callback."
                )
            return "ప్రస్తుతం అపాయింట్‌మెంట్ కన్ఫర్మ్ అవ్వలేదు అండి, దయచేసి మరొక సమయం చెప్పండి."
        location_on_whatsapp = "location" in ctx.whatsapp_items_requested
        details_on_whatsapp = bool(ctx.whatsapp_items_requested.intersection({"details", "packages", "package_details", "syllabus", "quotation"}))
        if not ctx.is_telugu():
            confirmation_text = (
                "We will send the package details to your WhatsApp."
                if details_on_whatsapp
                else get_site_visit_confirmation_line(location_on_whatsapp, telugu=False)
            )
            return (
                f"Booking confirmed for {date} {time_display}. "
                + say_in_call_language(
                    f"Done, your {apt_label_en} is confirmed for {date} at {time_display}. "
                    + confirmation_text
                )
                + " Do not end the call yet."
            )
        if location_on_whatsapp:
            confirmation_line = "లొకేషన్ వివరాలు మీ వాట్సాప్‌కి పంపుతాము."
        elif details_on_whatsapp:
            confirmation_line = "ప్యాకేజీ వివరాలు మీ వాట్సాప్‌కి పంపుతాము."
        else:
            confirmation_line = get_site_visit_confirmation_line(False)
        return (
            f"బుకింగ్ {date} {time_display}కి విజయవంతంగా బుక్ చేయబడింది. "
            f"మీరు ఇప్పుడు తప్పనిసరిగా కస్టమర్‌కి ఒక్క వాక్యంలో ఈ సమయాన్ని ధృవీకరించాలి: "
            f"'సరే అండి, మీ {apt_label_te} కన్ఫర్మ్ చేశాము. {confirmation_line}' "
            f"Say 'appointment confirm చేశాము' for a clinic, hospital, checkup, or sample collection. "
            f"Say 'site visit' only when FACTS is real estate. Never say site visit for a medical call. "
            f"వెంటనే కాల్ ముగించవద్దు."
        )

    @function_tool
    async def book_appointment(
        date: str,
        time_slot: str = "",
        time: str = "",
        appointment_type: str = "SITE_VISIT",
        location_or_mode: str = "",
        participant_details: str = "",
    ) -> str:
        """Universal booking tool for site visits, test drives, demo classes, consultations, or phone appointments.

        Args:
            date: Booking date in YYYY-MM-DD format (resolve relative dates using today's date).
            time_slot: Booking time in 24-hour HH:MM format (between 10:00 and 18:00 IST).
            time: Optional alias for time_slot.
            appointment_type: Booking vertical type ('SITE_VISIT', 'TEST_DRIVE', 'DEMO_CLASS', 'CONSULTATION', 'SALES_CALL', 'HOME_AUDIT', 'COD_CONFIRMATION').
            location_or_mode: Physical showroom/campus location or online meeting link if relevant.
            participant_details: Optional attendee name or student grade/details.
        """
        return await _book_appointment_impl(
            date=date,
            time_slot=time_slot,
            time=time,
            appointment_type=appointment_type,
            location_or_mode=location_or_mode,
            participant_details=participant_details,
        )

    @function_tool
    async def book_site_visit(date: str, time_slot: str = "", time: str = "") -> str:
        """Book the visit or appointment the customer agreed to: a site visit, a demo class, a doctor
        appointment or a sample collection, as the business in the call facts offers.

        Args:
            date: Booking date in YYYY-MM-DD format (resolve relative dates using today's date).
            time_slot: Booking time in 24-hour HH:MM format (between 10:00 and 18:00 IST).
            time: Optional alias for time_slot.
        """
        return await _book_appointment_impl(
            date=date,
            time_slot=time_slot,
            time=time,
            appointment_type="SITE_VISIT",
        )

    @function_tool
    async def request_callback(
        preferred_time: str = "",
        preferred_date: str = "",
        time: str = "",
        date: str = "",
    ) -> str:
        """Schedule a callback when the customer asks to be called back later (e.g. tomorrow morning, or when busy).

        Args:
            preferred_time: When to call back in 24-hour HH:MM format (between 09:00 and 21:00 Asia/Kolkata).
            preferred_date: Optional date in YYYY-MM-DD format (defaults to today if > 5m, else tomorrow).
            time: Optional alias for preferred_time.
            date: Optional alias for preferred_date.
        """
        if not callback_allowed:
            return "Callback scheduling is disabled for this project in the Training Room. Do not schedule a callback."
        actual_time = (preferred_time or time or "").strip()
        actual_date = (preferred_date or date or "").strip()

        is_valid, error_msg, cb_dt = validate_callback_datetime(
            preferred_time=actual_time,
            preferred_date=actual_date if actual_date else None,
            now=ctx.now_fn(),
        )
        if not is_valid or cb_dt is None:
            return error_msg or "సమయం సరిగ్గా లేదు. దయచేసి వేరే సమయాన్ని చెప్పండి."

        formatted_date = cb_dt.strftime("%Y-%m-%d")
        formatted_time = cb_dt.strftime("%H:%M")
        iso_cb = cb_dt.isoformat()

        turn_number = ctx.current_turn_number
        await _notify_tool_started("request_callback")
        ctx.tools_called_in_turn.append("request_callback")
        logger.info("[Tool: request_callback] Callback requested for call %s at %s", call_id, iso_cb)
        cb_res = await api_client.record_call_action(
            call_id,
            "callback_requested",
            {
                "date": formatted_date,
                "time": formatted_time,
                "datetime": iso_cb,
                "requested_for": iso_cb,
            },
        )
        if cb_res is None or cb_res is False or (isinstance(cb_res, dict) and cb_res.get("ok") is False):
            logger.error("[Tool: request_callback] Backend rejected callback request for call %s", call_id)
            if not ctx.is_telugu():
                return say_in_call_language(
                    "I could not schedule the callback right now; our team will follow up through the registered workflow."
                )
            return "ప్రస్తుతం కాల్‌బ్యాక్ షెడ్యూల్ అవ్వలేదు అండి, మా టీమ్ తర్వాత మిమ్మల్ని సంప్రదిస్తారు."
        now = ctx.now_fn()
        # Natural spoken date and time representation for confirmation
        if cb_dt.date() == now.date():
            spoken_date = "ఈరోజు"
            spoken_date_en = "today"
        elif cb_dt.date() == (now.date() + timedelta(days=1)):
            spoken_date = "రేపు"
            spoken_date_en = "tomorrow"
        elif cb_dt.date() == (now.date() + timedelta(days=2)):
            spoken_date = "ఎల్లుండి"
            spoken_date_en = "the day after tomorrow"
        else:
            spoken_date = f"{cb_dt.strftime('%B')} {cb_dt.day}న"
            spoken_date_en = f"on {cb_dt.strftime('%B %d')}"

        hour = cb_dt.hour
        minute = cb_dt.minute
        period = "ఉదయం" if hour < 12 else ("మధ్యాహ్నం" if hour < 16 else ("సాయంత్రం" if hour < 20 else "రాత్రి"))
        disp_hour = hour if hour <= 12 else (hour - 12)
        if disp_hour == 0:
            disp_hour = 12
        time_part = f"{disp_hour}" if minute == 0 else f"{disp_hour}:{minute:02d}"
        spoken_time = f"{period} {time_part}"

        team_te = "మా టీమ్"
        team_en = "our team"

        if not ctx.is_telugu():
            result = (
                "Callback time noted. "
                + say_in_call_language(f"Okay, {team_en} will call you {spoken_date_en} at {formatted_time}.")
                + " Then say goodbye."
            )
            confirmation = f"Okay, {team_en} will call you {spoken_date_en} at {cb_dt.strftime('%I:%M %p').lstrip('0')}."
        else:
            when = f"{spoken_time} గంటలకి" if not minute else f"{spoken_time}కి"
            confirmation = f"సరే అండి, {spoken_date} {when} {team_te} మీకు కాల్ చేస్తుంది."
            result = (
                f"కాల్ బ్యాక్ సమయం నోట్ చేయబడింది ({formatted_date} {formatted_time}). కస్టమర్‌కి ఒక్క వాక్యంలో "
                f"'{confirmation}' అని చెప్పి వీడ్కోలు పలకండి."
            )
        # Publish only acknowledged writes. A rejected correction leaves the original slot intact.
        ctx.callback_state.update(has_callback=True, date=formatted_date, time=formatted_time,
                                  datetime=iso_cb, confirmation=confirmation, result=result, turn=turn_number)
        return result

    @function_tool
    async def schedule_auto_retry(preferred_iso_time: str = "", reason: str = "busy") -> str:
        """Schedule an automatic call retry if the customer is busy, driving, or in a meeting.

        Args:
            preferred_iso_time: When to retry the call in HH:MM format or ISO datetime string.
            reason: Reason for retry ('busy', 'driving', 'meeting', 'network_poor').
        """
        actual_time = preferred_iso_time.split("T")[-1][:5] if "T" in preferred_iso_time else preferred_iso_time
        return await request_callback(preferred_time=actual_time)

    @function_tool
    async def transfer_to_human(
        department: str = "sales",
        urgency: str = "normal",
        whisper_summary: str = "",
    ) -> str:
        """Initiate a live warm transfer to a human sales executive, loan officer, or admissions counselor.

        Args:
            department: Target department ('sales', 'loans', 'admissions', 'support', 'manager').
            urgency: Urgency level ('normal', 'high', 'immediate').
            whisper_summary: 1-sentence briefing summary for the human agent who answers.
        """
        logger.info(
            "[Tool: transfer_to_human] Warm transfer requested for call %s (dept: %s, urgency: %s)",
            call_id, department, urgency
        )
        await _notify_tool_started("transfer_to_human")
        ctx.tools_called_in_turn.append("transfer_to_human")

        spec = parse_training_spec(ctx.project_context or {})
        destination = (spec.human_transfer_number or "").strip()
        if not spec.human_transfer_enabled or not re.match(r"^\+[1-9]\d{6,14}$", destination):
            reason = "human_transfer_not_configured" if not spec.human_transfer_enabled else "invalid_transfer_destination"
            await api_client.record_call_action(
                call_id,
                "transfer_unavailable",
                {"department": department, "reason": reason},
            )
            if callback_allowed:
                if not ctx.is_telugu():
                    return say_in_call_language(
                        "Live call transfer is not available right now, but I can schedule a callback from our team representative for you."
                    )
                return "ప్రస్తుతం లైవ్ ట్రాన్స్‌ఫర్ అందుబాటులో లేదు అండి, కావాలంటే మా ప్రతినిధితో కాల్‌బ్యాక్ షెడ్యూల్ చేస్తాను."
            if not ctx.is_telugu():
                return say_in_call_language(
                    "Live call transfer is not enabled for this line right now."
                )
            return "ప్రస్తుతం ఈ లైన్‌లో లైవ్ ట్రాన్స్‌ఫర్ అందుబాటులో లేదు అండి."

        tx_res = await api_client.transfer_call(
            call_id,
            target_number=destination,
            department=department,
            urgency=urgency,
            whisper_summary=whisper_summary,
        )
        if not isinstance(tx_res, dict) or tx_res.get("ok") is not True:
            fail_reason = tx_res.get("reason") if isinstance(tx_res, dict) else "transfer_failed"
            logger.warning("[Tool: transfer_to_human] Carrier transfer failed for call %s: %s", call_id, fail_reason)
            if callback_allowed:
                if not ctx.is_telugu():
                    return say_in_call_language(
                        "I could not connect the live transfer right now; would you like me to schedule a callback instead?"
                    )
                return "ప్రస్తుతం ట్రాన్స్‌ఫర్ కనెక్ట్ అవ్వలేదు అండి, కాల్‌బ్యాక్ షెడ్యూల్ చేయమంటారా?"
            if not ctx.is_telugu():
                return say_in_call_language(
                    "I am unable to complete the live transfer right now. Please try again shortly."
                )
            return "ప్రస్తుతం లైవ్ ట్రాన్స్‌ఫర్ కనెక్ట్ అవ్వలేదు అండి, దయచేసి కొద్దిసేపటి తర్వాత ప్రయత్నించండి."

        ctx.terminal_flow_active = True
        if on_end_call_requested:
            on_end_call_requested("transfer_initiated")

        if not ctx.is_telugu():
            return say_in_call_language(
                "Please hold on while I try connecting your call to our specialist."
            )
        return "దయచేసి ఒక్క నిమిషం లైన్‌లో ఉండండి అండి, మా సీనియర్ ఎగ్జిక్యూటివ్‌కు కాల్ కనెక్ట్ చేస్తున్నాను."

    @function_tool
    async def mark_not_interested() -> str:
        """Mark the lead as not interested when they decline purchasing property or looking for flats."""
        logger.info("[Tool: mark_not_interested] Lead marked not interested for call %s", call_id)
        ctx.terminal_flow_active = True
        ctx.marked_not_interested = True
        ctx.tools_called_in_turn.append("mark_not_interested")
        await api_client.record_call_action(
            call_id,
            "not_interested",
            {},
        )
        if on_end_call_requested:
            on_end_call_requested("not_interested")
        return (
            "The caller is not interested. In a warm, slow voice, thank them for their time and say you will not "
            "disturb them again. One sentence only. Do not argue and do not offer another visit. Then say goodbye."
        )

    @function_tool
    async def add_to_dnc() -> str:
        """Permanently add customer to Do Not Call (DNC) list when they ask to stop calling or express anger."""
        logger.info("[Tool: add_to_dnc] DNC requested for call %s", call_id)
        ctx.terminal_flow_active = True
        ctx.added_to_dnc = True
        ctx.tools_called_in_turn.append("add_to_dnc")
        await api_client.record_call_action(
            call_id,
            "dnc_requested",
            {"reason": "Caller explicitly requested DNC during conversation"},
        )
        if on_end_call_requested:
            on_end_call_requested("dnc_requested")
        return (
            "The caller asked not to be called again. Speak gently, thank them, and say they will not be called again. "
            "One sentence. Do not sound sharp. Then say goodbye."
        )

    @function_tool
    async def end_call(reason: str) -> str:
        """End the call when the conversation has reached a natural conclusion or after booking confirmation.

        Args:
            reason: Brief reason for ending the call (e.g. 'visit_booked', 'customer_busy', 'conversation_complete').
        """
        # 1. Enforce in code: if end_call arrives in the same turn as any other tool, ignore end_call!
        other_tools = [t for t in ctx.tools_called_in_turn if t != "end_call"]
        if len(other_tools) > 0:
            logger.warning(
                "[Tool: end_call] IGNORED end_call because other tool(s) %s were called in the same turn.",
                other_tools,
            )
            return (
                "కాల్ ఇప్పుడు ముగించవద్దు. మీరు ఇప్పుడే బుకింగ్ లేదా కాల్‌బ్యాక్ చేశారు కాబట్టి, "
                "ముందుగా దాని ఫలితాన్ని కస్టమర్‌కి స్పష్టంగా ధృవీకరించి చెప్పండి, మరియు ఇంకేమైనా సహాయం కావాలా అని అడగండి."
            )

        # 2. Check if terminal flow (add_to_dnc or mark_not_interested) was already activated
        if ctx.terminal_flow_active:
            logger.info("[Tool: end_call] Allowed end_call due to terminal flow (dnc or not_interested)")
            ctx.tools_called_in_turn.append("end_call")
            if on_end_call_requested:
                on_end_call_requested(reason)
            return "Call ending. Deliver a short, warm goodbye."

        # 3. Check if caller has said they are done (bye, thanks, nothing else)
        caller_text = ctx.last_caller_text
        reason_lower = reason.lower()
        caller_done = (
            ctx.caller_said_done
            or is_caller_done_phrase(caller_text)
            or any(
                p in reason_lower for p in ("caller_done", "conversation_complete", "caller_hung_up")
            )
        )

        if not caller_done:
            logger.warning("[Tool: end_call] IGNORED end_call because caller has not indicated they are done.")
            return "కాల్ ఇప్పుడు ముగించవద్దు. కస్టమర్ ఇంకా సంభాషణను ముగించలేదు. వారి ప్రశ్నలకు సమాధానం ఇవ్వండి లేదా ఇంకేమైనా సహాయం కావాలా అని అడగండి."

        logger.info("[Tool: end_call] End call allowed for call %s (reason: %s)", call_id, reason)
        ctx.tools_called_in_turn.append("end_call")
        if on_end_call_requested:
            on_end_call_requested(reason)
        return "Call ending. Deliver a short, warm goodbye."

    @function_tool
    async def update_lead_profile(field: str, value: Any, caller_words: str) -> str:
        """Update structured facts about a lead (bedrooms, budget, timeline, loan need, objections, decision maker, visit intent).

        Args:
            field: One of 'bhk', 'budget_max_lakhs', 'timeline_months', 'loan_needed', 'visit_intent', 'objection', 'decision_maker'.
            value: Value for the field (e.g. bhk: 2 or 3; budget_max_lakhs: 20-500; timeline_months: 0-60; loan_needed: 'yes', 'no', 'unknown'; visit_intent: 'yes', 'no', 'maybe'; objection: 'price', 'location', 'possession', 'approvals', 'loan', 'other'; decision_maker: 'self', 'family', 'unknown').
            caller_words: Exact substring of the caller's words from one of their last 3 turns that supports this field.
        """
        # 1. Enforce at most 1 call per model round
        if ctx.profile_updates_in_round >= 1:
            logger.warning("[Tool: update_lead_profile] Rejected: at most 1 call allowed per round.")
            return "Rejected: at most 1 call to update_lead_profile allowed per round."
        ctx.profile_updates_in_round += 1

        # 2. Validate field and bounds
        is_valid, err_msg, parsed_val = validate_profile_field_and_value(field, value)
        if not is_valid:
            logger.info(
                "[Tool: update_lead_profile] Rejected invalid field/value: field='%s', value='%s'. Reason: %s",
                field,
                value,
                err_msg,
            )
            return f"Invalid profile data: {err_msg}"

        # 3. Exact substring evidence check from last 3 turns
        recent_turns = (
            ctx.caller_turn_history[-3:]
            if ctx.caller_turn_history
            else ([ctx.last_caller_text] if ctx.last_caller_text else [])
        )
        if not check_caller_evidence(caller_words, recent_turns):
            logger.warning(
                "[Tool: update_lead_profile] Rejected: evidence not found for field='%s', caller_words='%s'. Recent turns: %s",
                field,
                caller_words,
                recent_turns,
            )
            return "evidence not found"

        # 4. Store value and record history
        clean_field = field.strip().lower()
        ctx.lead_profile[clean_field] = parsed_val
        if "history" not in ctx.lead_profile:
            ctx.lead_profile["history"] = []
        ctx.lead_profile["history"].append({
            "turn": ctx.current_turn_number,
            "field": clean_field,
            "value": parsed_val,
            "caller_words": caller_words,
        })
        ctx.tools_called_in_turn.append("update_lead_profile")

        logger.info(
            "[Tool: update_lead_profile] Stored %s=%s (turn=%d, evidence='%s')",
            clean_field,
            parsed_val,
            ctx.current_turn_number,
            caller_words,
        )
        return f"Lead profile updated: {clean_field}={parsed_val}"

    @function_tool
    async def send_on_whatsapp(item: str) -> str:
        """Send brochure, location pin, quotation, syllabus, or KYC application link to caller on WhatsApp.

        Args:
            item: What to send: 'brochure', 'location', 'location_pin', 'details', 'packages', 'package_details', 'syllabus', 'quotation', 'kyc_link', 'order_confirmation'.
        """
        clean_item = (item or "").strip().lower()
        if clean_item in ("address", "directions", "map", "maps"):
            clean_item = "location"
        elif clean_item in ("enquiry", "inquiry", "info", "information"):
            clean_item = "details"
        valid_items = (
            "brochure", "location", "location_pin", "details", "packages",
            "package_details", "syllabus", "quotation", "kyc_link", "order_confirmation"
        )
        if clean_item not in valid_items:
            logger.warning("[Tool: send_on_whatsapp] Invalid item: %s", item)
            return "Invalid item. Please specify 'brochure', 'location', 'syllabus', 'quotation', or 'kyc_link'."

        logger.info("[Tool: send_on_whatsapp] WhatsApp request for call %s: %s", call_id, clean_item)
        await _notify_tool_started("send_on_whatsapp")
        ctx.tools_called_in_turn.append("send_on_whatsapp")
        ctx.whatsapp_items_requested.add(clean_item)
        await api_client.record_call_action(
            call_id,
            "whatsapp_requested",
            {"item": clean_item},
        )
        if not ctx.is_telugu():
            item_desc = {
                "syllabus": "the course syllabus",
                "quotation": "the on-road quotation",
                "kyc_link": "the KYC loan application link",
                "order_confirmation": "the order confirmation",
                "brochure": "the brochure",
                "location": "the location details",
                "location_pin": "the location details",
            }.get(clean_item, "the details")
            return f"WhatsApp request for {clean_item} noted. " + say_in_call_language(
                f"Sure, we will send {item_desc} to your WhatsApp right after this call."
            )

        if clean_item == "syllabus":
            msg = "సిలబస్ వివరాలు వాట్సాప్‌లో పంపడానికి రిక్వెస్ట్ నోట్ చేయబడింది. కస్టమర్‌కి ఒక్క వాక్యంలో 'సరే అండి, కాల్ ముగిసిన వెంటనే సిలబస్ వివరాలు మీ వాట్సాప్‌కి పంపుతాము.' అని చెప్పండి."
        elif clean_item == "quotation":
            msg = "కొటేషన్ వివరాలు వాట్సాప్‌లో పంపడానికి రిక్వెస్ట్ నోట్ చేయబడింది. కస్టమర్‌కి ఒక్క వాక్యంలో 'సరే అండి, కాల్ ముగిసిన వెంటనే కొటేషన్ వివరాలు మీ వాట్సాప్‌కి పంపుతాము.' అని చెప్పండి."
        elif clean_item == "kyc_link":
            msg = "కేవైసీ అప్లికేషన్ లింక్ వాట్సాప్‌లో పంపడానికి రిక్వెస్ట్ నోట్ చేయబడింది. కస్టమర్‌కి ఒక్క వాక్యంలో 'సరే అండి, కాల్ ముగిసిన వెంటనే కేవైసీ లింక్ మీ వాట్సాప్‌కి పంపుతాము.' అని చెప్పండి."
        elif clean_item == "order_confirmation":
            msg = "ఆర్డర్ వివరాలు వాట్సాప్‌లో పంపడానికి రిక్వెస్ట్ నోట్ చేయబడింది. కస్టమర్‌కి ఒక్క వాక్యంలో 'సరే అండి, కాల్ ముగిసిన వెంటనే ఆర్డర్ కన్ఫర్మేషన్ మీ వాట్సాప్‌కి పంపుతాము.' అని చెప్పండి."
        elif clean_item in ("details", "packages", "package_details"):
            msg = "ప్యాకేజీ వివరాలు వాట్సాప్‌లో పంపడానికి రిక్వెస్ట్ నోట్ చేయబడింది. కస్టమర్‌కి ఒక్క వాక్యంలో 'సరే అండి, కాల్ ముగిసిన వెంటనే ప్యాకేజీ వివరాలు మీ వాట్సాప్‌కి పంపుతాము.' అని చెప్పండి."
        elif clean_item == "brochure":
            msg = "బ్రోచర్ వాట్సాప్‌లో పంపడానికి రిక్వెస్ట్ నోట్ చేయబడింది. కస్టమర్‌కి ఒక్క వాక్యంలో 'సరే అండి, కాల్ ముగిసిన వెంటనే వివరాలు మీ వాట్సాప్‌కి పంపుతాము.' అని చెప్పండి. (వైద్య ప్రాజెక్ట్ అయితే బ్రోచర్ అనకుండా ప్యాకేజీ వివరాలు అని చెప్పండి)."
        else:
            msg = "లొకేషన్ వాట్సాప్‌లో పంపడానికి రిక్వెస్ట్ నోట్ చేయబడింది. కస్టమర్‌కి ఒక్క వాక్యంలో 'సరే అండి, కాల్ ముగిసిన వెంటనే లొకేషన్ వివరాలు మీ వాట్సాప్‌కి పంపుతాము.' అని చెప్పండి."
        return msg

    @function_tool
    async def check_catalog_or_eligibility(topic: str = "", query_params: str = "") -> str:
        """Look up a business detail only in this call's approved Training Room facts.

        Args:
            topic: The requested topic, such as pricing, plans, interest rates, eligibility, syllabus, or vehicle specs.
            query_params: Optional search query string or filter details.
        """
        clean_topic = (topic or query_params or "").strip().lower()
        ctx.tools_called_in_turn.append("check_catalog_or_eligibility")
        ctx.tools_called_in_turn.append("get_property_detail")
        raw_facts = (ctx.project_context or {}).get("project_facts") or ""
        spec = parse_training_spec(ctx.project_context or {})
        lang = "te-IN" if ctx.is_telugu() else "en-IN"
        structured_hits: List[str] = []
        for off in spec.offerings:
            hay = off.searchable_text().lower()
            if not clean_topic or any(tok in hay for tok in clean_topic.split() if len(tok) > 2):
                line = off.name
                if off.price:
                    line += f" (Price: {off.price})"
                if off.description:
                    line += f": {off.description}"
                if off.features:
                    line += f" | Features: {', '.join(off.features)}"
                structured_hits.append(line)
        for faq in spec.faqs:
            if not clean_topic or any(tok in f"{faq.question} {faq.answer}".lower() for tok in clean_topic.split() if len(tok) > 2):
                structured_hits.append(f"Q: {faq.question} A: {faq.answer}")

        answer = retrieve(raw_facts, clean_topic, language=lang) if raw_facts else ""
        if structured_hits:
            structured_text = "\n".join(structured_hits[:6])
            answer = f"{structured_text}\n{answer}".strip() if answer else structured_text
        if not answer:
            answer = unknown_line(raw_facts, language=lang)
        return (
            f"Verified Training Room information only: {answer}. Tell the caller briefly in the call language. "
            "If the requested detail is missing, say the team will share the exact detail; do not guess."
        )

    @function_tool
    async def get_property_detail(topic: str) -> str:
        """Query specific verified property details dynamically (pricing, floor plans, amenities, location highlights, possession/RERA).

        Args:
            topic: The topic to look up. One of: 'pricing', 'floor_plans', 'amenities', 'location_highlights', 'possession_and_rera'.
        """
        return await check_catalog_or_eligibility(topic=topic)

    tools: List[Any] = []
    if booking_allowed:
        tools.append(book_appointment)
        if is_real_estate:
            tools.append(book_site_visit)
    if callback_allowed:
        tools.extend([request_callback, schedule_auto_retry])
    tools.extend(
        [
            transfer_to_human,
            mark_not_interested,
            add_to_dnc,
            end_call,
            update_lead_profile,
            send_on_whatsapp,
            check_catalog_or_eligibility,
        ]
    )
    if is_real_estate:
        tools.append(get_property_detail)
    return ToolList(tools, ctx)

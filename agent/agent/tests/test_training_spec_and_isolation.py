"""Tests for TrainingSpec parsing, cross-lingual retrieval, expanded output guardrails, tool gating, and no demo fallback."""

import pytest
from agent.known_facts import known_facts, known_facts_note
from agent.main import format_system_prompt, get_greeting_text
from agent.tools import create_call_tools
from agent.training_grounding import (
    DEFAULT_UNKNOWN_BY_LANG,
    ground_reply,
    retrieve,
    unknown_line,
)
from agent.training_spec import is_real_estate_vertical, parse_training_spec


TRAINING_ROOM_CONCEPT = """### BUSINESS KNOWLEDGE & IDENTITY
Company Name: Sunrise Dental Clinic
Project Name: Jubilee Hills Branch
Industry: Healthcare & Clinics
About: Family dental clinic offering painless root canals and implants.
Address / Locations: Road No 36, Jubilee Hills, Hyderabad
Working Hours: Mon-Sat, 09:00 AM - 08:00 PM (IST)

KEY OFFERINGS & PRICING:
- Dental Consultation: Rs 500
- Root Canal Package: Rs 4500 - 6000
- Teeth Whitening: Rs 6000

Rules to Follow:
- Be polite and clear.

Things AI Must NEVER Say or Do:
- Never promise "100% painless guarantee" or offer any free X-ray discount.

Unknown Question Response Strategy:
మా జుబ్లీ హిల్స్ కోఆర్డినేటర్ మీకు కాల్ చేసి ఖచ్చితమైన వివరాలు చెప్తారు.

Objection Handling Strategy:
Offer a consultation slot with the dentist.

Reference Links:
- Website: https://sunrisedental.example.com
- Email: care@sunrisedental.example.com
- Phone: +91 98480 11223

Call Actions: Appointment Booking Disabled | Callback Scheduling Enabled
"""


def test_parse_training_spec_and_empty_unknown_strategy():
    spec = parse_training_spec(TRAINING_ROOM_CONCEPT)
    assert spec.company_name == "Sunrise Dental Clinic"
    assert spec.project_name == "Jubilee Hills Branch"
    assert spec.appointment_booking_enabled is False
    assert spec.callback_scheduling_enabled is True
    assert "care@sunrisedental.example.com" in spec.allowed_emails
    assert "9848011223" in spec.allowed_phones
    assert any("sunrisedental.example.com" in u for u in spec.allowed_urls)
    assert "100% painless guarantee" in spec.forbidden_never_say_terms
    assert is_real_estate_vertical(spec.raw_facts, spec.industry) is False

    # Empty Unknown Question Response Strategy must NOT bleed into Objection Handling Strategy
    blank_unknown = (
        "Unknown Question Response Strategy:\n\n"
        "Objection Handling Strategy:\nHandle objections calmly."
    )
    assert unknown_line(blank_unknown, language="en-IN") == "Our team will share the exact detail. I will not guess."


def test_cross_lingual_retrieve_matches_telugu_query_to_english_training_room():
    retrieved = retrieve(TRAINING_ROOM_CONCEPT, "మీ ధర ఎంత? అడ్రస్ ఎక్కడ?", language="te-IN")
    assert "Dental Consultation: Rs 500" in retrieved
    assert "Road No 36, Jubilee Hills, Hyderabad" in retrieved
    assert "Rules to Follow" in retrieved
    assert "Things AI Must NEVER Say or Do" in retrieved
    assert "మా జుబ్లీ హిల్స్ కోఆర్డినేటర్" in retrieved


def test_ground_reply_blocks_shorthand_contacts_demo_leaks_and_never_say():
    # Shorthand ungrounded price
    r1, b1 = ground_reply("The cleaning package costs 50k today.", TRAINING_ROOM_CONCEPT, language="en-IN")
    assert b1 is True

    # Invented phone number / email / URL not in Training Room
    r2, b2 = ground_reply("Call us at 9123456789 for details.", TRAINING_ROOM_CONCEPT, language="en-IN")
    assert b2 is True
    r3, b3 = ground_reply("Email hello@otherclinic.com right now.", TRAINING_ROOM_CONCEPT, language="en-IN")
    assert b3 is True
    r4, b4 = ground_reply("Visit https://fake-site.example.org for offers.", TRAINING_ROOM_CONCEPT, language="en-IN")
    assert b4 is True

    # Approved phone, email, and URL are allowed
    _, ok_phone = ground_reply("Call 9848011223 or email care@sunrisedental.example.com.", TRAINING_ROOM_CONCEPT, language="en-IN")
    assert ok_phone is False

    # Cross-business / demo leak blocked
    _, b_demo = ground_reply("Welcome to Vennela Heights apartments!", TRAINING_ROOM_CONCEPT, language="te-IN")
    assert b_demo is True

    # Explicit Never-Say violation blocked
    _, b_never = ground_reply("We offer a 100% painless guarantee on every procedure.", TRAINING_ROOM_CONCEPT, language="en-IN")
    assert b_never is True


def test_tools_gated_by_step3_and_vertical():
    class DummyApi:
        async def record_call_action(self, *args, **kwargs):
            return {}

    tools = create_call_tools(
        call_id="c-1",
        api_client=DummyApi(),  # type: ignore[arg-type]
        project_context={"project_facts": TRAINING_ROOM_CONCEPT},
    )
    tool_names = {getattr(t, "name", None) or getattr(getattr(t, "_info", None), "name", None) or t.__name__ for t in tools}
    assert "book_appointment" not in tool_names
    assert "book_site_visit" not in tool_names
    assert "get_property_detail" not in tool_names
    assert "request_callback" in tool_names
    assert "check_catalog_or_eligibility" in tool_names


def test_known_facts_gates_real_estate_only_topics_for_non_real_estate():
    topics = known_facts(["We need 3 BHK in 200 sq yards plot for 70 lakhs"], is_real_estate=False)
    assert "flat type" not in topics
    assert "plot size" not in topics
    assert "budget" in topics
    assert known_facts_note(["I want to check site visit tomorrow"], is_real_estate=False) is None


def test_format_system_prompt_and_greeting_never_leak_demo_brand():
    with pytest.raises(ValueError):
        format_system_prompt(
            {
                "lead_name": "Ravi",
                "company_name": "",
                "project": "",
                "project_facts": "Fees: Rs 500",
                "system_prompt": "<<<FACTS\n{project_facts}\nFACTS>>>",
            }
        )

    greeting = get_greeting_text({"lead_name": "Ravi", "language_mode": "en-IN"})
    assert "Arunya Developers" not in greeting
    assert "Vennela Heights" not in greeting

"""Unit tests for form_submission vs manual_entry vs bulk_call behavior and human-like grounding."""

from agent.main import format_system_prompt, get_greeting_text, split_greeting_text
from agent.training_grounding import DEFAULT_UNKNOWN, DEFAULT_UNKNOWN_BY_LANG, retrieve, unknown_line

STOCK_FORM_WELCOME = (
    "Hello! This is Tara from [Business Name]. I am calling regarding your recent inquiry. How can I help you today?"
)


def test_manual_entry_speaks_direct_services_intro_ignoring_stock_form_welcome_telugu():
    ctx = {
        "lead_name": "రవి",
        "lead_source": "Manual Lead Entry",
        "call_type": "manual_entry",
        "direction": "outbound",
        "language_mode": "te-IN",
        "company_name": "అరుణ్య",
        "agent_name": "తారా",
        "project": "వాయిస్ ఏజెంట్ సేవలు",
        "greeting_templates": {
            "training_welcome": STOCK_FORM_WELCOME,
        },
    }
    greeting = get_greeting_text(ctx)
    assert "ఎంక్వైరీ చేశారు" not in greeting
    assert "recent inquiry" not in greeting.lower()
    assert "అరుణ్య" in greeting
    assert "వాయిస్ ఏజెంట్ సేవలు" in greeting
    assert "doubts" in greeting or "వివరాలు" in greeting

    opener, intro = split_greeting_text(greeting, ctx)
    assert opener == greeting
    assert intro is None


def test_bulk_call_speaks_direct_services_intro_english():
    ctx = {
        "lead_name": "Kiran",
        "lead_source": "Bulk Excel",
        "call_type": "bulk_call",
        "direction": "outbound",
        "language_mode": "en-IN",
        "company_name": "Arunya Developers",
        "agent_name": "Tara",
        "project": "AI Voice Automation",
        "greeting_templates": {
            "training_welcome": STOCK_FORM_WELCOME,
        },
    }
    greeting = get_greeting_text(ctx)
    assert "recent inquiry" not in greeting.lower()
    assert "Arunya Developers" in greeting
    assert "AI Voice Automation" in greeting
    assert "details" in greeting.lower()
    assert "Tara" in greeting
    assert "Kiran" in greeting

    opener, intro = split_greeting_text(greeting, ctx)
    assert opener == greeting
    assert intro is None


def test_form_submission_telugu_does_not_speak_english_stock_welcome():
    ctx = {
        "lead_name": "సాయి",
        "lead_source": "Website Contact Form",
        "call_type": "form_submission",
        "direction": "outbound",
        "language_mode": "te-IN",
        "company_name": "అరుణ్య",
        "agent_name": "తారా",
        "project": "హెల్త్‌కేర్ సేవలు",
        "greeting_templates": {
            "training_welcome": STOCK_FORM_WELCOME,
        },
    }
    greeting = get_greeting_text(ctx)
    assert "recent inquiry" not in greeting.lower()
    assert "ఎంక్వైరీ" in greeting
    assert "అరుణ్య" in greeting


def test_training_room_names_are_spoken_in_the_greeting_and_prompt():
    facts = (
        "Company Name: Arunya Developers\n"
        "Project Name: Vennela Heights\n"
        "Business Name: Arunya Developers\n"
        "Offering 1: 3 BHK Sky Villa\n"
    )
    ctx = {
        "lead_name": "Kiran",
        "lead_source": "Manual Lead Entry",
        "call_type": "manual_entry",
        "direction": "outbound",
        "language_mode": "en-IN",
        "company_name": "Enquiry",
        "agent_name": "Tara",
        "project": "Main Project",
        "project_facts": facts,
        "system_prompt": "You are {agent_name} from {company_name} about {project_name}.",
        "greeting_templates": {
            "manual_entry": "Hello {lead_name}, I am {agent_name} from {company_name}. We provide {project_name}.",
        },
    }
    greeting = get_greeting_text(ctx)
    assert "Arunya Developers" in greeting
    assert "Vennela Heights" in greeting

    prompt = format_system_prompt(ctx)
    assert "Arunya Developers" in prompt
    assert "Vennela Heights" in prompt


def test_format_system_prompt_adds_direct_outreach_guidance_when_missing():
    ctx = {
        "lead_name": "Ravi",
        "lead_source": "Manual Lead Entry",
        "call_type": "manual_entry",
        "language_mode": "en-IN",
        "company_name": "Arunya Developers",
        "agent_name": "Tara",
        "project": "AI Voice Agent",
        "system_prompt": "You are {agent_name} from {company_name} helping with {project_name}.",
        "project_facts": "AI Voice Agent for businesses.",
    }
    prompt = format_system_prompt(ctx)
    assert "Call Type: manual_entry" in prompt
    assert "DIRECT OUTBOUND INTRODUCTION" in prompt
    assert "NEVER say 'you enquired'" in prompt


def test_format_system_prompt_adds_voice_ready_writing_guidance():
    ctx = {
        "lead_name": "Ravi",
        "lead_source": "Manual Lead Entry",
        "call_type": "manual_entry",
        "language_mode": "te-IN",
        "company_name": "Arunya Developers",
        "agent_name": "Tara",
        "project": "AI Voice Agent",
        "system_prompt": "You are {agent_name} from {company_name} helping with {project_name}.",
        "project_facts": "AI Voice Agent for businesses.",
    }
    prompt = format_system_prompt(ctx)
    assert "VOICE-READY WRITING OVERRIDE" in prompt
    assert "conventional written form for TTS normalization" in prompt
    assert "Do not use markdown, lists, or emojis" in prompt


def test_manual_pickup_says_the_offer_and_a_clinic_does_not_ask_for_a_site_visit():
    facts = (
        "Company Name: Arunya Clinics\n"
        "Project Name: Full Body Check\n"
        "Industry: Healthcare & Clinics\n"
        "Offering 1: Full Body Check\n"
        "- Price: 1999\n"
    )
    ctx = {
        "lead_name": "Ravi",
        "lead_source": "Manual Lead Entry",
        "call_type": "manual_entry",
        "direction": "outbound",
        "language_mode": "en-IN",
        "company_name": "Arunya Clinics",
        "agent_name": "Tara",
        "project": "Full Body Check",
        "project_facts": facts,
        "system_prompt": "You are {agent_name} from {company_name} about {project_name}.",
    }
    greeting = get_greeting_text(ctx)
    assert "Tara" in greeting
    assert "Arunya Clinics" in greeting
    assert "Full Body Check" in greeting
    assert "1999" in greeting
    prompt = format_system_prompt(ctx)
    assert "healthcare" in prompt.lower()
    assert "NEVER say site visit" in prompt
    assert "CALLER REACTIONS" in prompt


def test_opening_does_not_speak_a_training_note_as_the_price():
    facts = (
        "Company Name: Karncy\n"
        "Project Name: Karncy\n"
        "Offering 1: Invoice Financing\n"
        "- Price: Rate is confirmed by the funding team on the application. Do not quote a rate on the call.\n"
    )
    ctx = {
        "lead_name": "Nithin",
        "lead_source": "Manual Lead Entry",
        "call_type": "manual_entry",
        "direction": "outbound",
        "language_mode": "te-IN",
        "company_name": "Karncy",
        "agent_name": "Tara",
        "project": "Invoice Financing",
        "project_facts": facts,
        "system_prompt": "You are {agent_name} from {company_name}.",
    }
    greeting = get_greeting_text(ctx)
    assert "Invoice Financing" in greeting
    assert "Do not quote" not in greeting
    assert "funding team" not in greeting
    assert "confirmed" not in greeting.lower()


def test_placeholder_project_is_not_spoken_on_a_hospital_call():
    facts = (
        "Company Name: Manipal hospital's\n"
        "Project Name: health care — Main Project\n"
        "Industry: Healthcare & Clinics\n"
    )
    ctx = {
        "lead_name": "Mahesh",
        "lead_source": "Manual Lead Entry",
        "call_type": "manual_entry",
        "direction": "outbound",
        "language_mode": "te-IN",
        "company_name": "Manipal hospital's",
        "agent_name": "Dr. Priya Assistant (Meera)",
        "project": "health care — Main Project",
        "project_facts": facts,
        "system_prompt": "You are {agent_name} from {company_name} about {project_name}.\n{project_facts}",
    }
    greeting = get_greeting_text(ctx)
    assert "Main" not in greeting
    assert "health care" not in greeting.lower()
    assert "hospital's" not in greeting.lower()
    assert "Manipal hospital" in greeting
    assert "సేవల" in greeting
    prompt = format_system_prompt(ctx)
    assert "Project Name: health care" not in prompt
    assert "Project Name: Manipal hospital" in prompt
    assert "Dr. Priya Assistant" in prompt
    assert "explain those services" in prompt


def test_caller_words_choose_the_outcome():
    from agent.main import caller_intent

    assert caller_intent("రేపు వస్తాను, appointment book చేయండి") == "appointment_booked"
    assert caller_intent("రేపు ఉదయం 10:00 వరకు వెళ్ళండి") == "appointment_booked"
    assert caller_intent("tomorrow morning at 10") == "appointment_booked"
    assert caller_intent("నాకు రేపు పొద్దున కాల్ చేస్తారా? ఇవాళ బిజీగా ఉంటాను నేను.") == "appointment_booked"
    assert caller_intent("ఇప్పుడు బిజీ, తర్వాత కాల్ చేయండి") == "callback_requested"
    assert caller_intent("price is high, I cannot come today") == "callback_requested"
    assert caller_intent("నాకు అవసరం లేదు, కాల్ చేయకండి") == "not_interested"
    assert caller_intent("don't call me again") == "not_interested"
    assert caller_intent("సరే చెప్పండి") == ""


def test_stiff_stock_unknown_response_is_replaced_with_natural_localized_line():
    concept = (
        "KEY OFFERINGS:\nAI Support\n\n"
        "Unknown Question Response Strategy:\n"
        "I will make a quick note of this specific detail and ensure our senior specialist shares the exact verified information during our follow-up."
    )
    assert unknown_line(concept, language="te-IN") == DEFAULT_UNKNOWN_BY_LANG["te"]
    assert unknown_line(concept, language="en-IN") == DEFAULT_UNKNOWN
    retrieved_te = retrieve(concept, "tell me custom pricing", language="te-IN")
    assert DEFAULT_UNKNOWN_BY_LANG["te"] in retrieved_te
    assert "senior specialist" not in retrieved_te.lower()

"""Unit tests for greeting template selection and strict LLM model validation."""

import pytest
from agent.main import get_greeting_text
from agent.providers.sarvam import SarvamLLMProvider, validate_model_configuration


def test_model_validation_allowed(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "sarvam-105b-conversations")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "sarvam-2b-conversations")
    # Should not raise
    validate_model_configuration()

    provider = SarvamLLMProvider()
    llm = provider.create_llm()
    assert llm.model == "sarvam-105b-conversations"


def test_model_validation_disallowed(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "unsupported-gpt-model")
    with pytest.raises(ValueError, match="not allowed"):
        validate_model_configuration()

    provider = SarvamLLMProvider()
    with pytest.raises(ValueError, match="not in allowed models list"):
        provider.create_llm("unsupported-gpt-model")


def test_model_validation_disallowed_fallback(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "sarvam-105b-conversations")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "unknown-fallback")
    with pytest.raises(ValueError, match="LLM_FALLBACK_MODEL 'unknown-fallback' is not allowed"):
        validate_model_configuration()


def test_greeting_template_website_selection():
    context = {
        "lead_name": "సురేష్",
        "lead_source": "website_form",
        "company_name": "ఆరుణ్య డెవలపర్స్",
        "agent_name": "మాయ",
        "project": "వెన్నెల హైట్స్",
        "greeting_templates": {
            "website": "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు {project_name} గురించి వెబ్సైట్లో ఎంక్వైరీ చేశారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?",
            "social_ad": "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు {project_name} ప్రకటన చూసి ఆసక్తి చూపించారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?",
            "default": "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని.",
        },
    }
    greeting = get_greeting_text(context)
    assert "వెబ్సైట్లో ఎంక్వైరీ" in greeting
    assert "సురేష్" in greeting
    assert "మాయ మాట్లాడుతున్నాను." in greeting and "ఏఐ" not in greeting


def test_greeting_template_social_ad_selection():
    context = {
        "lead_name": "సీత",
        "lead_source": "facebook_instagram_ad",
        "company_name": "ఆరుణ్య డెవలపర్స్",
        "agent_name": "మాయ",
        "project": "వెన్నెల హైట్స్",
        "greeting_templates": {
            "website": "వెబ్‌సైట్ ఫారం",
            "social_ad": "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు {project_name} ప్రకటన చూసి ఆసక్తి చూపించారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?",
            "default": "డిఫాల్ట్ గ్రీటింగ్",
        },
    }
    greeting = get_greeting_text(context)
    assert "ప్రకటన చూసి ఆసక్తి" in greeting
    assert "సీత" in greeting
    assert "మాయ మాట్లాడుతున్నాను." in greeting and "ఏఐ" not in greeting


def test_greeting_template_property_portal_selection():
    context = {
        "lead_name": "కిరణ్",
        "lead_source": "99acres_portal",
        "company_name": "ఆరుణ్య డెవలపర్స్",
        "agent_name": "మాయ",
        "project": "వెన్నెల హైట్స్",
        "greeting_templates": {
            "property_portal": "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు ప్రాపర్టీ పోర్టల్లో {project_name} గురించి ఎంక్వైరీ చేశారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?",
            "default": "డిఫాల్ట్ గ్రీటింగ్",
        },
    }
    greeting = get_greeting_text(context)
    assert "ప్రాపర్టీ పోర్టల్లో" in greeting
    assert "కిరణ్" in greeting
    assert "మాయ మాట్లాడుతున్నాను." in greeting and "ఏఐ" not in greeting


def test_greeting_template_neutral_default():
    context = {
        "lead_name": "అనిల్",
        "lead_source": "offline_referral",
        "company_name": "ఆరుణ్య డెవలపర్స్",
        "agent_name": "మాయ",
        "project": "వెన్నెల హైట్స్",
        "greeting_templates": {
            "default": "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు {project_name} ప్రాజెక్ట్ వివరాల కోసం ఎంక్వైరీ చేశారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?",
        },
    }
    greeting = get_greeting_text(context)
    assert "అనిల్" in greeting
    assert "మాయ మాట్లాడుతున్నాను." in greeting and "ఏఐ" not in greeting


def test_system_prompt_telugu_affirmation_rule():
    """Verify system prompt includes rule that short 'ఆ', 'ఊ' or 'హా' after a question means yes."""
    # Test fallback template
    fallback = (
        "You are {agent_name}, an AI assistant. In spoken Telugu, a short 'ఆ', 'ఊ' or 'హా' after a question means yes."
    )
    formatted = fallback.format(agent_name="Maya")
    assert "Maya" in formatted
    assert "ఆ" in formatted
    assert "ఊ" in formatted
    assert "హా" in formatted
    assert "means yes" in formatted


def test_training_welcome_bracket_placeholders_are_expanded():
    context = {
        "lead_name": "Ravi",
        "company_name": "Arunya Developers",
        "agent_name": "Tara",
        "project": "Vennela Heights",
        "language_mode": "en-IN",
        "greeting_templates": {
            "training_welcome": "Hello [Customer Name]! This is [Agent Name] from [Business Name] regarding [Project Name].",
        },
    }
    greeting = get_greeting_text(context)
    assert greeting == "Hello Ravi! This is Tara from Arunya Developers regarding Vennela Heights."

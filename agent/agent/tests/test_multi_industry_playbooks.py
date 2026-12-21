"""Tests for Multi-Industry Playbooks & Universal Tools in agent/agent:
- Registry of 4 playbooks (REAL_ESTATE, BFSI_LOANS, EDUCATION, AUTOMOTIVE)
- Universal tools: book_appointment, transfer_to_human, schedule_auto_retry, check_catalog_or_eligibility
- Extended WhatsApp assets (syllabus, quotation, kyc_link, order_confirmation)
- Caller memory prompt formatting
"""

from datetime import datetime
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo
import pytest

from agent.api_client import ApiClient
from agent.main import format_system_prompt
from agent.playbooks.registry import get_playbook, list_playbooks
from agent.tools import create_call_tools

FIXED_NOW = datetime(2026, 10, 1, 11, 0, tzinfo=ZoneInfo("Asia/Kolkata"))


def test_playbook_registry():
    """Verify registry loads all 4 launch verticals and falls back gracefully."""
    playbooks = list_playbooks()
    assert len(playbooks) == 4
    vertical_ids = {p.vertical_id for p in playbooks}
    assert vertical_ids == {"REAL_ESTATE", "BFSI_LOANS", "EDUCATION", "AUTOMOTIVE"}

    # Test individual lookups
    re_pb = get_playbook("REAL_ESTATE")
    assert re_pb.default_appointment_type == "SITE_VISIT"
    assert re_pb.default_whatsapp_asset == "brochure"
    assert "2BHK" in re_pb.domain_vocabulary

    bfsi_pb = get_playbook("BFSI_LOANS")
    assert bfsi_pb.default_appointment_type == "SALES_CALL"
    assert bfsi_pb.default_whatsapp_asset == "kyc_link"
    assert "CIBIL" in bfsi_pb.domain_vocabulary
    assert any("RBI" in r for r in bfsi_pb.compliance_rules)

    edu_pb = get_playbook("EDUCATION")
    assert edu_pb.default_appointment_type == "DEMO_CLASS"
    assert edu_pb.default_whatsapp_asset == "syllabus"
    assert "JEE Main" in edu_pb.domain_vocabulary

    auto_pb = get_playbook("AUTOMOTIVE")
    assert auto_pb.default_appointment_type == "TEST_DRIVE"
    assert auto_pb.default_whatsapp_asset == "quotation"
    assert "test drive" in auto_pb.domain_vocabulary

    # Fallback to REAL_ESTATE
    unknown_pb = get_playbook("UNKNOWN_VERTICAL")
    assert unknown_pb.vertical_id == "REAL_ESTATE"


def test_playbook_multilingual_opening_hooks():
    """Verify each playbook provides Telugu, Hindi, English opening hooks."""
    for vertical in ("REAL_ESTATE", "BFSI_LOANS", "EDUCATION", "AUTOMOTIVE"):
        pb = get_playbook(vertical)
        for lang in ("te-IN", "hi-IN", "en-IN"):
            assert lang in pb.opening_hooks
            hook = pb.opening_hooks[lang]
            assert "{agent_name}" in hook
            assert "{company_name}" in hook


@pytest.mark.asyncio
async def test_universal_book_appointment_tool():
    """Test book_appointment handles custom appointment types like TEST_DRIVE and DEMO_CLASS."""
    mock_api = AsyncMock(spec=ApiClient)
    tools = create_call_tools("call_apt_test", mock_api, now_fn=lambda: FIXED_NOW)
    book_tool = next(t for t in tools if t.info.name == "book_appointment")

    res = await book_tool(
        date="2026-10-02",
        time_slot="15:00",
        appointment_type="TEST_DRIVE",
        location_or_mode="Banjara Hills Showroom",
    )
    assert "టెస్ట్ డ్రైవ్" in res
    assert "కన్ఫర్మ్ చేశాము" in res

    mock_api.record_call_action.assert_called_once_with(
        "call_apt_test",
        "appointment_booked",
        {
            "date": "2026-10-02",
            "time_slot": "15:00",
            "datetime": "2026-10-02T15:00:00+05:30",
            "appointment_type": "TEST_DRIVE",
            "location_or_mode": "Banjara Hills Showroom",
        },
    )


@pytest.mark.asyncio
async def test_transfer_to_human_tool():
    """Test transfer_to_human confirms carrier transfer before signaling termination."""
    mock_api = AsyncMock(spec=ApiClient)
    mock_api.transfer_call = AsyncMock(return_value={"ok": True, "transferred_to_last4": "0001"})
    end_requested = []

    def on_end(reason):
        end_requested.append(reason)

    tools = create_call_tools(
        "call_transfer_test",
        mock_api,
        on_end_call_requested=on_end,
        now_fn=lambda: FIXED_NOW,
        project_context={
            "training_spec": {
                "human_transfer_enabled": True,
                "human_transfer_number": "+919800000001",
            }
        },
    )
    transfer_tool = next(t for t in tools if t.info.name == "transfer_to_human")

    res = await transfer_tool(
        department="loans",
        urgency="high",
        whisper_summary="Customer earns 1.2L/mo, needs 25L home loan immediately.",
    )
    assert "కనెక్ట్ చేస్తున్నాను" in res
    assert end_requested == ["transfer_initiated"]

    mock_api.transfer_call.assert_called_once_with(
        "call_transfer_test",
        target_number="+919800000001",
        department="loans",
        urgency="high",
        whisper_summary="Customer earns 1.2L/mo, needs 25L home loan immediately.",
    )


@pytest.mark.asyncio
async def test_extended_whatsapp_assets():
    """Test send_on_whatsapp accepts multi-industry assets (syllabus, quotation, kyc_link)."""
    mock_api = AsyncMock(spec=ApiClient)
    tools = create_call_tools("call_wa_assets", mock_api, now_fn=lambda: FIXED_NOW)
    wa_tool = next(t for t in tools if t.info.name == "send_on_whatsapp")

    # Syllabus
    res_syl = await wa_tool(item="syllabus")
    assert "సిలబస్" in res_syl

    # Quotation
    res_quot = await wa_tool(item="quotation")
    assert "కొటేషన్" in res_quot

    # KYC Link
    res_kyc = await wa_tool(item="kyc_link")
    assert "కేవైసీ" in res_kyc


@pytest.mark.asyncio
async def test_check_catalog_or_eligibility():
    """Test catalog & eligibility lookup tool."""
    mock_api = AsyncMock(spec=ApiClient)
    multi_project_facts = (
        "<<<FACTS\n"
        "Key Offerings & Pricing:\n"
        "- పర్సనల్ లోన్ వడ్డీ రేట్లు: 10.5% per annum\n"
        "- JEE / NEET Coaching Syllabus & Batches\n"
        "- వాహన మైలేజ్ & వేరియంట్స్: 22 kmpl\n"
        "FACTS>>>"
    )
    tools = create_call_tools(
        "call_catalog",
        mock_api,
        now_fn=lambda: FIXED_NOW,
        project_context={"project_facts": multi_project_facts},
    )
    catalog_tool = next(t for t in tools if t.info.name == "check_catalog_or_eligibility")

    res_loan = await catalog_tool(topic="interest_rates")
    assert "పర్సనల్ లోన్" in res_loan or "వడ్డీ రేట్లు" in res_loan

    res_edu = await catalog_tool(topic="course_syllabus")
    assert "JEE" in res_edu or "NEET" in res_edu

    res_auto = await catalog_tool(topic="vehicle_specs")
    assert "మైలేజ్" in res_auto or "వేరియంట్స్" in res_auto


def test_caller_memory_prompt_injection():
    """Verify format_system_prompt appends previous summary and extracted data."""
    ctx = {
        "system_prompt": "You are a sales agent for {company_name}.",
        "company_name": "Test Org",
        "lead_name": "Ravi",
        "caller_memory": {
            "previous_summary": "Customer inquired about 3BHK flat last Tuesday.",
            "extracted_data": {"budget": "₹ 1.2 Crore", "timeline": "3 months"},
            "last_outcome": "visit_interested",
        },
    }
    prompt = format_system_prompt(ctx, now=FIXED_NOW)
    assert "CALLER RECENT MEMORY" in prompt
    assert "Customer inquired about 3BHK flat last Tuesday" in prompt
    assert "1.2 Crore" in prompt
    assert "NEVER re-ask questions that are already answered above" in prompt

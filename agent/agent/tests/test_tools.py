"""Unit tests for tool -> /api mapping, booking date/time validation, and single booking / turn rules."""

from datetime import datetime
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from agent.api_client import ApiClient
from agent.tools import (
    create_call_tools,
    parse_booking_datetime,
    validate_booking_datetime,
)

IST = ZoneInfo("Asia/Kolkata")
FIXED_NOW = datetime(2026, 10, 1, 14, 0, 0, tzinfo=IST)


def test_booking_datetime_rules():
    """Tests date and time parsing, past time rejection, visit hours enforcement, and valid combinations."""
    # 1. 'tomorrow 16:00' resolves correctly
    valid, err = validate_booking_datetime("2026-10-02", "16:00", now=FIXED_NOW)
    assert valid is True
    assert err is None

    # 2. Today in future hours (e.g. 17:00 when now is 14:00) resolves correctly
    valid, err = validate_booking_datetime("2026-10-01", "17:00", now=FIXED_NOW)
    assert valid is True
    assert err is None

    # 3. 21:00 is rejected (outside visit hours 10:00-18:00)
    valid, err = validate_booking_datetime("2026-10-02", "21:00", now=FIXED_NOW)
    assert valid is False
    assert "10:00" in err and "18:00" in err

    # 4. 09:00 is rejected (before visit hours)
    valid, err = validate_booking_datetime("2026-10-02", "09:00", now=FIXED_NOW)
    assert valid is False
    assert "10:00" in err and "18:00" in err

    # 5. A past time is rejected (yesterday)
    valid, err = validate_booking_datetime("2026-09-30", "16:00", now=FIXED_NOW)
    assert valid is False
    assert "గడిచిపోయింది" in err

    # 6. A past time today (e.g. 11:00 when now is 14:00) is rejected
    valid, err = validate_booking_datetime("2026-10-01", "11:00", now=FIXED_NOW)
    assert valid is False
    assert "గడిచిపోయింది" in err

    # 7. Unparseable date or time rejected with clear format instructions
    valid, err = validate_booking_datetime("రేపు", "16:00", now=FIXED_NOW)
    assert valid is False
    assert "YYYY-MM-DD" in err

    valid, err = validate_booking_datetime("2026-10-02", "సాయంత్రం", now=FIXED_NOW)
    assert valid is False
    assert "HH:MM" in err


def test_parse_booking_datetime_iso():
    dt = parse_booking_datetime("2026-10-02", "16:00")
    assert dt is not None
    assert dt.year == 2026
    assert dt.month == 10
    assert dt.day == 2
    assert dt.hour == 16
    assert dt.minute == 0
    assert dt.tzinfo is not None


@pytest.mark.asyncio
async def test_tool_book_site_visit_success_and_update():
    mock_api = AsyncMock(spec=ApiClient)
    started_tools = []

    def on_started(tname):
        started_tools.append(tname)

    tools = create_call_tools(
        "call_abc123",
        mock_api,
        on_tool_started=on_started,
        now_fn=lambda: FIXED_NOW,
    )
    book_tool = next(t for t in tools if t.info.name == "book_site_visit")

    # 1. Initial valid booking (tomorrow 16:00)
    res1 = await book_tool(date="2026-10-02", time_slot="16:00")
    assert "విజయవంతంగా బుక్ చేయబడింది" in res1
    assert "కన్ఫర్మ్ చేశాము" in res1

    mock_api.record_call_action.assert_called_once_with(
        "call_abc123",
        "site_visit_booked",
        {
            "date": "2026-10-02",
            "time_slot": "16:00",
            "datetime": "2026-10-02T16:00:00+05:30",
        },
    )
    assert started_tools == ["book_site_visit"]

    # 2. Caller changes time in the same call -> single booking rule (update existing)
    mock_api.reset_mock()
    res2 = await book_tool(date="2026-10-03", time_slot="11:00")
    assert "అప్‌డేట్ చేయబడింది" in res2

    mock_api.record_call_action.assert_called_once_with(
        "call_abc123",
        "site_visit_updated",
        {
            "date": "2026-10-03",
            "time_slot": "11:00",
            "datetime": "2026-10-03T11:00:00+05:30",
            "is_update": True,
        },
    )


@pytest.mark.asyncio
async def test_end_call_in_same_turn_as_book_site_visit_is_ignored():
    """Enforce in code: if end_call arrives in the same turn as book_site_visit,

    ignore the end_call, run the booking tool, and let the agent speak confirmation.
    """
    mock_api = AsyncMock(spec=ApiClient)
    end_call_called = []

    def mock_end(reason):
        end_call_called.append(reason)

    tools = create_call_tools(
        "call_abc123",
        mock_api,
        on_end_call_requested=mock_end,
        now_fn=lambda: FIXED_NOW,
    )
    book_tool = next(t for t in tools if t.info.name == "book_site_visit")
    end_tool = next(t for t in tools if t.info.name == "end_call")

    # LLM executes book_site_visit and end_call in the same turn
    book_res = await book_tool(date="2026-10-02", time_slot="16:00")
    assert "విజయవంతంగా బుక్ చేయబడింది" in book_res

    end_res = await end_tool(reason="visit_booked")
    # end_call is IGNORED
    assert end_call_called == []
    assert "కాల్ ఇప్పుడు ముగించవద్దు" in end_res

    # Booking was recorded successfully
    mock_api.record_call_action.assert_called_once_with(
        "call_abc123",
        "site_visit_booked",
        {
            "date": "2026-10-02",
            "time_slot": "16:00",
            "datetime": "2026-10-02T16:00:00+05:30",
        },
    )


@pytest.mark.asyncio
async def test_end_call_allowed_after_caller_done():
    """end_call is only allowed after the caller has said they are done (bye, thanks, nothing else)."""
    mock_api = AsyncMock(spec=ApiClient)
    end_call_called = []

    def mock_end(reason):
        end_call_called.append(reason)

    tools = create_call_tools(
        "call_abc123",
        mock_api,
        on_end_call_requested=mock_end,
        now_fn=lambda: FIXED_NOW,
    )
    end_tool = next(t for t in tools if t.info.name == "end_call")

    # If caller hasn't said they are done, end_call is ignored
    tools.reset_turn("నాకు 3BHK కావాలి")
    res1 = await end_tool(reason="done")
    assert end_call_called == []
    assert "కాల్ ఇప్పుడు ముగించవద్దు" in res1

    # When caller says "థాంక్స్ అండి, బై", end_call is allowed
    tools.reset_turn("సరే అండి, థాంక్స్, బై")
    res2 = await end_tool(reason="caller_done")
    assert "Call ending" in res2
    assert end_call_called == ["caller_done"]


@pytest.mark.asyncio
async def test_tool_request_callback():
    mock_api = AsyncMock(spec=ApiClient)
    tools = create_call_tools(
        "call_abc123",
        mock_api,
        now_fn=lambda: FIXED_NOW,
    )
    cb_tool = next(t for t in tools if t.info.name == "request_callback")

    res = await cb_tool(date="2026-10-02", time="17:00")
    assert "కాల్ బ్యాక్ సమయం నోట్ చేయబడింది" in res

    mock_api.record_call_action.assert_called_once_with(
        "call_abc123",
        "callback_requested",
        {
            "date": "2026-10-02",
            "time": "17:00",
            "datetime": "2026-10-02T17:00:00+05:30",
            "requested_for": "2026-10-02T17:00:00+05:30",
        },
    )


@pytest.mark.asyncio
async def test_tool_mark_not_interested_allows_end_call():
    mock_api = AsyncMock(spec=ApiClient)
    end_call_called = []

    def mock_end(reason):
        end_call_called.append(reason)

    tools = create_call_tools(
        "call_abc123",
        mock_api,
        on_end_call_requested=mock_end,
    )
    not_interested_tool = next(t for t in tools if t.info.name == "mark_not_interested")

    res = await not_interested_tool()
    assert "not interested" in res.lower()

    mock_api.record_call_action.assert_called_once_with(
        "call_abc123",
        "not_interested",
        {},
    )
    assert end_call_called == ["not_interested"]


@pytest.mark.asyncio
async def test_tool_add_to_dnc_allows_end_call():
    mock_api = AsyncMock(spec=ApiClient)
    end_call_called = []

    def mock_end(reason):
        end_call_called.append(reason)

    tools = create_call_tools(
        "call_abc123",
        mock_api,
        on_end_call_requested=mock_end,
    )
    dnc_tool = next(t for t in tools if t.info.name == "add_to_dnc")

    res = await dnc_tool()
    assert "will not be called again" in res

    mock_api.record_call_action.assert_called_once_with(
        "call_abc123",
        "dnc_requested",
        {"reason": "Caller explicitly requested DNC during conversation"},
    )
    assert end_call_called == ["dnc_requested"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "phrase",
    [
        "థ్యాంక్ యూ",
        "ఓకే థ్యాంక్ యూ అండి",
        "థాంక్యూ",
        "థ్యాంక్స్",
        "థాంక్స్",
        "ధన్యవాదాలు",
        "బై",
        "బాయ్",
        "అంతే",
        "అంతేనండి",
        "ఇంకేం లేదు",
        "ఏమీ లేదు",
        "సరే అండి బై",
        "thank you",
        "thanks",
        "bye",
        "కాల్ కట్ చేస్తారా",
        "please cut the call",
        "ఓకే, థాంక్యూ!",
        "సరే అండి... ఇంకేం లేదు.",
    ],
)
async def test_all_caller_done_phrases(phrase):
    """Test that all specified Telugu and Latin variations allow end_call with punctuation/whitespace normalization."""
    from agent.tools import is_caller_done_phrase

    assert is_caller_done_phrase(phrase), f"Failed to recognize done phrase: {phrase}"

    mock_api = AsyncMock(spec=ApiClient)
    end_call_called = []
    tools = create_call_tools(
        "call_abc123",
        mock_api,
        on_end_call_requested=lambda reason: end_call_called.append(reason),
    )
    end_tool = next(t for t in tools if t.info.name == "end_call")
    tools.reset_turn(phrase)
    res = await end_tool(reason="caller_done")
    assert "Call ending" in res
    assert end_call_called == ["caller_done"]


@pytest.mark.asyncio
async def test_send_on_whatsapp_tool():
    """Test send_on_whatsapp tool for brochure and location requests and validation."""
    mock_api = AsyncMock(spec=ApiClient)
    tools = create_call_tools("call_wa_test", mock_api)
    wa_tool = next(t for t in tools if t.info.name == "send_on_whatsapp")

    # 1. Brochure request
    res_brochure = await wa_tool(item="brochure")
    assert "బ్రోచర్" in res_brochure
    mock_api.record_call_action.assert_called_with(
        "call_wa_test",
        "whatsapp_requested",
        {"item": "brochure"},
    )

    # 2. Location request
    mock_api.record_call_action.reset_mock()
    res_location = await wa_tool(item="Location")
    assert "లొకేషన్" in res_location
    mock_api.record_call_action.assert_called_with(
        "call_wa_test",
        "whatsapp_requested",
        {"item": "location"},
    )

    # 3. Invalid item
    mock_api.record_call_action.reset_mock()
    res_invalid = await wa_tool(item="something_else")
    assert "Invalid item" in res_invalid
    mock_api.record_call_action.assert_not_called()



@pytest.mark.asyncio
async def test_site_visit_confirmation_follows_a_whatsapp_location_request(monkeypatch):
    """After the caller asked for the location on WhatsApp, the booking confirmation says WhatsApp."""
    monkeypatch.delenv("WHATSAPP_FOLLOWUP_ENABLED", raising=False)

    async def book(ask_location_first: bool) -> str:
        tools = create_call_tools("call_wa_book", AsyncMock(spec=ApiClient), now_fn=lambda: FIXED_NOW)
        if ask_location_first:
            await next(t for t in tools if t.info.name == "send_on_whatsapp")(item="location")
        return await next(t for t in tools if t.info.name == "book_site_visit")(date="2026-10-02", time_slot="16:00")

    asked = await book(ask_location_first=True)
    assert "వాట్సాప్" in asked and "సేల్స్ టీమ్" not in asked

    not_asked = await book(ask_location_first=False)
    assert "సేల్స్ టీమ్" in not_asked


@pytest.mark.asyncio
async def test_get_property_detail_tool():
    """Tests dynamic in-memory lookup for property details (pricing, floor plans, amenities, location, rera)."""
    mock_api = AsyncMock(spec=ApiClient)
    project_context = {
        "project_facts": (
            "2BHK ధర ₹95 లక్షల నుంచి ₹1.05 కోట్ల వరకు, బేస్ రేట్ చ.అ.కి ₹7600.\n"
            "2BHK సైజులు 1245 నుంచి 1340 స్క్వేర్ ఫీట్, ఈస్ట్ మరియు నార్త్ ఫేసింగ్ అందుబాటులో ఉన్నాయి.\n"
            "40,000 చ.అ. గ్రాండ్ క్లబ్‌హౌస్, స్విమ్మింగ్ పూల్ ఉన్నాయి.\n"
            "తెల్లాపూర్ - ఉస్మాన్ నగర్ మెయిన్ రోడ్డు వద్ద ఉంది. ఓఆర్ఆర్ ఎగ్జిట్ 3కి 10 నిమిషాలు.\n"
            "పొసెషన్ డిసెంబర్ 2028. ప్రాజెక్ట్ కి HMDA మరియు తెలంగాణ RERA అప్రూవల్స్ ఉన్నాయి."
        )
    }
    tools = create_call_tools("call_detail_test", mock_api, now_fn=lambda: FIXED_NOW, project_context=project_context)
    detail_tool = next(t for t in tools if t.info.name == "get_property_detail")

    # 1. Pricing lookup
    res_price = await detail_tool(topic="pricing")
    assert "95 లక్షల" in res_price or "2BHK" in res_price
    assert "7600" in res_price

    # 2. Floor plans lookup
    res_plans = await detail_tool(topic="floor_plans")
    assert "1245" in res_plans or "1340" in res_plans
    assert "ఈస్ట్" in res_plans

    # 3. Amenities lookup
    res_amenities = await detail_tool(topic="amenities")
    assert "క్లబ్‌హౌస్" in res_amenities
    assert "స్విమ్మింగ్ పూల్" in res_amenities

    # 4. Location highlights lookup
    res_loc = await detail_tool(topic="location_highlights")
    assert "తెల్లాపూర్" in res_loc
    assert "ఓఆర్ఆర్" in res_loc

    # 5. Possession & RERA lookup
    res_rera = await detail_tool(topic="possession_and_rera")
    assert "2028" in res_rera
    assert "RERA" in res_rera or "రెరా" in res_rera

    # 6. Topic alias fallback
    res_alias = await detail_tool(topic="flat budget")
    assert "95 లక్షల" in res_alias


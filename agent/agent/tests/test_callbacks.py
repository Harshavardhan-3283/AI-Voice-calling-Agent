"""Unit tests for callback scheduling validation, time conversion, and tool behavior (Prompt 16)."""

from datetime import datetime
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from agent.api_client import ApiClient
from agent.tools import create_call_tools, validate_callback_datetime

IST = ZoneInfo("Asia/Kolkata")
FIXED_NOW = datetime(2026, 10, 1, 14, 0, 0, tzinfo=IST)  # 2:00 PM IST


def test_callback_time_outside_window_rejected_9_1():
    """Edge Case 9.1: The caller says 'call me at 11 PM'. Expected result: rejected; the agent asks for another time."""
    valid, err, dt = validate_callback_datetime("23:00", now=FIXED_NOW)
    assert valid is False
    assert dt is None
    assert "09:00" in err or "9:00" in err

    # Also test '11:00 PM' string
    valid_pm, err_pm, _ = validate_callback_datetime("11:00 PM", now=FIXED_NOW)
    assert valid_pm is False
    assert "9:00" in err_pm


def test_callback_time_under_5_minutes_rejected_9_2():
    """Edge Case 9.2: The caller says 'call me in 3 minutes'. Expected result: rejected (< 5 minutes)."""
    # FIXED_NOW is 14:00, 3 minutes later is 14:03
    valid, err, dt = validate_callback_datetime("14:03", now=FIXED_NOW)
    assert valid is False
    assert dt is None
    assert "5 నిమిషాల" in err

    # With explicit today's date
    valid_d, err_d, _ = validate_callback_datetime("14:03", preferred_date="2026-10-01", now=FIXED_NOW)
    assert valid_d is False
    assert "5 నిమిషాల" in err_d


def test_callback_time_on_window_edge_21_00_rejected_9_6():
    """Edge Case 9.6: The callback time falls on the calling window edge (21:00). Expected result: rejected."""
    valid, err, dt = validate_callback_datetime("21:00", now=FIXED_NOW)
    assert valid is False
    assert dt is None
    assert "9:00" in err


def test_callback_time_conversion_today_vs_tomorrow_r2():
    """R2: If no date is given, use today if the time is later than now plus 5 minutes, otherwise tomorrow."""
    # 1. Later than now + 5 min today (e.g. 15:30 when now is 14:00) -> today (2026-10-01)
    valid, err, dt = validate_callback_datetime("15:30", now=FIXED_NOW)
    assert valid is True
    assert err is None
    assert dt == datetime(2026, 10, 1, 15, 30, 0, tzinfo=IST)

    # 2. Earlier than now (e.g. 10:00 when now is 14:00) -> tomorrow (2026-10-02)
    valid_tmrw, err_tmrw, dt_tmrw = validate_callback_datetime("10:00", now=FIXED_NOW)
    assert valid_tmrw is True
    assert err_tmrw is None
    assert dt_tmrw == datetime(2026, 10, 2, 10, 0, 0, tzinfo=IST)


def test_callback_past_time_with_explicit_date_rejected():
    """R3: Reject a time in the past when explicit past date is given."""
    valid, err, dt = validate_callback_datetime("15:00", preferred_date="2026-09-30", now=FIXED_NOW)
    assert valid is False
    assert dt is None
    assert "గడిచిపోయింది" in err


@pytest.mark.asyncio
async def test_tool_request_callback_execution():
    """R2 & R3: Tool execution saves callback state and posts callback_requested action with requested_for."""
    mock_api = AsyncMock(spec=ApiClient)
    tools = create_call_tools(
        "call_callback_123",
        mock_api,
        now_fn=lambda: FIXED_NOW,
    )
    cb_tool = next(t for t in tools if t.info.name == "request_callback")

    # Call with preferred_time = "16:00"
    res = await cb_tool(preferred_time="16:00")
    assert "కాల్ బ్యాక్ సమయం నోట్ చేయబడింది" in res
    assert "2026-10-01 16:00" in res

    mock_api.record_call_action.assert_called_once_with(
        "call_callback_123",
        "callback_requested",
        {
            "date": "2026-10-01",
            "time": "16:00",
            "datetime": "2026-10-01T16:00:00+05:30",
            "requested_for": "2026-10-01T16:00:00+05:30",
        },
    )


@pytest.mark.asyncio
async def test_tool_request_callback_rejected_outside_window():
    """Tool returns rejection message for outside window time and does not call record_call_action."""
    mock_api = AsyncMock(spec=ApiClient)
    tools = create_call_tools(
        "call_callback_123",
        mock_api,
        now_fn=lambda: FIXED_NOW,
    )
    cb_tool = next(t for t in tools if t.info.name == "request_callback")

    res = await cb_tool(preferred_time="22:30")
    assert "మా కాలింగ్ సమయం" in res
    mock_api.record_call_action.assert_not_called()

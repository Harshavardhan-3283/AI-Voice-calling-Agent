"""Unit tests for ApiClient with mock aiohttp session."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from agent.api_client import ApiClient


@pytest.mark.asyncio
async def test_api_client_retries_and_succeeds():
    client = ApiClient(base_url="http://localhost:3000", max_retries=3, initial_backoff=0.01)

    # Mock response object
    mock_resp_fail = MagicMock()
    mock_resp_fail.status = 500
    mock_resp_fail.text = AsyncMock(return_value="Server Error")

    mock_resp_ok = MagicMock()
    mock_resp_ok.status = 200
    mock_resp_ok.json = AsyncMock(return_value={"success": True, "call_id": "test_123"})

    mock_session = MagicMock()
    # Fails first two times, succeeds on third attempt
    mock_session.request = MagicMock(
        side_effect=[
            AsyncMock(__aenter__=AsyncMock(return_value=mock_resp_fail)),
            AsyncMock(__aenter__=AsyncMock(return_value=mock_resp_fail)),
            AsyncMock(__aenter__=AsyncMock(return_value=mock_resp_ok)),
        ]
    )

    with patch.object(client, "get_session", AsyncMock(return_value=mock_session)):
        res = await client.get_call_context("test_123")
        assert res["success"] is True
        assert res["call_id"] == "test_123"
        assert mock_session.request.call_count == 3


@pytest.mark.asyncio
async def test_api_client_non_critical_failure_does_not_raise():
    """Logging events should return False on permanent failure and never crash the call."""
    client = ApiClient(base_url="http://localhost:3000", max_retries=2, initial_backoff=0.01)

    mock_resp_fail = MagicMock()
    mock_resp_fail.status = 503
    mock_resp_fail.text = AsyncMock(return_value="Service Unavailable")

    mock_session = MagicMock()
    mock_session.request = MagicMock(return_value=AsyncMock(__aenter__=AsyncMock(return_value=mock_resp_fail)))

    with patch.object(client, "get_session", AsyncMock(return_value=mock_session)):
        success = await client.log_call_event("test_123", "turn_latency", {"ms": 150})
        assert success is False
        assert mock_session.request.call_count == 2


@pytest.mark.asyncio
async def test_api_client_critical_failure_raises():
    """Critical requests like context or outcome update should raise if retries exhausted."""
    client = ApiClient(base_url="http://localhost:3000", max_retries=2, initial_backoff=0.01)

    mock_resp_fail = MagicMock()
    mock_resp_fail.status = 404
    mock_resp_fail.text = AsyncMock(return_value="Call Not Found")

    mock_session = MagicMock()
    mock_session.request = MagicMock(return_value=AsyncMock(__aenter__=AsyncMock(return_value=mock_resp_fail)))

    with patch.object(client, "get_session", AsyncMock(return_value=mock_session)):
        with pytest.raises(RuntimeError, match="Critical API request failed"):
            await client.get_call_context("test_missing")


@pytest.mark.asyncio
async def test_failed_profile_write_does_not_spool_personal_data_to_disk(caplog):
    client = ApiClient(base_url="http://localhost:3000", max_retries=1)
    client._request = AsyncMock(return_value=None)
    private_email = "caller.private@example.com"

    saved = await client.save_lead_profile(
        "call_private_test",
        {"summary": "caller requested a callback", "email": private_email},
    )

    assert saved is False
    assert private_email not in caplog.text
    assert "no local transcript/profile copy was retained" in caplog.text

"""HTTP client for communicating with the Node.js /api backend.

All requests are authenticated using INTERNAL_API_TOKEN.
Includes brief retry logic with exponential backoff so that temporary network
glitches or logging failures never crash an active voice call.
"""

import asyncio
import json
import logging
import os
from typing import Any, Dict, Optional

import aiohttp

logger = logging.getLogger("voice_agent.api_client")


class StreamStartError(RuntimeError):
    """The API refused or could not process a stream start (status code attached)."""

    def __init__(self, message: str, status: int = 0, code: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


class ApiClient:
    """Async HTTP client for internal API endpoints."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        internal_token: Optional[str] = None,
        max_retries: int = 3,
        initial_backoff: float = 0.2,
    ):
        self.base_url = (base_url or os.environ.get("API_BASE_URL", "http://localhost:3000")).rstrip("/")
        self.internal_token = internal_token or os.environ.get(
            "INTERNAL_API_TOKEN", "your_internal_worker_secret_token"
        )
        self.max_retries = max_retries
        self.initial_backoff = initial_backoff
        self._session: Optional[aiohttp.ClientSession] = None
        self._in_flight: set[asyncio.Future[Any]] = set()

    async def get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            headers = {
                "x-internal-token": self.internal_token,
                "Content-Type": "application/json",
            }
            timeout = aiohttp.ClientTimeout(total=5.0)
            self._session = aiohttp.ClientSession(headers=headers, timeout=timeout)
        return self._session

    async def drain(self, timeout: float = 3.0) -> None:
        """Wait for all in-flight HTTP requests to complete."""
        if self._in_flight:
            try:
                await asyncio.wait(list(self._in_flight), timeout=timeout)
            except Exception as e:
                logger.warning("[API Client] Error draining in-flight requests: %s", e)

    async def close(self) -> None:
        """Finish posting all events before closing the API client session."""
        await self.drain(timeout=3.0)
        if self._session and not self._session.closed:
            await self._session.close()

    async def _request(
        self,
        method: str,
        path: str,
        json_data: Optional[Dict[str, Any]] = None,
        is_critical: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Executes an HTTP request with brief retries.

        Args:
            method: 'GET' or 'POST'
            path: endpoint path (e.g. '/internal/calls/123/context')
            json_data: request body dict for POST requests
            is_critical: if True and all retries fail, raises RuntimeError.
                         if False (e.g. logging events), returns None without raising.
        """
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[None] = loop.create_future()
        self._in_flight.add(fut)
        try:
            return await self._do_request(method, path, json_data, is_critical)
        finally:
            fut.set_result(None)
            self._in_flight.discard(fut)

    async def _do_request(
        self,
        method: str,
        path: str,
        json_data: Optional[Dict[str, Any]] = None,
        is_critical: bool = False,
    ) -> Optional[Dict[str, Any]]:
        url = f"{self.base_url}{path}"
        session = await self.get_session()
        last_error = None

        for attempt in range(1, self.max_retries + 1):
            try:
                async with session.request(method, url, json=json_data) as resp:
                    if resp.status in (200, 201):
                        return await resp.json()
                    error_text = await resp.text()
                    last_error = f"HTTP {resp.status}: {error_text}"
                    logger.warning(
                        "[API Client] Request to %s failed (attempt %d/%d): %s",
                        path,
                        attempt,
                        self.max_retries,
                        last_error,
                    )
            except Exception as e:
                last_error = str(e)
                logger.warning(
                    "[API Client] Connection error on %s (attempt %d/%d): %s",
                    path,
                    attempt,
                    self.max_retries,
                    e,
                )

            if attempt < self.max_retries:
                await asyncio.sleep(self.initial_backoff * (2 ** (attempt - 1)))

        if is_critical:
            raise RuntimeError(f"Critical API request failed to {path}: {last_error}")

        logger.error("[API Client] Non-critical request to %s failed permanently: %s", path, last_error)
        return None

    async def get_call_context(self, call_id: str) -> Dict[str, Any]:
        """Fetch everything needed to conduct a voice call."""
        res = await self._request("GET", f"/internal/calls/{call_id}/context", is_critical=True)
        return res or {}

    async def log_call_event(self, call_id: str, event_type: str, payload: Dict[str, Any]) -> bool:
        """Log turn latency, audio streaming events, or errors."""
        res = await self._request(
            "POST",
            f"/internal/calls/{call_id}/events",
            json_data={"type": event_type, "payload": payload},
            is_critical=False,
        )
        return res is not None

    async def record_call_action(self, call_id: str, action: str, payload: Dict[str, Any]) -> bool:
        """Record an LLM function tool action and update lead status."""
        res = await self._request(
            "POST",
            f"/internal/calls/{call_id}/actions",
            json_data={"action": action, "payload": payload},
            is_critical=True,
        )
        return res is not None

    async def update_call_status(self, call_id: str, status: str = "answered") -> bool:
        """Update call status (e.g. to 'answered' when agent joins)."""
        res = await self._request(
            "POST",
            f"/internal/calls/{call_id}/status",
            json_data={"status": status},
            is_critical=False,
        )
        return res is not None

    async def update_call_outcome(self, call_id: str, outcome_data: Dict[str, Any]) -> bool:
        """Update the final call outcome, duration, transcripts, and costs."""
        res = await self._request(
            "POST",
            f"/internal/calls/{call_id}/outcome",
            json_data=outcome_data,
            is_critical=True,
        )
        return res is not None

    async def save_transcript_turns(self, call_id: str, turns: list[Dict[str, Any]]) -> bool:
        """Live transcript: writes completed turns (idempotent on call id + seq)."""
        res = await self._request(
            "POST",
            f"/internal/calls/{call_id}/turns",
            json_data={"turns": turns},
            is_critical=False,
        )
        return res is not None

    async def save_call_recording(self, call_id: str, recording: Dict[str, Any]) -> bool:
        """Recording metadata at the end of a call (path relative to RECORDINGS_DIR)."""
        res = await self._request(
            "POST",
            f"/internal/calls/{call_id}/recording",
            json_data=recording,
            is_critical=False,
        )
        return res is not None

    async def create_test_call(
        self,
        name: str = "Browser Test User",
        phone: str = "+919999999999",
        project_interest: str = "Vennela Heights",
    ) -> Dict[str, Any]:
        """Create a test call for browser/playground testing."""
        res = await self._request(
            "POST",
            "/internal/test-calls",
            json_data={"name": name, "phone": phone, "project_interest": project_interest},
            is_critical=True,
        )
        return res or {}

    async def create_inbound_call(
        self,
        call_sid: str,
        from_phone: str,
        to_phone: str,
        direction: str = "inbound",
        custom_field: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create or locate lead and call record for an inbound phone call."""
        payload: Dict[str, Any] = {
            "call_sid": call_sid,
            "from": from_phone,
            "to": to_phone,
            "direction": direction,
        }
        if custom_field is not None:
            payload["custom_field"] = custom_field

        res = await self._request(
            "POST",
            "/internal/calls/inbound",
            json_data=payload,
            is_critical=True,
        )
        return res or {}

    async def stream_start(
        self,
        call_sid: str,
        stream_sid: str,
        from_phone: str,
        to_phone: str,
        custom_parameters: Optional[Dict[str, Any]] = None,
        link_wait_seconds: float = 5.0,
    ) -> Dict[str, Any]:
        """Registers a Vobiz stream start with the API (POST /internal/calls/stream-start).

        Returns {action, direction, call_id, lead_id, is_dnc, context}. A 404 STREAM_LINK_NOT_FOUND
        (outbound stream whose call row is not linked yet) is retried for up to link_wait_seconds.
        Raises StreamStartError on other client errors or when the API stays unreachable.
        """
        payload: Dict[str, Any] = {
            "call_sid": call_sid,
            "stream_sid": stream_sid,
            "from": from_phone,
            "to": to_phone,
            "custom_parameters": custom_parameters or {},
        }
        url = f"{self.base_url}/internal/calls/stream-start"
        session = await self.get_session()
        deadline = asyncio.get_running_loop().time() + max(0.0, link_wait_seconds)
        transport_failures = 0
        while True:
            try:
                async with session.post(url, json=payload) as resp:
                    if resp.status in (200, 201):
                        return await resp.json()
                    try:
                        body = await resp.json()
                    except Exception:
                        body = {}
                    code = str(body.get("error", "")) if isinstance(body, dict) else ""
                    if resp.status == 404 and code == "STREAM_LINK_NOT_FOUND":
                        if asyncio.get_running_loop().time() < deadline:
                            await asyncio.sleep(0.5)
                            continue
                        raise StreamStartError("Outbound stream not linked to a call row", resp.status, code)
                    if 400 <= resp.status < 500:
                        raise StreamStartError(f"stream-start rejected: HTTP {resp.status} {code}", resp.status, code)
                    transport_failures += 1
                    last_error = f"HTTP {resp.status}"
            except StreamStartError:
                raise
            except Exception as e:
                transport_failures += 1
                last_error = str(e)
            if transport_failures >= self.max_retries:
                raise StreamStartError(f"stream-start failed: {last_error}")
            await asyncio.sleep(self.initial_backoff * (2 ** (transport_failures - 1)))

    async def save_lead_profile(self, call_id: str, profile_payload: Dict[str, Any]) -> bool:
        """Save lead profile, score, reasons, and summary to backend.

        Retries up to max_retries with backoff.
        If all retries fail, writes fallback to agent/failed_profiles/{call_id}.json and logs error.
        """
        try:
            res = await self._request(
                "POST",
                f"/internal/calls/{call_id}/profile",
                json_data=profile_payload,
                is_critical=False,
            )
            if res is not None:
                return True
        except Exception as e:
            logger.error("[API Client] Error saving lead profile for call %s: %s", call_id, e)

        # Fallback to local file agent/failed_profiles/{call_id}.json
        try:
            failed_dir = os.path.join(os.path.dirname(__file__), "failed_profiles")
            os.makedirs(failed_dir, exist_ok=True)
            file_path = os.path.join(failed_dir, f"{call_id}.json")
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(profile_payload, f, ensure_ascii=False, indent=2)
            logger.error(
                "[API Client] Failed saving profile to API for call %s; written fallback to %s",
                call_id,
                file_path,
            )
        except Exception as file_err:
            logger.error(
                "[API Client] Failed writing fallback profile file for call %s: %s",
                call_id,
                file_err,
            )

        return False

    async def get_lead_profile(self, lead_id: str) -> Optional[Dict[str, Any]]:
        """Fetch lead profile by lead ID."""
        return await self._request("GET", f"/internal/leads/{lead_id}/profile", is_critical=False)

    async def get_lead_memory(self, phone: str, org_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Fetch past caller memory, previous summaries, and extracted data by phone."""
        path = f"/api/v1/leads/memory-by-phone?phone={phone}"
        if org_id:
            path += f"&organization_id={org_id}"
        return await self._request("GET", path, is_critical=False)

    async def transfer_call(
        self,
        call_id: str,
        department: str = "sales",
        urgency: str = "normal",
        whisper_summary: str = "",
    ) -> Optional[Dict[str, Any]]:
        """Initiate warm transfer via service endpoint."""
        return await self._request(
            "POST",
            "/service/transfer-call",
            json_data={
                "call_id": call_id,
                "department": department,
                "urgency": urgency,
                "whisper_summary": whisper_summary,
            },
            is_critical=False,
        )

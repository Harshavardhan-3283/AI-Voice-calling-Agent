"""Small, backend-only client for the voice platform's ``/service`` API.

The service key is intentionally confined to this module.  Routes return only
CRM-owned data and proxy recordings, so a browser never learns the key or the
voice platform URL.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

BLOCKED_MESSAGES = {
    "dnc": "This number is on the do-not-call list.",
    "not_allowlisted": "This number is not on the test allowlist.",
    "outside_calling_hours": "Calls are allowed only between 9 AM and 9 PM.",
    "concurrency_full": "All calling lines are busy. Please try again shortly.",
    "no_consent": "Call consent is required before placing an AI call.",
    "invalid_number": "Enter a valid Indian mobile number.",
    "duplicate": "A recent call to this number already exists.",
    "no_business_profile": "This organization has no approved business profile. Please approve and publish a profile in Settings > Voice Agent Knowledge.",
}


@dataclass
class VoiceServiceResult:
    ok: bool
    status_code: int
    data: Dict[str, Any]
    error: Optional[str] = None


def is_enabled() -> bool:
    return bool(settings.VOICE_PLATFORM_ENABLED)


def _configured() -> bool:
    return bool(settings.VOICE_API_URL and settings.VOICE_SERVICE_KEY and settings.VOICE_ORG_ID)


def _headers(range_header: Optional[str] = None, org_id: Optional[str] = None) -> Dict[str, str]:
    headers = {
        "X-Service-Key": settings.VOICE_SERVICE_KEY,
        "X-Crm-Org-Id": org_id or settings.VOICE_ORG_ID,
        "Accept": "application/json",
    }
    if range_header:
        headers["Range"] = range_header
    return headers


def _result(response: httpx.Response) -> VoiceServiceResult:
    try:
        body = response.json()
    except ValueError:
        body = {}
    data = body if isinstance(body, dict) else {}
    error = None if 200 <= response.status_code < 300 else str(data.get("message") or data.get("error") or "Voice service unavailable")
    return VoiceServiceResult(200 <= response.status_code < 300, response.status_code, data, error)


async def create_instant_call(payload: Dict[str, Any], org_id: Optional[str] = None) -> VoiceServiceResult:
    """POST an idempotent CRM call request, retrying only connection failures."""
    if not _configured():
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")
    effective_org_id = org_id or payload.get("org_id")
    for attempt in range(3):
        try:
            async with httpx.AsyncClient(timeout=settings.VOICE_TIMEOUT_SECONDS) as client:
                response = await client.post(
                    f"{settings.VOICE_API_URL}/service/instant-calls",
                    json=payload,
                    headers={**_headers(org_id=effective_org_id), "Content-Type": "application/json"},
                )
            return _result(response)
        except httpx.RequestError as exc:
            if attempt == 2:
                logger.warning("[voice-service] instant-call request failed: %s", type(exc).__name__)
                return VoiceServiceResult(False, 0, {}, "Voice service unavailable")
            await asyncio.sleep(0.1 * (attempt + 1))
    return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


async def sync_training_concept(payload: Dict[str, Any], org_id: Optional[str] = None) -> VoiceServiceResult:
    """Synchronizes an organization's Training Room concept with the Voice Platform."""
    if not _configured():
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                f"{settings.VOICE_API_URL}/service/training-concept",
                json=payload,
                headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] sync-training-concept failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


_detail_cache: Dict[str, tuple[float, VoiceServiceResult]] = {}


def get_call(
    voice_call_id: str, after_seq: Optional[int] = None, org_id: Optional[str] = None
) -> VoiceServiceResult:
    """Read a call detail, caching complete-detail reads for one second.

    org_id must be the call's own organization: the platform only shows a call
    to the tenant linked to that organization.
    """
    if not _configured():
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")
    cache_key = f"{org_id or ''}:{voice_call_id}:{after_seq if after_seq is not None else ''}"
    cached = _detail_cache.get(cache_key)
    now = time.monotonic()
    if cached and now - cached[0] < 1.0:
        return cached[1]
    params = {"after_seq": str(after_seq)} if after_seq is not None else None
    for attempt in range(3):
        try:
            with httpx.Client(timeout=settings.VOICE_TIMEOUT_SECONDS) as client:
                response = client.get(
                    f"{settings.VOICE_API_URL}/service/calls/{voice_call_id}",
                    headers=_headers(org_id=org_id),
                    params=params,
                )
            result = _result(response)
            _detail_cache[cache_key] = (time.monotonic(), result)
            return result
        except httpx.RequestError as exc:
            if attempt == 2:
                logger.warning("[voice-service] call-detail request failed: %s", type(exc).__name__)
                return VoiceServiceResult(False, 0, {}, "Voice service unavailable")
            time.sleep(0.1 * (attempt + 1))
    return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


def get_recording(
    voice_call_id: str, range_header: Optional[str], org_id: Optional[str] = None
) -> tuple[VoiceServiceResult, bytes, Dict[str, str]]:
    """Fetch a recording for a CRM-owned call (org_id: the call's organization) and preserve safe Range headers."""
    if not _configured():
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable"), b"", {}
    for attempt in range(3):
        try:
            with httpx.Client(timeout=settings.VOICE_TIMEOUT_SECONDS) as client:
                response = client.get(
                    f"{settings.VOICE_API_URL}/service/calls/{voice_call_id}/recording",
                    headers=_headers(range_header, org_id=org_id),
                )
            result = _result(response)
            forwarded = {
                key: value
                for key, value in response.headers.items()
                if key.lower() in {"content-type", "content-length", "content-range", "accept-ranges"}
            }
            return result, response.content, forwarded
        except httpx.RequestError as exc:
            if attempt == 2:
                logger.warning("[voice-service] recording request failed: %s", type(exc).__name__)
                return VoiceServiceResult(False, 0, {}, "Voice service unavailable"), b"", {}
            time.sleep(0.1 * (attempt + 1))
    return VoiceServiceResult(False, 0, {}, "Voice service unavailable"), b"", {}


def purge_calls(crm_call_ids: list, org_id: Optional[str] = None) -> VoiceServiceResult:
    """Delete voice-platform calls that belong to these CRM call ids. Missing rows are a no-op."""
    if not _configured() or not crm_call_ids:
        return VoiceServiceResult(True, 200, {"deleted": 0})
    try:
        with httpx.Client(timeout=settings.VOICE_TIMEOUT_SECONDS) as client:
            response = client.post(
                f"{settings.VOICE_API_URL}/service/calls/purge",
                json={"crm_call_ids": [str(item) for item in crm_call_ids if item][:5000]},
                headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] purge-calls request failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


def clear_inbound_training(phone: str, org_id: Optional[str] = None) -> VoiceServiceResult:
    """Remove the Training Room copy stored on an inbound number."""
    if not _configured() or not (phone or "").strip():
        return VoiceServiceResult(True, 200, {"updated": 0})
    try:
        with httpx.Client(timeout=settings.VOICE_TIMEOUT_SECONDS) as client:
            response = client.post(
                f"{settings.VOICE_API_URL}/service/inbound-training/clear",
                json={"phone": phone},
                headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] clear-inbound-training failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


def sync_inbound_training(
    phone: str,
    *,
    concept: Optional[str] = None,
    welcome_message: Optional[str] = None,
    agent_name: Optional[str] = None,
    crm_project_id: Optional[str] = None,
    training_spec: Optional[Dict[str, Any]] = None,
    org_id: Optional[str] = None,
) -> VoiceServiceResult:
    """Store this project's Training Room on the DID so the next inbound call speaks it."""
    if not _configured() or not (phone or "").strip():
        return VoiceServiceResult(True, 200, {"updated": 0})
    body: Dict[str, Any] = {
        "phone": phone,
        "concept": (concept or "")[:32000] or None,
        "welcome_message": (welcome_message or "")[:2000] or None,
        "agent_name": (agent_name or "")[:255] or None,
    }
    if crm_project_id:
        body["crm_project_id"] = crm_project_id
    if training_spec:
        body["training_spec"] = training_spec
    try:
        with httpx.Client(timeout=settings.VOICE_TIMEOUT_SECONDS) as client:
            response = client.post(
                f"{settings.VOICE_API_URL}/service/inbound-training",
                json=body,
                headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] inbound-training request failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


def blocked_message(reason: Optional[str]) -> str:
    return BLOCKED_MESSAGES.get(reason or "", "Voice service unavailable")


async def generate_profile_draft(payload: Dict[str, Any], org_id: Optional[str] = None) -> VoiceServiceResult:
    """Requests a Telugu knowledge pack draft from the Voice Platform service API."""
    if not _configured():
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{settings.VOICE_API_URL}/service/profile-drafts",
                json=payload,
                headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] profile-draft request failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


async def publish_business_profile(payload: Dict[str, Any], org_id: Optional[str] = None) -> VoiceServiceResult:
    """Pushes an approved business profile version to the Voice Platform service API with retry."""
    if not _configured():
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")
    # Retries for network/5xx errors
    retries = [0.2, 1.0, 2.0]
    for attempt, delay in enumerate(retries):
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    f"{settings.VOICE_API_URL}/service/business-profiles",
                    json=payload,
                    headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
                )
            result = _result(response)
            if response.status_code in {200, 201, 409, 422}:
                return result
            # Transient 5xx
            if attempt < len(retries) - 1:
                await asyncio.sleep(delay)
                continue
            return result
        except httpx.RequestError as exc:
            if attempt < len(retries) - 1:
                await asyncio.sleep(delay)
                continue
            logger.warning("[voice-service] publish-profile request failed: %s", type(exc).__name__)
            return VoiceServiceResult(False, 0, {}, "Voice service unavailable")
    return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


async def get_active_business_profile(org_id: Optional[str] = None) -> VoiceServiceResult:
    """Reads the active business profile version and projects from the Voice Platform."""
    if not _configured():
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{settings.VOICE_API_URL}/service/business-profiles/active",
                headers=_headers(org_id=org_id),
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] active-profile request failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


async def dispatch_lead(payload: Dict[str, Any], org_id: Optional[str] = None) -> VoiceServiceResult:
    """Dispatches a new lead to the Voice Platform service API for auto-calling."""
    if not _configured():
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{settings.VOICE_API_URL}/service/leads",
                json=payload,
                headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] dispatch-lead request failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


async def sync_dnc(phone: str, action: str, reason: str, org_id: Optional[str] = None) -> VoiceServiceResult:
    """Synchronizes DNC additions/removals with the Voice Platform service API."""
    if not _configured():
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{settings.VOICE_API_URL}/service/dnc",
                json={"phone": phone, "action": action, "reason": reason},
                headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] sync-dnc request failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


def upsert_phone_number(
    phone: str,
    *,
    label: Optional[str] = None,
    inbound_enabled: bool = True,
    outbound_enabled: bool = True,
    org_id: Optional[str] = None,
) -> VoiceServiceResult:
    """Ensure a project/organization phone number is registered in voice DB phone_numbers."""
    if not _configured() or not (phone or "").strip():
        return VoiceServiceResult(True, 200, {"skipped": True})
    try:
        with httpx.Client(timeout=settings.VOICE_TIMEOUT_SECONDS) as client:
            response = client.post(
                f"{settings.VOICE_API_URL}/service/phone-numbers/upsert",
                json={
                    "phone": phone.strip(),
                    "label": (label or "")[:255] or None,
                    "inbound_enabled": inbound_enabled,
                    "outbound_enabled": outbound_enabled,
                },
                headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] phone-numbers/upsert failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 0, {}, "Voice service unavailable")


def list_vobiz_inventory(
    *,
    country: str = "IN",
    search: str = "",
    page: int = 1,
    per_page: int = 25,
    org_id: Optional[str] = None,
) -> VoiceServiceResult:
    """List purchasable Vobiz phone numbers from the voice platform."""
    if not _configured():
        return VoiceServiceResult(False, 503, {}, "Voice service is not configured in CRM backend.")
    try:
        params = {"country": country or "IN", "page": page, "per_page": per_page}
        if (search or "").strip():
            params["search"] = search.strip()
        with httpx.Client(timeout=max(12.0, float(settings.VOICE_TIMEOUT_SECONDS))) as client:
            response = client.get(
                f"{settings.VOICE_API_URL}/service/vobiz/inventory",
                params=params,
                headers=_headers(org_id=org_id),
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] vobiz/inventory failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 503, {}, "Voice service unavailable")


def list_vobiz_owned(
    *,
    search: str = "",
    page: int = 1,
    per_page: int = 50,
    org_id: Optional[str] = None,
) -> VoiceServiceResult:
    """List Vobiz numbers already owned on the workspace Vobiz account."""
    if not _configured():
        return VoiceServiceResult(False, 503, {}, "Voice service is not configured in CRM backend.")
    try:
        params: Dict[str, Any] = {"page": page, "per_page": per_page}
        if (search or "").strip():
            params["search"] = search.strip()
        with httpx.Client(timeout=max(12.0, float(settings.VOICE_TIMEOUT_SECONDS))) as client:
            response = client.get(
                f"{settings.VOICE_API_URL}/service/vobiz/owned",
                params=params,
                headers=_headers(org_id=org_id),
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] vobiz/owned failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 503, {}, "Voice service unavailable")


def purchase_vobiz_number(
    e164: str,
    *,
    currency: str = "INR",
    label: Optional[str] = None,
    org_id: Optional[str] = None,
) -> VoiceServiceResult:
    """Purchase a Vobiz inventory number for this tenant/project."""
    if not _configured():
        return VoiceServiceResult(False, 503, {}, "Voice service is not configured in CRM backend.")
    try:
        with httpx.Client(timeout=max(15.0, float(settings.VOICE_TIMEOUT_SECONDS))) as client:
            response = client.post(
                f"{settings.VOICE_API_URL}/service/vobiz/purchase",
                json={
                    "e164": e164.strip(),
                    "currency": (currency or "INR").upper(),
                    "label": (label or "")[:255] or None,
                    "attach_application": True,
                },
                headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] vobiz/purchase failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 503, {}, "Voice service unavailable")


def assign_vobiz_trunk(
    e164: str,
    *,
    trunk_group_id: Optional[str] = None,
    org_id: Optional[str] = None,
) -> VoiceServiceResult:
    """Assign a Vobiz DID to a SIP trunk via /Account/{auth_id}/numbers/{number}/assign."""
    if not _configured():
        return VoiceServiceResult(False, 503, {}, "Voice service is not configured in CRM backend.")
    try:
        with httpx.Client(timeout=max(10.0, float(settings.VOICE_TIMEOUT_SECONDS))) as client:
            response = client.post(
                f"{settings.VOICE_API_URL}/service/vobiz/numbers/assign-trunk",
                json={"e164": e164.strip(), "trunk_group_id": (trunk_group_id or "").strip() or None},
                headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] vobiz/assign-trunk failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 503, {}, "Voice service unavailable")


def assign_vobiz_subaccount(
    e164: str,
    *,
    sub_account_id: str,
    org_id: Optional[str] = None,
) -> VoiceServiceResult:
    """Assign a Vobiz DID to a customer sub-account."""
    if not _configured():
        return VoiceServiceResult(False, 503, {}, "Voice service is not configured in CRM backend.")
    try:
        with httpx.Client(timeout=max(10.0, float(settings.VOICE_TIMEOUT_SECONDS))) as client:
            response = client.post(
                f"{settings.VOICE_API_URL}/service/vobiz/numbers/assign-subaccount",
                json={"e164": e164.strip(), "sub_account_id": sub_account_id.strip()},
                headers={**_headers(org_id=org_id), "Content-Type": "application/json"},
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] vobiz/assign-subaccount failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 503, {}, "Voice service unavailable")


def release_vobiz_number(
    e164: str,
    *,
    org_id: Optional[str] = None,
) -> VoiceServiceResult:
    """Release an owned Vobiz phone number from Vobiz and voice DB."""
    if not _configured():
        return VoiceServiceResult(False, 503, {}, "Voice service is not configured in CRM backend.")
    try:
        from urllib.parse import quote

        encoded = quote(e164.strip(), safe="")
        with httpx.Client(timeout=max(12.0, float(settings.VOICE_TIMEOUT_SECONDS))) as client:
            response = client.delete(
                f"{settings.VOICE_API_URL}/service/vobiz/numbers/{encoded}",
                headers=_headers(org_id=org_id),
            )
        return _result(response)
    except httpx.RequestError as exc:
        logger.warning("[voice-service] vobiz/release failed: %s", type(exc).__name__)
        return VoiceServiceResult(False, 503, {}, "Voice service unavailable")




import os
import logging
from typing import Dict, Any, Optional
import httpx
from app.core.config import settings

logger = logging.getLogger(__name__)

class PlivoService:
    def __init__(self):
        self.auth_id = settings.PLIVO_AUTH_ID
        self.auth_token = settings.PLIVO_AUTH_TOKEN
        self.caller_id = settings.PLIVO_PHONE_NUMBER
        self.base_url = "https://api.plivo.com/v1/Account"

    def is_configured(self) -> bool:
        return bool(self.auth_id and self.auth_token and len(self.auth_id) > 5)

    async def initiate_outbound_call(
        self,
        to_phone: str,
        answer_url: str,
        caller_name: Optional[str] = "Telugu Voice AI",
        extra_headers: Optional[Dict[str, str]] = None
    ) -> Dict[str, Any]:
        """
        Initiates an outbound phone call via Plivo API.
        If credentials are not configured, runs in simulated mode with realistic call UUID.
        """
        clean_phone = to_phone.strip()
        if not clean_phone.startswith("+") and len(clean_phone) == 10:
            clean_phone = f"+91{clean_phone}"

        if not self.is_configured():
            masked_phone = f"***{clean_phone[-4:]}" if len(clean_phone) >= 4 else "****"
            logger.info(f"[Plivo Simulator] Dispatching simulated call to {masked_phone}")
            return {
                "success": True,
                "mode": "simulated",
                "call_uuid": f"plivo_sim_{int(os.urandom(4).hex(), 16)}",
                "message": "Call initiated in simulated carrier mode",
                "to": clean_phone,
                "from": self.caller_id,
                "status": "queued"
            }

        try:
            url = f"{self.base_url}/{self.auth_id}/Call/"
            payload = {
                "from": self.caller_id,
                "to": clean_phone,
                "answer_url": answer_url,
                "answer_method": "POST",
                "hangup_url": f"{answer_url.replace('answer', 'hangup')}",
                "hangup_method": "POST"
            }

            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(
                    url,
                    json=payload,
                    auth=(self.auth_id, self.auth_token)
                )
                data = res.json()
                if res.status_code in (200, 201, 202):
                    return {
                        "success": True,
                        "mode": "live_plivo",
                        "call_uuid": data.get("request_uuid") or data.get("call_uuid"),
                        "message": data.get("message", "Call placed successfully"),
                        "to": clean_phone,
                        "from": self.caller_id,
                        "status": "in-progress"
                    }
                else:
                    return {
                        "success": False,
                        "mode": "live_plivo",
                        "error": data.get("error") or data.get("message") or f"Plivo Error {res.status_code}"
                    }
        except Exception as e:
            logger.error(f"[Plivo] Call initiation error: {e}")
            return {
                "success": False,
                "mode": "live_plivo",
                "error": str(e)
            }

    def test_connection(self) -> Dict[str, Any]:
        """Tests Plivo credentials against Plivo Account API"""
        if not self.is_configured():
            return {
                "connected": False,
                "status": "Standby / Simulated Mode",
                "message": "Plivo Auth ID and Token are not set. Telephony runs in realistic simulation mode.",
                "configured": False
            }
        try:
            url = f"{self.base_url}/{self.auth_id}/"
            with httpx.Client(timeout=5.0) as client:
                res = client.get(url, auth=(self.auth_id, self.auth_token))
                if res.status_code == 200:
                    data = res.json()
                    return {
                        "connected": True,
                        "status": "Active & Connected",
                        "account_name": data.get("name"),
                        "cash_credits": data.get("cash_credits"),
                        "configured": True
                    }
                else:
                    return {
                        "connected": False,
                        "status": "Authentication Failed",
                        "message": f"Plivo returned status {res.status_code}",
                        "configured": True
                    }
        except Exception as e:
            return {
                "connected": False,
                "status": "Connection Error",
                "message": str(e),
                "configured": True
            }

plivo_service = PlivoService()

import asyncio
import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.services.auth_service import decode_access_token

logger = logging.getLogger(__name__)

router = APIRouter()


def _default_call_state() -> Dict[str, Any]:
    return {
        "is_active": False,
        "call_code": None,
        "lead_name": None,
        "phone": None,
        "stage": "IDLE",  # IDLE, RINGING, AI_SPEAKING, CUSTOMER_SPEAKING, COMPLETED
        "duration": 0,
        "ai_time": 0,
        "customer_time": 0,
        "messages": [],
        "outcome": None,
    }


def _compute_user_perm_hash(db, user) -> str:
    """Deterministic fingerprint of active user role, permissions, and org/user status."""
    from app.services.team_service import resolve_permissions

    perms = resolve_permissions(db, user)
    payload = {
        "role": (user.role or "").upper(),
        "status": (user.status or "ACTIVE").upper(),
        "client_role_id": user.client_role_id or "",
        "perms": perms,
    }
    encoded = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _resolve_ws_principal(token: Optional[str]) -> Optional[Dict[str, Any]]:
    """Validate JWT, active User/AdminUser/Organization status, token_version, and session status."""
    if not token:
        return None
    try:
        payload = decode_access_token(token)
    except Exception:
        return None

    sub = payload.get("sub")
    token_type = payload.get("type")
    if not sub or token_type not in ("access", "admin_access"):
        return None

    try:
        from app.core.database import SessionLocal
        from app.models.models import AdminUser, Organization, User, UserSession

        db = SessionLocal()
        try:
            sid = payload.get("sid")
            if sid:
                sess = db.query(UserSession).filter(UserSession.id == sid).first()
                if not sess or sess.revoked_at is not None:
                    return None
                exp = sess.expires_at
                if exp is not None:
                    if exp.tzinfo is None:
                        exp = exp.replace(tzinfo=timezone.utc)
                    if exp <= datetime.now(timezone.utc):
                        return None

            token_tv = payload.get("tv")

            if token_type == "admin_access":
                admin = db.query(AdminUser).filter(AdminUser.id == sub).first()
                if not admin or (admin.status or "").upper() != "ACTIVE":
                    return None
                current_tv = int(getattr(admin, "token_version", 1) or 1)
                if token_tv is not None and int(token_tv) != current_tv:
                    return None
                return {
                    "subject_type": "ADMIN",
                    "subject_id": admin.id,
                    "is_admin": True,
                    "organization_id": None,
                    "token_version": current_tv,
                    "session_id": sid,
                    "perm_hash": "ADMIN",
                }

            user = db.query(User).filter(User.id == sub).first()
            if not user or (user.status or "ACTIVE").upper() != "ACTIVE":
                return None
            current_tv = int(getattr(user, "token_version", 1) or 1)
            if token_tv is not None and int(token_tv) != current_tv:
                return None

            org = db.query(Organization).filter(Organization.id == user.organization_id).first()
            if org is not None and (org.status or "ACTIVE").upper() != "ACTIVE":
                return None

            return {
                "subject_type": "USER",
                "subject_id": user.id,
                "is_admin": False,
                "organization_id": user.organization_id,
                "token_version": current_tv,
                "session_id": sid,
                "perm_hash": _compute_user_perm_hash(db, user),
            }
        finally:
            db.close()
    except Exception:
        return None


def _is_connection_still_authorized(meta: Dict[str, Any]) -> bool:
    """Re-verify DB status, session revocation, token_version, and permission fingerprint."""
    try:
        from app.core.database import SessionLocal
        from app.models.models import AdminUser, Organization, User, UserSession

        db = SessionLocal()
        try:
            sid = meta.get("session_id")
            if sid:
                sess = db.query(UserSession).filter(UserSession.id == sid).first()
                if not sess or sess.revoked_at is not None:
                    return False

            if meta.get("is_admin"):
                admin = db.query(AdminUser).filter(AdminUser.id == meta.get("subject_id")).first()
                if not admin or (admin.status or "").upper() != "ACTIVE":
                    return False
                if int(getattr(admin, "token_version", 1) or 1) != int(meta.get("token_version", 1)):
                    return False
                return True

            user = db.query(User).filter(User.id == meta.get("subject_id")).first()
            if not user or (user.status or "ACTIVE").upper() != "ACTIVE":
                return False
            if int(getattr(user, "token_version", 1) or 1) != int(meta.get("token_version", 1)):
                return False
            org = db.query(Organization).filter(Organization.id == user.organization_id).first()
            if org is not None and (org.status or "ACTIVE").upper() != "ACTIVE":
                return False
            if _compute_user_perm_hash(db, user) != meta.get("perm_hash"):
                return False
            return True
        finally:
            db.close()
    except Exception:
        return False


class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[WebSocket, Dict[str, Any]] = {}
        self.live_call_tasks: Dict[str, asyncio.Task] = {}
        self.call_states: Dict[str, Dict[str, Any]] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    @property
    def current_call_state(self) -> Dict[str, Any]:
        return _default_call_state()

    def get_org_state(self, scope_key: str) -> Dict[str, Any]:
        if scope_key not in self.call_states:
            self.call_states[scope_key] = _default_call_state()
        return self.call_states[scope_key]

    async def connect(self, websocket: WebSocket, principal: Dict[str, Any]):
        self._loop = asyncio.get_running_loop()
        await websocket.accept()
        self.active_connections[websocket] = principal
        scope_key = principal.get("organization_id") or "admin"
        await websocket.send_json({
            "type": "INITIAL_STATE",
            "data": self.get_org_state(scope_key),
        })

    def disconnect(self, websocket: WebSocket):
        self.active_connections.pop(websocket, None)

    async def _close_revoked(self, websocket: WebSocket, reason: str = "Session or permission revoked"):
        self.active_connections.pop(websocket, None)
        try:
            await websocket.close(code=1008, reason=reason[:120])
        except Exception:
            pass

    async def close_matching(
        self,
        *,
        subject_id: Optional[str] = None,
        organization_id: Optional[str] = None,
        reason: str = "Session or permissions updated",
    ) -> int:
        closed = 0
        for ws, meta in list(self.active_connections.items()):
            match_subject = subject_id and meta.get("subject_id") == subject_id
            match_org = organization_id and meta.get("organization_id") == organization_id
            if match_subject or match_org or (not subject_id and not organization_id and not _is_connection_still_authorized(meta)):
                await self._close_revoked(ws, reason=reason)
                closed += 1
        return closed

    async def broadcast(self, message: dict, organization_id: Optional[str] = None):
        target_org = organization_id if organization_id is not None else message.get("organization_id")
        for connection, meta in list(self.active_connections.items()):
            if not meta.get("is_admin"):
                if not target_org or meta.get("organization_id") != target_org:
                    continue
            if not _is_connection_still_authorized(meta):
                await self._close_revoked(connection)
                continue
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.error(f"Error broadcasting: {e}")
                self.active_connections.pop(connection, None)


manager = ConnectionManager()


def notify_ws_revocation(
    *,
    subject_id: Optional[str] = None,
    organization_id: Optional[str] = None,
    reason: str = "Session or permissions updated",
) -> None:
    """Close affected active WebSocket connections immediately if an event loop is running."""
    if not manager.active_connections:
        return
    coro = manager.close_matching(
        subject_id=subject_id,
        organization_id=organization_id,
        reason=reason,
    )
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        target_loop = getattr(manager, "_loop", None)
        if target_loop is not None and target_loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, target_loop)
        else:
            coro.close()


@router.websocket("/ws/live-calls")
async def websocket_endpoint(websocket: WebSocket, token: Optional[str] = Query(None)):
    principal = _resolve_ws_principal(token)
    if not principal:
        await websocket.close(code=1008)  # policy violation: not authenticated / inactive
        return
    await manager.connect(websocket, principal)
    scope_key = principal.get("organization_id") or "admin"
    try:
        while True:
            data = await websocket.receive_text()
            meta = manager.active_connections.get(websocket)
            if not meta or not _is_connection_still_authorized(meta):
                await manager._close_revoked(websocket)
                return

            payload = json.loads(data)
            action = payload.get("action")

            if action == "START_SIMULATED_CALL":
                await start_simulation(
                    payload.get("lead_name", "Ravi Kumar"),
                    payload.get("phone", "+91 98480 11223"),
                    payload.get("scenario", "website_inquiry"),
                    organization_id=scope_key,
                )
            elif action == "END_SIMULATED_CALL":
                await end_live_call(organization_id=scope_key)
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        manager.disconnect(websocket)


async def start_simulation(lead_name: str, phone: str, scenario: str, organization_id: str = "default"):
    prev = manager.live_call_tasks.get(organization_id)
    if prev and not prev.done():
        prev.cancel()
    manager.live_call_tasks[organization_id] = asyncio.create_task(
        run_call_simulation(lead_name, phone, scenario, organization_id=organization_id)
    )


async def end_live_call(organization_id: str = "default"):
    state = manager.get_org_state(organization_id)
    if not state["is_active"]:
        return
    state["stage"] = "COMPLETED"
    state["is_active"] = False
    await manager.broadcast({
        "type": "CALL_ENDED",
        "organization_id": organization_id,
        "stage": "COMPLETED",
        "data": {
            "outcome": "APPOINTMENT_BOOKED",
            "duration": state["duration"],
            "ai_completed": True,
        },
    }, organization_id=organization_id)


async def run_call_simulation(lead_name: str, phone: str, scenario: str, organization_id: str = "default"):
    state = {
        "is_active": True,
        "organization_id": organization_id,
        "call_code": f"CALL-LIVE-{hash(lead_name) % 9000 + 1000}",
        "lead_name": lead_name,
        "phone": phone,
        "stage": "RINGING",
        "duration": 0,
        "ai_time": 0,
        "customer_time": 0,
        "messages": [],
        "outcome": None,
    }
    manager.call_states[organization_id] = state

    await manager.broadcast({
        "type": "CALL_STARTED",
        "organization_id": organization_id,
        "stage": "RINGING",
        "data": state,
    }, organization_id=organization_id)

    await asyncio.sleep(2.0)
    state["stage"] = "AI_SPEAKING"

    dialogue_script = [
        {
            "speaker": "AI",
            "text": f"నమస్కారం {lead_name} గారు, Agent వాయిస్ AI నుండి కాల్ చేస్తున్నాము. మీరు మా సేవల వివరాలు అడిగారు.",
            "translation_en": f"Hello {lead_name} garu, calling from Agent Voice AI. You requested information about our services.",
            "duration": 4,
        },
        {
            "speaker": "CUSTOMER",
            "text": "అవును, మా వ్యాపారానికి తెలుగులో మాట్లాడే వాయిస్ AI ఏజెంట్ కావాలి. వివరాలు చెప్పండి.",
            "translation_en": "Yes, we need a Telugu speaking Voice AI agent for our business. Please explain details.",
            "duration": 4,
        },
        {
            "speaker": "AI",
            "text": f"ఖచ్చితంగా {lead_name} గారు. మా AI ఏజెంట్ సహజమైన తెలుగులో కస్టమర్లతో మాట్లాడి, వివరాలు తెలుసుకుని, అపాయింట్‌మెంట్‌లు షెడ్యూల్ చేస్తుంది. మీ బడ్జెట్ ఎంత?",
            "translation_en": "Certainly! Our AI speaks fluent Telugu, qualifies leads, and schedules appointments automatically. What is your estimated monthly budget?",
            "duration": 5,
        },
        {
            "speaker": "CUSTOMER",
            "text": "నెలకు సుమారు యాభై వేల వరకు బడ్జెట్ ఉంది. రేపు లైవ్ డెమో మీటింగ్ చూపించగలరా?",
            "translation_en": "Around fifty thousand per month. Can you demonstrate a live demo meeting tomorrow?",
            "duration": 4,
        },
        {
            "speaker": "AI",
            "text": f"తప్పకుండా {lead_name} గారు! రేపు ఉదయం 11:30 గంటలకు మీతో లైవ్ డెమో అపాయింట్‌మెంట్ కన్ఫర్మ్ చేసాము. వాట్సాప్‌లో మీటింగ్ లింక్ పంపాము. ధన్యవాదాలు!",
            "translation_en": f"Certainly {lead_name} garu! Live demo appointment confirmed for tomorrow at 11:30 AM. Meeting link sent via WhatsApp. Thank you!",
            "duration": 5,
        },
    ]

    for turn in dialogue_script:
        if not state["is_active"]:
            break

        speaker = turn["speaker"]
        state["stage"] = "AI_SPEAKING" if speaker == "AI" else "CUSTOMER_SPEAKING"

        msg = {
            "speaker": speaker,
            "text": turn["text"],
            "translation_en": turn["translation_en"],
            "timestamp": state["duration"],
        }
        state["messages"].append(msg)

        await manager.broadcast({
            "type": "SPEECH_SEGMENT",
            "organization_id": organization_id,
            "stage": state["stage"],
            "message": msg,
            "call_state": state,
        }, organization_id=organization_id)

        for _ in range(turn["duration"]):
            if not state["is_active"]:
                break
            await asyncio.sleep(1.0)
            state["duration"] += 1
            if speaker == "AI":
                state["ai_time"] += 1
            elif speaker == "CUSTOMER":
                state["customer_time"] += 1

            await manager.broadcast({
                "type": "TICK",
                "organization_id": organization_id,
                "duration": state["duration"],
                "ai_time": state["ai_time"],
                "customer_time": state["customer_time"],
            }, organization_id=organization_id)

    if state["is_active"]:
        state["stage"] = "COMPLETED"
        state["is_active"] = False
        await manager.broadcast({
            "type": "CALL_COMPLETED_SUCCESS",
            "organization_id": organization_id,
            "stage": "COMPLETED",
            "outcome": "APPOINTMENT_BOOKED",
            "data": state,
        }, organization_id=organization_id)

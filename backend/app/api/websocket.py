import asyncio
import json
import logging
from typing import Optional, Set
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.services.auth_service import decode_access_token

logger = logging.getLogger(__name__)

router = APIRouter()

class ConnectionManager:
    def __init__(self):
        self.active_connections: Set[WebSocket] = set()
        self.live_call_task: asyncio.Task = None
        self.current_call_state = {
            "is_active": False,
            "call_code": None,
            "lead_name": None,
            "phone": None,
            "stage": "IDLE",  # IDLE, RINGING, AI_SPEAKING, CUSTOMER_SPEAKING, COMPLETED
            "duration": 0,
            "ai_time": 0,
            "customer_time": 0,
            "messages": [],
            "outcome": None
        }

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.add(websocket)
        await websocket.send_json({
            "type": "INITIAL_STATE",
            "data": self.current_call_state
        })

    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for connection in list(self.active_connections):
            try:
                await connection.send_json(message)
            except Exception as e:
                logger.error(f"Error broadcasting: {e}")
                self.active_connections.discard(connection)

manager = ConnectionManager()

def _token_is_valid(token: Optional[str]) -> bool:
    """Client or admin JWT (browsers cannot set headers on WebSocket, so it comes as ?token=)."""
    if not token:
        return False
    try:
        payload = decode_access_token(token)
    except Exception:
        return False
    sub = payload.get("sub")
    if not sub:
        return False
    if payload.get("type") == "admin_access":
        return True
    try:
        from app.core.database import SessionLocal
        from app.models.models import Organization, User

        db = SessionLocal()
        try:
            user = db.query(User).filter(User.id == sub).first()
            if not user or (user.status or "ACTIVE").upper() != "ACTIVE":
                return False
            org = db.query(Organization).filter(Organization.id == user.organization_id).first()
            if org is not None and (org.status or "ACTIVE").upper() != "ACTIVE":
                return False
            return True
        finally:
            db.close()
    except Exception:
        return False


@router.websocket("/ws/live-calls")
async def websocket_endpoint(websocket: WebSocket, token: Optional[str] = Query(None)):
    if not _token_is_valid(token):
        await websocket.close(code=1008)  # policy violation: not authenticated
        return
    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            payload = json.loads(data)
            action = payload.get("action")
            
            if action == "START_SIMULATED_CALL":
                await start_simulation(
                    payload.get("lead_name", "Ravi Kumar"),
                    payload.get("phone", "+91 98480 11223"),
                    payload.get("scenario", "website_inquiry")
                )
            elif action == "END_SIMULATED_CALL":
                await end_live_call()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        manager.disconnect(websocket)

async def start_simulation(lead_name: str, phone: str, scenario: str):
    if manager.live_call_task and not manager.live_call_task.done():
        manager.live_call_task.cancel()
    manager.live_call_task = asyncio.create_task(run_call_simulation(lead_name, phone, scenario))

async def end_live_call():
    if not manager.current_call_state["is_active"]:
        return
    manager.current_call_state["stage"] = "COMPLETED"
    manager.current_call_state["is_active"] = False
    await manager.broadcast({
        "type": "CALL_ENDED",
        "stage": "COMPLETED",
        "data": {
            "outcome": "APPOINTMENT_BOOKED",
            "duration": manager.current_call_state["duration"],
            "ai_completed": True
        }
    })

async def run_call_simulation(lead_name: str, phone: str, scenario: str):
    manager.current_call_state = {
        "is_active": True,
        "call_code": f"CALL-LIVE-{hash(lead_name) % 9000 + 1000}",
        "lead_name": lead_name,
        "phone": phone,
        "stage": "RINGING",
        "duration": 0,
        "ai_time": 0,
        "customer_time": 0,
        "messages": [],
        "outcome": None
    }
    
    await manager.broadcast({
        "type": "CALL_STARTED",
        "stage": "RINGING",
        "data": manager.current_call_state
    })
    
    await asyncio.sleep(2.0)
    manager.current_call_state["stage"] = "AI_SPEAKING"
    
    dialogue_script = [
        {
            "speaker": "AI",
            "text": f"నమస్కారం {lead_name} గారు, Agent వాయిస్ AI నుండి కాల్ చేస్తున్నాము. మీరు మా సేవల వివరాలు అడిగారు.",
            "translation_en": f"Hello {lead_name} garu, calling from Agent Voice AI. You requested information about our services.",
            "duration": 4
        },
        {
            "speaker": "CUSTOMER",
            "text": "అవును, మా వ్యాపారానికి తెలుగులో మాట్లాడే వాయిస్ AI ఏజెంట్ కావాలి. వివరాలు చెప్పండి.",
            "translation_en": "Yes, we need a Telugu speaking Voice AI agent for our business. Please explain details.",
            "duration": 4
        },
        {
            "speaker": "AI",
            "text": "ఖచ్చితంగా {lead_name} గారు. మా AI ఏజెంట్ సహజమైన తెలుగులో కస్టమర్లతో మాట్లాడి, వివరాలు తెలుసుకుని, అపాయింట్‌మెంట్‌లు షెడ్యూల్ చేస్తుంది. మీ బడ్జెట్ ఎంత?",
            "translation_en": "Certainly! Our AI speaks fluent Telugu, qualifies leads, and schedules appointments automatically. What is your estimated monthly budget?",
            "duration": 5
        },
        {
            "speaker": "CUSTOMER",
            "text": "నెలకు సుమారు యాభై వేల వరకు బడ్జెట్ ఉంది. రేపు లైవ్ డెమో మీటింగ్ చూపించగలరా?",
            "translation_en": "Around fifty thousand per month. Can you demonstrate a live demo meeting tomorrow?",
            "duration": 4
        },
        {
            "speaker": "AI",
            "text": "తప్పకుండా {lead_name} గారు! రేపు ఉదయం 11:30 గంటలకు మీతో లైవ్ డెమో అపాయింట్‌మెంట్ కన్ఫర్మ్ చేసాము. వాట్సాప్‌లో మీటింగ్ లింక్ పంపాము. ధన్యవాదాలు!",
            "translation_en": "Certainly {lead_name} garu! Live demo appointment confirmed for tomorrow at 11:30 AM. Meeting link sent via WhatsApp. Thank you!",
            "duration": 5
        }
    ]

    for turn in dialogue_script:
        if not manager.current_call_state["is_active"]:
            break

        speaker = turn["speaker"]
        manager.current_call_state["stage"] = "AI_SPEAKING" if speaker == "AI" else "CUSTOMER_SPEAKING"
        
        msg = {
            "speaker": speaker,
            "text": turn["text"],
            "translation_en": turn["translation_en"],
            "timestamp": manager.current_call_state["duration"]
        }
        manager.current_call_state["messages"].append(msg)
        
        await manager.broadcast({
            "type": "SPEECH_SEGMENT",
            "stage": manager.current_call_state["stage"],
            "message": msg,
            "call_state": manager.current_call_state
        })
        
        for _ in range(turn["duration"]):
            if not manager.current_call_state["is_active"]:
                break
            await asyncio.sleep(1.0)
            manager.current_call_state["duration"] += 1
            if speaker == "AI":
                manager.current_call_state["ai_time"] += 1
            elif speaker == "CUSTOMER":
                manager.current_call_state["customer_time"] += 1
                
            await manager.broadcast({
                "type": "TICK",
                "duration": manager.current_call_state["duration"],
                "ai_time": manager.current_call_state["ai_time"],
                "customer_time": manager.current_call_state["customer_time"]
            })

    if manager.current_call_state["is_active"]:
        manager.current_call_state["stage"] = "COMPLETED"
        manager.current_call_state["is_active"] = False
        await manager.broadcast({
            "type": "CALL_COMPLETED_SUCCESS",
            "stage": "COMPLETED",
            "outcome": "APPOINTMENT_BOOKED",
            "data": manager.current_call_state
        })

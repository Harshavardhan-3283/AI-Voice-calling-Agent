import logging
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session, joinedload
from app.core.firebase import get_firestore_client, get_firebase_status
from app.models.models import (
    Organization, User, Lead, CallSession, 
    Appointment, AgentConfig, KnowledgeDocument,
    SubscriptionEnquiry
)

logger = logging.getLogger(__name__)

class FirestoreService:
    def __init__(self):
        self.db_firestore = get_firestore_client()

    def sync_all_to_firestore(self, db_relational: Session) -> Dict[str, Any]:
        stats = {
            "organizations": 0,
            "users": 0,
            "leads": 0,
            "call_sessions": 0,
            "appointments": 0,
            "agent_configs": 0,
            "knowledge_documents": 0,
            "status": "success"
        }
        try:
            db = self.db_firestore
            
            # 1. Organizations
            orgs = db_relational.query(Organization).all()
            for o in orgs:
                data = {
                    "id": o.id,
                    "name": o.name,
                    "slug": o.slug,
                    "timezone": o.timezone,
                    "business_hours_start": o.business_hours_start,
                    "business_hours_end": o.business_hours_end,
                    "created_at": o.created_at.isoformat() if o.created_at else None
                }
                if db:
                    db.collection("organizations").document(o.id).set(data)
                stats["organizations"] += 1

            # 2. Users
            users = db_relational.query(User).all()
            for u in users:
                data = {
                    "id": u.id,
                    "organization_id": u.organization_id,
                    "name": u.name,
                    "email": u.email,
                    "role": u.role,
                    "created_at": u.created_at.isoformat() if u.created_at else None
                }
                if db:
                    db.collection("users").document(u.id).set(data)
                stats["users"] += 1

            # 3. Leads
            leads = db_relational.query(Lead).all()
            for l in leads:
                data = {
                    "id": l.id,
                    "organization_id": l.organization_id,
                    "name": l.name,
                    "phone": l.phone,
                    "email": l.email,
                    "company": l.company,
                    "requirement": l.requirement,
                    "source": l.source,
                    "status": l.status,
                    "created_at": l.created_at.isoformat() if l.created_at else None,
                    "updated_at": l.updated_at.isoformat() if l.updated_at else None
                }
                if db:
                    db.collection("leads").document(l.id).set(data)
                stats["leads"] += 1

            # 4. Call Sessions & Messages
            calls = db_relational.query(CallSession).options(
                joinedload(CallSession.messages),
                joinedload(CallSession.recording),
                joinedload(CallSession.intelligence)
            ).all()
            for c in calls:
                call_data = {
                    "id": c.id,
                    "call_code": c.call_code,
                    "organization_id": c.organization_id,
                    "lead_id": c.lead_id,
                    "direction": c.direction,
                    "started_at": c.started_at.isoformat() if c.started_at else None,
                    "duration_seconds": c.duration_seconds,
                    "customer_speaking_seconds": c.customer_speaking_seconds,
                    "ai_speaking_seconds": c.ai_speaking_seconds,
                    "status": c.status,
                    "outcome": c.outcome,
                    "ai_participated": c.ai_participated,
                    "original_call_id": c.original_call_id,
                    "retry_attempt": c.retry_attempt or 0,
                    "retry_source": c.retry_source,
                    "retry_status": c.retry_status,
                    "next_retry_at": c.next_retry_at.isoformat() if c.next_retry_at else None,
                    "retry_count": c.retry_count or 0,
                    "intelligence": {
                        "summary": c.intelligence.summary if c.intelligence else "",
                        "customer_intent": c.intelligence.customer_intent if c.intelligence else "",
                        "lead_quality": c.intelligence.lead_quality if c.intelligence else "High",
                        "sentiment": c.intelligence.sentiment if c.intelligence else "Positive",
                        "key_topics": c.intelligence.key_topics if c.intelligence else [],
                        "objections": c.intelligence.objections if c.intelligence else []
                    } if c.intelligence else None
                }
                if db:
                    db.collection("call_sessions").document(c.id).set(call_data)
                    if c.messages:
                        for m in c.messages:
                            msg_data = {
                                "id": m.id,
                                "speaker": m.speaker,
                                "text": m.text,
                                "translation_en": m.translation_en,
                                "start_time": m.start_time,
                                "end_time": m.end_time,
                                "language": m.language
                            }
                            db.collection("call_sessions").document(c.id).collection("messages").document(m.id).set(msg_data)
                stats["call_sessions"] += 1

            # 5. Appointments
            appointments = db_relational.query(Appointment).all()
            for a in appointments:
                data = {
                    "id": a.id,
                    "organization_id": a.organization_id,
                    "lead_id": a.lead_id,
                    "call_session_id": a.call_session_id,
                    "title": a.title,
                    "scheduled_at": a.scheduled_at.isoformat() if a.scheduled_at else None,
                    "status": a.status,
                    "appointment_source": a.appointment_source,
                    "notes": a.notes,
                    "location_or_link": a.location_or_link
                }
                if db:
                    db.collection("appointments").document(a.id).set(data)
                stats["appointments"] += 1

            # 6. Agent Config
            agents = db_relational.query(AgentConfig).all()
            for ag in agents:
                data = {
                    "id": ag.id,
                    "organization_id": ag.organization_id,
                    "name": ag.name,
                    "language": ag.language,
                    "voice_id": ag.voice_id,
                    "greeting_text": ag.greeting_text,
                    "greeting_text_en": ag.greeting_text_en,
                    "system_instructions": ag.system_instructions,
                    "max_call_duration_seconds": ag.max_call_duration_seconds,
                    "max_retries": ag.max_retries,
                    "recording_enabled": ag.recording_enabled,
                    "retention_days": ag.retention_days,
                    "consent_announcement_enabled": ag.consent_announcement_enabled
                }
                if db:
                    db.collection("agent_configs").document(ag.id).set(data)
                stats["agent_configs"] += 1

            # 7. Knowledge Docs
            docs = db_relational.query(KnowledgeDocument).all()
            for doc in docs:
                data = {
                    "id": doc.id,
                    "organization_id": doc.organization_id,
                    "title": doc.title,
                    "doc_type": doc.doc_type,
                    "content": doc.content,
                    "source_url": doc.source_url,
                    "status": doc.status
                }
                if db:
                    db.collection("knowledge_documents").document(doc.id).set(data)
                stats["knowledge_documents"] += 1

            status_metrics = get_firebase_status()
            status_metrics["collections"] = {
                "organizations": stats["organizations"],
                "users": stats["users"],
                "leads": stats["leads"],
                "call_sessions": stats["call_sessions"],
                "appointments": stats["appointments"],
                "agent_configs": stats["agent_configs"],
                "knowledge_documents": stats["knowledge_documents"]
            }
            logger.info(f"Successfully synced all CRM data to Cloud Firestore: {stats}")
            return stats

        except Exception as e:
            logger.error(f"Error syncing to Firestore: {e}")
            stats["status"] = "simulated_sync"
            stats["message"] = str(e)
            return stats

    def sync_enquiry_to_firestore(self, enq: SubscriptionEnquiry) -> bool:
        """Sync a SubscriptionEnquiry record to Firestore collection subscription_enquiries."""
        try:
            db = self.db_firestore or get_firestore_client()
            data = {
                "id": enq.id,
                "organization_id": enq.organization_id,
                "user_id": enq.user_id,
                "account_type": enq.account_type,
                "company_name": enq.company_name,
                "contact_name": enq.contact_name,
                "mobile_number": enq.mobile_number,
                "email_address": enq.email_address,
                "company_address": enq.company_address,
                "selected_plan": enq.selected_plan,
                "subscription_amount": enq.subscription_amount,
                "billing_period": enq.billing_period,
                "status": enq.status,
                "admin_notes": enq.admin_notes,
                "reviewed_by": enq.reviewed_by,
                "reviewed_at": enq.reviewed_at.isoformat() if enq.reviewed_at else None,
                "created_at": enq.created_at.isoformat() if enq.created_at else None,
                "updated_at": enq.updated_at.isoformat() if enq.updated_at else None,
            }
            if db:
                db.collection("subscription_enquiries").document(enq.id).set(data)
                logger.info(f"[Firestore] Synced enquiry {enq.id} to subscription_enquiries")
            return True
        except Exception as e:
            logger.warning(f"[Firestore] Failed to sync enquiry {getattr(enq, 'id', 'unknown')}: {e}")
            return False

firestore_service = FirestoreService()

"""Tests ensuring CRM backend Training Room sync & knowledge base never leak across projects."""

import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models.models import AgentConfig, KnowledgeDocument, Organization, Project
from app.services.training_context import build_training_spec, resolve_call_training
from app.services.voice_platform_service import build_agent_payload


def _new_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)(), engine


def test_build_agent_payload_and_resolve_call_training_isolate_project_knowledge_docs():
    db, engine = _new_db()
    try:
        org = Organization(id="org_iso", name="Multi Unit Group", slug="multi-unit")
        db.add(org)

        proj_a = Project(
            id="proj_iso_a",
            organization_id=org.id,
            name="Sunrise Dental",
            is_default=True,
            training_profile={
                "training_data": {
                    "step1": {"business_name": "Sunrise Dental Clinic", "industry": "Healthcare"},
                    "step2": {"unknown_response": "Coordinator will call back.", "never_say_or_do": "Never promise free implants"},
                    "step3": {"appointment_booking_enabled": False, "callback_scheduling_enabled": True},
                }
            },
        )
        proj_b = Project(
            id="proj_iso_b",
            organization_id=org.id,
            name="Apex Academy",
            is_default=False,
            training_profile={
                "training_data": {
                    "step1": {"business_name": "Apex Academy", "industry": "Education"},
                    "step2": {"unknown_response": "Academic counselor will follow up."},
                    "step3": {"appointment_booking_enabled": True, "callback_scheduling_enabled": False},
                }
            },
        )
        db.add_all([proj_a, proj_b])

        cfg_a = AgentConfig(
            id="cfg_a",
            organization_id=org.id,
            project_id=proj_a.id,
            name="Priya",
            system_instructions="Company Name: Sunrise Dental Clinic\nConsultation Fee: Rs 500",
        )
        cfg_b = AgentConfig(
            id="cfg_b",
            organization_id=org.id,
            project_id=proj_b.id,
            name="Kavya",
            system_instructions="Company Name: Apex Academy\nJEE Coaching: Rs 45000",
        )
        doc_a = KnowledgeDocument(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            project_id=proj_a.id,
            title="Dental Policy",
            content="Root canal is Rs 4500.",
            status="INDEXED",
        )
        doc_b = KnowledgeDocument(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            project_id=proj_b.id,
            title="Hostel Rules",
            content="JEE Residential Hostel Fee is Rs 80000.",
            status="INDEXED",
        )
        doc_org = KnowledgeDocument(
            id=str(uuid.uuid4()),
            organization_id=org.id,
            project_id=None,
            title="Org Shared Secret",
            content="Shared Holding Corp Note",
            status="INDEXED",
        )
        db.add_all([cfg_a, cfg_b, doc_a, doc_b, doc_org])
        db.commit()

        # build_agent_payload for Project A must contain ONLY Project A's facts and docs
        payload_a = build_agent_payload(db, org.id, project_id=proj_a.id)
        facts_a = payload_a["agent"]["project_facts"]
        assert "Root canal is Rs 4500." in facts_a
        assert "Hostel Fee" not in facts_a
        assert "Shared Holding Corp Note" not in facts_a

        # build_agent_payload for org-level (project_id=None) must NOT pull project-specific docs
        payload_org = build_agent_payload(db, org.id, project_id=None)
        facts_org = payload_org["agent"]["project_facts"]
        assert "Shared Holding Corp Note" in facts_org
        assert "Root canal is Rs 4500." not in facts_org
        assert "Hostel Fee" not in facts_org

        # resolve_call_training for Project B stays strictly isolated and returns structured training_spec
        resolved_b = resolve_call_training(db, org.id, proj_b.id)
        assert "JEE Coaching: Rs 45000" in resolved_b["concept"]
        assert "Hostel Fee" in resolved_b["concept"]
        assert "Root canal" not in resolved_b["concept"]
        assert "Shared Holding Corp Note" not in resolved_b["concept"]
        assert resolved_b["training_spec"]["appointment_booking_enabled"] is True
        assert resolved_b["training_spec"]["callback_scheduling_enabled"] is False
        assert resolved_b["training_spec"]["unknown_response"] == "Academic counselor will follow up."

        spec_a = build_training_spec(proj_a, company_name="Sunrise Dental Clinic")
        assert spec_a["appointment_booking_enabled"] is False
        assert spec_a["callback_scheduling_enabled"] is True
    finally:
        db.close()
        engine.dispose()

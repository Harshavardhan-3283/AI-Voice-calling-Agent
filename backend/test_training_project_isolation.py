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


def test_resolve_training_config_refuses_org_fallback_for_non_default_projects():
    """Verify P0 isolation: non-default unconfigured projects do not inherit org-level Training Room."""
    import asyncio
    from fastapi import HTTPException
    from app.api.v1.agent import (
        TrainingConceptPayload,
        _resolve_training_config,
        _training_view,
        save_my_training_concept,
    )
    from app.models.models import User

    db, engine = _new_db()
    try:
        org = Organization(id="org_p0_iso", name="Iso Builder Corp", slug="iso-builder")
        other_org = Organization(id="org_p0_foreign", name="Foreign Corp", slug="foreign-corp")
        db.add_all([org, other_org])

        proj_default = Project(id="proj_def_1", organization_id=org.id, name="Default Project", is_default=True)
        proj_second = Project(id="proj_sec_2", organization_id=org.id, name="Second Tower", is_default=False)
        proj_foreign = Project(id="proj_for_3", organization_id=other_org.id, name="Foreign Tower", is_default=True)
        org_cfg = AgentConfig(
            id="cfg_org_level",
            organization_id=org.id,
            project_id=None,
            name="Default Org Agent",
            language="Telugu",
            voice_id="kavitha",
            system_instructions="Company Name: Iso Builder Org Global Concept",
        )
        foreign_cfg = AgentConfig(
            id="cfg_foreign",
            organization_id=other_org.id,
            project_id=proj_foreign.id,
            name="Foreign Agent",
            language="English",
            voice_id="en",
            system_instructions="Company Name: Foreign Secret Concept",
        )
        user = User(id="u_iso_1", organization_id=org.id, email="owner@iso.test", name="Owner", role="USER", password_hash="x")
        db.add_all([proj_default, proj_second, proj_foreign, org_cfg, foreign_cfg, user])
        db.commit()

        # Default project can still fall back to legacy org-level config
        assert _resolve_training_config(db, org.id, proj_default.id).id == org_cfg.id

        # Non-default unconfigured project MUST NOT inherit org-level config
        resolved_sec = _resolve_training_config(db, org.id, proj_second.id)
        assert resolved_sec is None

        view_sec = _training_view(db, org.id, proj_second.id, resolved_sec)
        assert view_sec["project_configured"] is False
        assert view_sec["missing_project_configuration"] is True
        assert view_sec["concept"] == ""
        assert "Second Tower" not in view_sec["concept"] and "Global Concept" not in view_sec["concept"]
        assert "configure and publish" in view_sec["missing_configuration_message"].lower()

        # Foreign tenant project config cannot be resolved under org.id
        assert _resolve_training_config(db, org.id, proj_foreign.id) is None

        # Validate E.164 check on save_my_training_concept when human_transfer_enabled=True
        payload_bad_tx = TrainingConceptPayload(
            concept="Company Name: Second Tower\nOffering 1: Studio Flat",
            training_data={
                "step1": {"business_name": "Second Tower"},
                "step3": {"human_transfer_enabled": True, "human_transfer_number": "9876543210"},
            },
        )
        try:
            asyncio.run(
                save_my_training_concept(
                    payload_bad_tx,
                    project_id=proj_second.id,
                    db=db,
                    org_id=org.id,
                    current_user=user,
                )
            )
            assert False, "Expected HTTPException 422 for non-E.164 human_transfer_number"
        except HTTPException as exc:
            assert exc.status_code == 422

        # Valid E.164 saves Step 3 transfer config cleanly onto Project
        payload_ok_tx = TrainingConceptPayload(
            concept="Company Name: Second Tower\nOffering 1: Studio Flat",
            training_data={
                "step1": {
                    "business_name": "Second Tower",
                    "offerings": [{"name": "Studio Flat", "price": "Rs 45,00,000"}],
                },
                "step3": {"human_transfer_enabled": True, "human_transfer_number": "+919876543210"},
            },
        )
        saved = asyncio.run(
            save_my_training_concept(
                payload_ok_tx,
                project_id=proj_second.id,
                db=db,
                org_id=org.id,
                current_user=user,
            )
        )
        assert saved["project_configured"] is True
        db.refresh(proj_second)
        spec_sec = build_training_spec(proj_second, company_name="Second Tower")
        assert spec_sec["human_transfer_enabled"] is True
        assert spec_sec["human_transfer_number"] == "+919876543210"
        assert spec_sec["offerings"][0]["id"] == "off_1"
    finally:
        db.close()
        engine.dispose()

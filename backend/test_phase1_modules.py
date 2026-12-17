"""Phase 1 end-to-end verification tests for Projects, Training Room, Instant Call, Bulk, API & Forms, AI Analytics, and Overall Dashboard."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.main import app
from app.models.models import (
    AgentConfig,
    ApiKey,
    Appointment,
    CallSession,
    ClientPaymentPeriod,
    ClientRole,
    KnowledgeDocument,
    Lead,
    Organization,
    Project,
    User,
)
from app.services import voice_service_client as voice_service
from app.services.admin_bootstrap import ensure_admin_passwords
from app.services.api_key_service import create_api_key, rotate_api_key
from app.services.auth_service import hash_password
from app.services.platform_permissions import apply_permissions_to_org, normalize_platform_permissions
from app.services.seed_data import ensure_test_organization, seed_database

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()
ensure_admin_passwords()
ensure_test_organization()

client = TestClient(app)
PWD = "ClientPass123!"


def _complete_project_training(org_id: str) -> str:
    """Populate mandatory Step 1-3 Training Room data for an org's default project."""
    db = SessionLocal()
    try:
        proj = db.query(Project).filter(Project.organization_id == org_id).order_by(Project.created_at.asc()).first()
        if proj is None:
            proj = Project(
                id=f"proj_{uuid.uuid4().hex[:10]}",
                organization_id=org_id,
                name="Default Test Project",
                code="PRJ-101",
                status="ACTIVE",
                is_default=True,
            )
            db.add(proj)
            db.flush()
        proj.training_profile = {
            "language": "Telugu",
            "training_data": {
                "step1": {
                    "business_name": "Sunrise Builders",
                    "industry": "Real Estate",
                    "description": "Residential plots and luxury gated communities.",
                    "address_locations": "Gachibowli, Hyderabad",
                    "benefits": "HMDA approved clear title.",
                    "terms_conditions": "Booking deposit refundable within 7 days.",
                    "working_hours": {
                        "days": "Mon-Sat",
                        "start_time": "09:30",
                        "end_time": "18:30",
                        "timezone": "Asia/Kolkata",
                    },
                    "offerings": [
                        {
                            "name": "3BHK Skyline",
                            "price": "1.2 Cr",
                            "description": "Spacious east-facing unit",
                            "features": ["Clubhouse", "24x7 Security"],
                        }
                    ],
                    "faqs": [{"question": "Is RERA approved?", "answer": "Yes, RERA registered."}],
                    "links": {
                        "website": "https://sunrisebuilders.example",
                        "brochure": "https://sunrisebuilders.example/brochure.pdf",
                        "service_links": "https://sunrisebuilders.example/projects",
                    },
                },
                "step2": {
                    "agent_name": "Siri",
                    "agent_role": "Property Advisor",
                    "primary_objective": "Qualify buyer and schedule a site visit",
                    "welcome_message": "Namaskaram, calling from Sunrise Builders.",
                    "rules": "Always be polite and concise.",
                    "never_say_or_do": "Never promise unverified discounts.",
                    "unknown_response": "Let me connect you with our senior manager.",
                    "objection_handling": "Offer a convenient weekend site visit.",
                    "questions_to_ask": ["Are you looking for self-use or investment?"],
                    "collected_fields": ["budget", "preferred_visit_date"],
                    "language": "Telugu",
                },
                "step3": {
                    "opening_instructions": "Greet warmly in customer's preferred language.",
                    "stages": [{"name": "Discovery", "instruction": "Ask budget and BHK preference."}],
                    "closing_instructions": "Confirm date and thank the customer.",
                },
            },
        }
        db.commit()
        return proj.id
    finally:
        db.close()


def _make_org_and_token(perms_override: dict | None = None):
    uid = uuid.uuid4().hex[:8]
    org_id = f"org_p1_{uid}"
    email = f"p1_{uid}@example.com"
    db = SessionLocal()
    try:
        perms = normalize_platform_permissions(
            {
                "billing_type": "PAYG",
                "project_creation_enabled": True,
                "max_projects": 2,
                "bulk_calling_enabled": True,
                "max_bulk_calling": 10,
                "sub_users_enabled": True,
                "max_users": 5,
                "max_roles": 5,
                "whatsapp_integration": False,
                "website_integrations": True,
                **(perms_override or {}),
            }
        )
        org = Organization(
            id=org_id,
            name=f"P1 Builder {uid}",
            slug=f"p1-builder-{uid}",
            api_key=f"kn_live_{uuid.uuid4().hex}",
            billing_status="ACTIVE",
            status="ACTIVE",
            is_access_approved=True,
            rate_per_minute=4.5,
        )
        apply_permissions_to_org(org, perms, rate_per_minute=4.5)
        user = User(
            id=f"usr_p1_{uid}",
            organization_id=org_id,
            name="P1 Admin",
            email=email,
            role="ADMIN",
            password_hash=hash_password(PWD),
            must_change_password=False,
            status="ACTIVE",
        )
        db.add(org)
        db.add(user)
        db.commit()
    finally:
        db.close()

    res = client.post("/api/v1/auth/login", json={"email": email, "password": PWD})
    assert res.status_code == 200, res.text
    return org_id, {"Authorization": f"Bearer {res.json()['access_token']}"}


def _make_restricted_token(org_id: str, pages: dict, allowed_projects="ALL"):
    uid = uuid.uuid4().hex[:8]
    email = f"sub_{uid}@example.com"
    db = SessionLocal()
    try:
        role = ClientRole(
            organization_id=org_id,
            name=f"Role_{uid}",
            permissions={"projects": allowed_projects, "pages": pages, "project_permissions": {}},
        )
        db.add(role)
        db.flush()
        user = User(
            id=f"usr_sub_{uid}",
            organization_id=org_id,
            name="Restricted User",
            email=email,
            role="VIEWER",
            client_role_id=role.id,
            password_hash=hash_password(PWD),
            must_change_password=False,
            status="ACTIVE",
        )
        db.add(user)
        db.commit()
    finally:
        db.close()
    res = client.post("/api/v1/auth/login", json={"email": email, "password": PWD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_projects_validation_archive_unarchive_quota_and_paused_blocking(monkeypatch):
    org_id, hdr = _make_org_and_token({"max_projects": 2})

    # Default project + 1 custom project hits max_projects=2
    r_list = client.get("/api/v1/projects", headers=hdr)
    assert r_list.status_code == 200
    default_proj = r_list.json()[0]

    p2 = client.post("/api/v1/projects", headers=hdr, json={"name": "Skyline North"})
    assert p2.status_code == 200, p2.text
    p2_id = p2.json()["id"]

    # Exceeding quota -> 403
    p3 = client.post("/api/v1/projects", headers=hdr, json={"name": "Skyline South"})
    assert p3.status_code == 403

    # Empty name & duplicate name validation on PATCH
    assert client.patch(f"/api/v1/projects/{p2_id}", headers=hdr, json={"name": "   "}).status_code == 400
    assert (
        client.patch(f"/api/v1/projects/{p2_id}", headers=hdr, json={"name": default_proj["name"]}).status_code == 409
    )

    # Cannot archive sole default project
    assert client.patch(f"/api/v1/projects/{default_proj['id']}", headers=hdr, json={"status": "ARCHIVED"}).status_code == 400

    # Soft archive Skyline North -> frees quota so Skyline South can be created
    assert client.patch(f"/api/v1/projects/{p2_id}", headers=hdr, json={"status": "ARCHIVED"}).status_code == 200
    p3_ok = client.post("/api/v1/projects", headers=hdr, json={"name": "Skyline South"})
    assert p3_ok.status_code == 200, p3_ok.text
    p3_id = p3_ok.json()["id"]
    assert p3_ok.json()["code"] != p2.json()["code"]

    # Unarchiving p2 while already at 2 active projects must be rejected (403)
    assert client.patch(f"/api/v1/projects/{p2_id}", headers=hdr, json={"status": "ACTIVE"}).status_code == 403

    # Restricted sub-user cannot GET another project via GET /projects/{id}
    sub_hdr = _make_restricted_token(org_id, {"projects": True, "dashboard": True}, [default_proj["id"]])
    assert client.get(f"/api/v1/projects/{p3_id}", headers=sub_hdr).status_code == 403

    # Pause p3 and confirm instant-call and bulk-import(queue_calls=True) are blocked with 409
    assert client.patch(f"/api/v1/projects/{p3_id}", headers=hdr, json={"status": "PAUSED"}).status_code == 200
    monkeypatch.setattr(voice_service, "is_enabled", lambda: True)
    call_res = client.post(
        "/api/v1/leads/instant-call",
        headers=hdr,
        json={
            "name": "Paused Lead",
            "phone": "+919848011220",
            "project_id": p3_id,
            "consent_given": True,
            "consent_text": "Agreed",
        },
    )
    assert call_res.status_code == 409
    bulk_res = client.post(
        "/api/v1/leads/bulk-import",
        headers=hdr,
        json={
            "project_id": p3_id,
            "queue_calls": True,
            "leads": [{"name": "L1", "phone": "+919848011221"}],
        },
    )
    assert bulk_res.status_code == 409


def test_training_room_project_isolation_knowledge_and_sync(monkeypatch):
    org_id, hdr = _make_org_and_token({"max_projects": 3})
    projs = client.get("/api/v1/projects", headers=hdr).json()
    p1_id = projs[0]["id"]
    p2 = client.post("/api/v1/projects", headers=hdr, json={"name": "East Villas"}).json()
    p2_id = p2["id"]

    # Save distinct config & knowledge doc on Project A
    synced_payloads: list[dict] = []

    async def fake_sync(payload: dict, org_id: str | None = None):
        synced_payloads.append(payload)
        return voice_service.VoiceServiceResult(True, 200, {"ok": True})

    monkeypatch.setattr(voice_service, "is_enabled", lambda: True)
    monkeypatch.setattr(voice_service, "sync_training_concept", fake_sync)

    r_save = client.put(
        f"/api/v1/agent/training?project_id={p1_id}",
        headers=hdr,
        json={
            "concept": "Project A Secret Villas Concept",
            "agent_name": "Tara",
            "language": "Hindi",
            "training_data": {"step1": {"business_name": "Alpha Homes"}, "step2": {}, "step3": {}},
        },
    )
    assert r_save.status_code == 200, r_save.text
    assert r_save.json()["synced_with_voice_platform"] is True
    assert synced_payloads and synced_payloads[0]["language_mode"] == "Hindi"

    # Project B must NOT inherit Project A's concept or AgentConfig
    r_b = client.get(f"/api/v1/agent/training?project_id={p2_id}", headers=hdr)
    assert r_b.status_code == 200, r_b.text
    assert r_b.json()["concept"] == ""
    assert r_b.json()["agent_name"] != "Tara" or r_b.json()["has_concept"] is False

    # Add and delete KnowledgeDocument scoped to p1
    doc_res = client.post(
        "/api/v1/agent/knowledge",
        headers=hdr,
        json={"title": "Price Sheet", "doc_type": "NOTE", "content": "2BHK starts at 65L", "project_id": p1_id},
    )
    assert doc_res.status_code == 200, doc_res.text
    doc_id = doc_res.json()["id"]

    from app.services.training_context import resolve_call_training

    db = SessionLocal()
    try:
        resolved_p1 = resolve_call_training(db, org_id, p1_id)
        resolved_p2 = resolve_call_training(db, org_id, p2_id)
    finally:
        db.close()

    assert "2BHK starts at 65L" in (resolved_p1["concept"] or "")
    assert "Project A Secret Villas Concept" not in (resolved_p2["concept"] or "")

    assert client.delete(f"/api/v1/agent/knowledge/{doc_id}", headers=hdr).status_code == 200


def test_instant_call_retry_preserves_source_bulk_permission_and_form_api(monkeypatch):
    # Bulk disabled org blocks bulk-import queue_calls=True
    org_dis, hdr_dis = _make_org_and_token({"bulk_calling_enabled": False, "max_bulk_calling": 0})
    blk_blocked = client.post(
        "/api/v1/leads/bulk-import",
        headers=hdr_dis,
        json={"queue_calls": True, "leads": [{"name": "B1", "phone": "9848011222"}]},
    )
    assert blk_blocked.status_code == 403

    org_id, hdr = _make_org_and_token({"bulk_calling_enabled": True, "max_bulk_calling": 10})
    proj_id = _complete_project_training(org_id)
    monkeypatch.setattr(voice_service, "is_enabled", lambda: True)
    seen_calls: list[dict] = []

    async def fake_create(payload: dict):
        seen_calls.append(payload)
        return voice_service.VoiceServiceResult(
            True, 202, {"voice_call_id": f"vc_{uuid.uuid4().hex[:12]}", "status": "queued"}
        )

    monkeypatch.setattr(voice_service, "create_instant_call", fake_create)

    # Bulk 11-digit 0XXXXXXXXXX normalization + city + event_id
    blk_ok = client.post(
        "/api/v1/leads/bulk-import",
        headers=hdr,
        json={
            "project_id": proj_id,
            "queue_calls": True,
            "leads": [{"name": "Sita", "phone": "09848012345", "city": "Vijayawada"}],
        },
    )
    assert blk_ok.status_code == 200, blk_ok.text
    assert blk_ok.json()["queued_for_call"] == 1

    # Seed a completed bulk call session and verify retry preserves "Bulk Excel" platform_source
    db = SessionLocal()
    try:
        proj = db.query(Project).filter(Project.id == proj_id).first()
        lead = Lead(id=f"ld_{uuid.uuid4().hex[:8]}", organization_id=org_id, project_id=proj.id, name="Bulk Lead", phone="+919848055566")
        db.add(lead)
        db.flush()
        call = CallSession(
            id=f"cs_{uuid.uuid4().hex[:8]}",
            call_code=f"BK-{uuid.uuid4().hex[:6]}",
            organization_id=org_id,
            project_id=proj.id,
            lead_id=lead.id,
            direction="OUTBOUND",
            call_source="INSTANT_MANUAL",
            platform_source="Bulk Excel",
            status="NO-ANSWER",
            outcome="NO_ANSWER",
        )
        db.add(call)
        db.commit()
        call_id = call.id
    finally:
        db.close()

    r_retry = client.post(f"/api/v1/calls/{call_id}/retry", headers=hdr)
    assert r_retry.status_code == 200, r_retry.text
    assert seen_calls[-1]["call_type"] == "bulk_call"

    # Batch retry rejects unauthorized sub-user
    no_call_hdr = _make_restricted_token(org_id, {"dashboard": False, "instant-call": False})
    r_br = client.post("/api/v1/calls/batch-retry", headers=no_call_hdr, json={"call_ids": [call_id]})
    assert r_br.status_code == 200
    assert r_br.json()["failed"] == 1

    # /applications/submit works with plk_live_ secret key and routes to voice_service when enabled
    key_res = client.post(
        "/api/v1/api-keys",
        headers=hdr,
        json={"name": "Server Key", "key_type": "secret", "project_id": proj_id},
    )
    assert key_res.status_code == 201
    sec_raw = key_res.json()["raw_key"]

    app_sub = client.post(
        "/api/v1/applications/submit",
        headers={"X-API-Key": sec_raw},
        json={
            "customer_name": "Form Caller",
            "phone": "9848077889",
            "form_name": "Contact Form",
            "auto_call": True,
        },
    )
    assert app_sub.status_code == 200, app_sub.text
    assert app_sub.json()["call_id"] is not None
    assert seen_calls[-1]["call_type"] == "form_submission"


def test_api_keys_cors_rbac_and_atomic_rotation():
    org_id, hdr = _make_org_and_token()
    proj_id = _complete_project_training(org_id)

    # External website CORS preflight succeeds on /api/v1/public/leads
    pre = client.options(
        "/api/v1/public/leads",
        headers={
            "Origin": "https://external-client-site.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-Api-Key",
        },
    )
    assert pre.status_code == 204
    assert pre.headers.get("access-control-allow-origin") == "https://external-client-site.example"

    # Sub-user without api-key permission is rejected
    sub_hdr = _make_restricted_token(org_id, {"dashboard": True, "api-key": False})
    assert client.get("/api/v1/api-keys", headers=sub_hdr).status_code == 403
    assert client.get("/api/v1/api-keys/recent-submissions", headers=sub_hdr).status_code == 403

    # Rotate at 10-key limit must fail WITHOUT mutating existing key's expires_at
    db = SessionLocal()
    try:
        key_ids = []
        for i in range(10):
            rec, _ = create_api_key(db, org_id, f"K{i}", "publishable", [], ["leads:write"], project_id=proj_id)
            key_ids.append(rec.id)
        try:
            rotate_api_key(db, key_ids[0], org_id)
            assert False, "Expected ValueError at 10-key limit"
        except ValueError:
            pass
        old = db.query(ApiKey).filter(ApiKey.id == key_ids[0]).first()
        assert old.expires_at is None
    finally:
        db.close()

    # Deactivated org is blocked on /api/v1/public/leads (revoke one key first so 10-key cap isn't exceeded)
    client.post(f"/api/v1/api-keys/{key_ids[-1]}/revoke", headers=hdr)
    db = SessionLocal()
    try:
        k_res, k_raw = create_api_key(db, org_id, "Pub Deact", "publishable", [], ["leads:write"], project_id=proj_id)
        org = db.query(Organization).filter(Organization.id == org_id).first()
        org.status = "DEACTIVATED"
        db.commit()
    finally:
        db.close()
    res_deact = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": k_raw},
        json={"name": "Deact", "phone": "9848099111", "consent_given": True},
    )
    assert res_deact.status_code == 403


def test_ai_analytics_and_overall_dashboard_fixes():
    org_id, hdr = _make_org_and_token()
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    from app.services.project_service import ensure_default_project

    db = SessionLocal()
    try:
        proj = ensure_default_project(db, org_id)
        lead = Lead(id=f"ld_an_{uuid.uuid4().hex[:8]}", organization_id=org_id, project_id=proj.id, name="An Lead", phone="+919848066677")
        db.add(lead)
        db.flush()
        # Call with started_at=None (falls back to created_at) + NO_ANSWER + BUSY
        c1 = CallSession(
            id=f"ca1_{uuid.uuid4().hex[:6]}",
            call_code=f"A1-{uuid.uuid4().hex[:6]}",
            organization_id=org_id,
            project_id=proj.id,
            lead_id=lead.id,
            direction="OUTBOUND",
            call_source="INSTANT_AUTO",
            status="NO-ANSWER",
            outcome="NO_ANSWER",
            started_at=None,
            created_at=now - timedelta(days=1),
            duration_seconds=0,
        )
        c2 = CallSession(
            id=f"ca2_{uuid.uuid4().hex[:6]}",
            call_code=f"A2-{uuid.uuid4().hex[:6]}",
            organization_id=org_id,
            project_id=proj.id,
            lead_id=lead.id,
            direction="OUTBOUND",
            call_source="INSTANT_AUTO",
            status="COMPLETED",
            outcome="APPOINTMENT_BOOKED",
            started_at=now - timedelta(days=1),
            created_at=now - timedelta(days=1),
            duration_seconds=120,
        )
        a_ok = Appointment(
            id=f"apt_ok_{uuid.uuid4().hex[:6]}",
            organization_id=org_id,
            project_id=proj.id,
            lead_id=lead.id,
            call_session_id=c2.id,
            title="Visit",
            scheduled_at=now + timedelta(days=1),
            status="UPCOMING",
            created_at=now,
        )
        a_can = Appointment(
            id=f"apt_ca_{uuid.uuid4().hex[:6]}",
            organization_id=org_id,
            project_id=proj.id,
            lead_id=lead.id,
            title="Cancelled",
            scheduled_at=now + timedelta(days=2),
            status="CANCELLED",
            created_at=now,
        )
        cur_m = now.strftime("%Y-%m")
        prev_m = (now.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        db.add_all([c1, c2, a_ok, a_can])
        db.add(ClientPaymentPeriod(organization_id=org_id, period_mode="monthly", period_key=cur_m, status="PENDING"))
        db.add(ClientPaymentPeriod(organization_id=org_id, period_mode="monthly", period_key=prev_m, status="PAID"))
        db.commit()
    finally:
        db.close()

    # Sub-user without analytics access gets 403
    no_an_hdr = _make_restricted_token(org_id, {"analytics": False, "dashboard": False, "overall-dashboard": False})
    assert client.get("/api/v1/analytics/ai-performance", headers=no_an_hdr).status_code == 403

    # Monthly ai-performance aggregates by month ("%b %Y") & excludes CANCELLED appointment
    perf = client.get("/api/v1/analytics/ai-performance?date_range=monthly", headers=hdr)
    assert perf.status_code == 200, perf.text
    p_data = perf.json()
    assert p_data["overview"]["total_calls"] == 2
    assert p_data["overview"]["no_answer_calls"] == 1
    assert p_data["overview"]["appointments_booked"] == 1
    assert any(now.strftime("%Y") in pt["date"] for pt in p_data["time_series"])

    # Overall dashboard preserves total_pending & total_paid when filtered by PAID
    od_all = client.get("/api/v1/analytics/overall-dashboard", headers=hdr).json()["statistics"]
    od_paid = client.get("/api/v1/analytics/overall-dashboard?status=PAID", headers=hdr).json()["statistics"]
    assert od_all["total_pending"] == od_paid["total_pending"]
    assert od_all["total_paid"] == od_paid["total_paid"]

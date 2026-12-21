import hashlib
import hmac
import json
import time
import uuid
from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.main import app
from app.models.models import (
    ApiKey,
    Appointment,
    CallSession,
    DncAuditLog,
    Lead,
    Organization,
    User,
)
from app.services.auth_service import create_access_token, hash_password
from app.services.seed_data import ensure_test_organization, seed_database

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()

TEST_ORG = "org_lead_test"
ensure_test_organization(TEST_ORG, "Lead Intake Test Org", "lead-intake-test")

client = TestClient(app)


def _complete_default_project(org_id: str) -> str:
    from app.models.models import Project

    db = SessionLocal()
    try:
        proj = db.query(Project).filter(Project.organization_id == org_id).order_by(Project.created_at.asc()).first()
        if proj is None:
            proj = Project(
                id=f"proj_{uuid.uuid4().hex[:10]}",
                organization_id=org_id,
                name="Default Lead Project",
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
                    "description": "Residential plots and luxury flats.",
                    "address_locations": "Hyderabad",
                    "benefits": "Clear title and RERA registered.",
                    "terms_conditions": "Standard booking policy applies.",
                    "working_hours": {"days": "Mon-Sat", "start_time": "09:00", "end_time": "18:00", "timezone": "IST"},
                    "offerings": [{"name": "3BHK Flat", "price": "95L", "description": "Corner flat", "features": ["Parking"]}],
                    "faqs": [{"question": "Possession date?", "answer": "December 2027."}],
                    "links": {"website": "https://ex.test", "brochure": "https://ex.test/b", "service_links": "https://ex.test/s"},
                },
                "step2": {
                    "agent_name": "Ananya",
                    "agent_role": "Sales Advisor",
                    "primary_objective": "Schedule site visit",
                    "welcome_message": "Namaskaram, calling regarding your enquiry.",
                    "rules": "Be courteous.",
                    "never_say_or_do": "Never misquote price.",
                    "unknown_response": "I will have our team share details.",
                    "objection_handling": "Offer site visit.",
                    "questions_to_ask": ["Preferred BHK size?"],
                    "collected_fields": ["budget"],
                    "language": "Telugu",
                },
                "step3": {
                    "opening_instructions": "Greet and verify interest.",
                    "stages": [{"name": "Qualify", "instruction": "Ask requirements."}],
                    "closing_instructions": "Thank caller.",
                },
            },
        }
        db.commit()
        return proj.id
    finally:
        db.close()


def _token_and_project(org_id: str = TEST_ORG, uid: str = "usr_lead_admin") -> tuple[str, str]:
    tok = _token(org_id, uid)
    db = SessionLocal()
    try:
        db.query(ApiKey).filter(ApiKey.organization_id == org_id).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()
    return tok, _complete_default_project(org_id)


def _token(org_id: str = TEST_ORG, uid: str = "usr_lead_admin") -> str:
    ensure_test_organization(org_id, f"Org {org_id}", org_id)
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == uid).first()
        if not user:
            user = User(
                id=uid,
                organization_id=org_id,
                name=f"User {uid}",
                email=f"{uid}@example.test",
                role="ADMIN",
                password_hash=hash_password("pass-" + uid),
                must_change_password=False,
            )
            db.add(user)
            db.commit()
        return create_access_token(
            user_id=uid,
            email=f"{uid}@example.test",
            organization_id=org_id,
            role="ADMIN",
            must_change_password=False,
        )
    finally:
        db.close()


def test_api_key_lifecycle():
    suffix = uuid.uuid4().hex[:8]
    token, proj_id = _token_and_project(f"org_test_lifecycle_{suffix}", f"usr_lead_lifecycle_{suffix}")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create publishable key
    res = client.post(
        "/api/v1/api-keys",
        headers=headers,
        json={
            "name": "Website Form Key",
            "key_type": "publishable",
            "project_id": proj_id,
            "allowed_origins": ["https://mybuilder.com", "https://staging.mybuilder.com"],
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    assert "raw_key" in data
    assert data["raw_key"].startswith("plk_pub_")
    key_id = data["id"]
    pub_raw_key = data["raw_key"]

    # 2. Create secret key and list keys — key_hash must NEVER be present; secret raw_key must NEVER be exposed on GET
    res_sec = client.post(
        "/api/v1/api-keys",
        headers=headers,
        json={"name": "Backend Server Key", "key_type": "secret", "project_id": proj_id},
    )
    assert res_sec.status_code == 201
    sec_data = res_sec.json()
    assert sec_data["raw_key"].startswith("plk_live_")
    sec_raw_key = sec_data["raw_key"]
    sec_key_id = sec_data["id"]

    res_list = client.get("/api/v1/api-keys", headers=headers)
    assert res_list.status_code == 200
    listed_keys = res_list.json()
    found_pub = [k for k in listed_keys if k["id"] == key_id]
    found_sec = [k for k in listed_keys if k["id"] == sec_key_id]
    assert len(found_pub) == 1
    assert "key_hash" not in found_pub[0]
    assert found_pub[0]["key_prefix"].startswith("plk_pub_")
    assert len(found_sec) == 1
    assert found_sec[0].get("raw_key") is None
    assert "key_hash" not in found_sec[0]
    assert found_sec[0]["key_prefix"].startswith("plk_live_")

    # 4. Update key name & allowed origins
    res_patch = client.patch(
        f"/api/v1/api-keys/{key_id}",
        headers=headers,
        json={"name": "Renamed Website Key", "allowed_origins": ["https://newbuilder.com"]},
    )
    assert res_patch.status_code == 200
    assert res_patch.json()["name"] == "Renamed Website Key"
    assert res_patch.json()["allowed_origins"] == ["https://newbuilder.com"]

    # 5. Rotate key — old key expires in 24h, new key returned
    res_rot = client.post(f"/api/v1/api-keys/{key_id}/rotate", headers=headers)
    assert res_rot.status_code == 200
    rot_data = res_rot.json()
    assert rot_data["id"] != key_id
    assert "raw_key" in rot_data
    new_raw_key = rot_data["raw_key"]

    # 6. Revoke key
    res_rev = client.post(f"/api/v1/api-keys/{key_id}/revoke", headers=headers)
    assert res_rev.status_code == 200
    assert res_rev.json()["active"] is False


def test_public_leads_authentication_and_origin():
    suffix = uuid.uuid4().hex[:8]
    token, proj_id = _token_and_project(f"org_test_auth_{suffix}", f"usr_lead_auth_{suffix}")
    headers = {"Authorization": f"Bearer {token}"}

    # Create secret and publishable keys
    r_pub = client.post(
        "/api/v1/api-keys",
        headers=headers,
        json={
            "name": "Pub Key Test",
            "key_type": "publishable",
            "project_id": proj_id,
            "allowed_origins": ["https://allowed-builder.com"],
        },
    )
    assert r_pub.status_code == 201, r_pub.text
    pub_key = r_pub.json()["raw_key"]

    r_sec = client.post(
        "/api/v1/api-keys",
        headers=headers,
        json={"name": "Sec Key Test", "key_type": "secret", "project_id": proj_id},
    )
    assert r_sec.status_code == 201, r_sec.text
    sec_key = r_sec.json()["raw_key"]

    def _uniq_phone():
        return f"98{int(uuid.uuid4().hex[:8], 16) % 100000000:08d}"

    lead_payload = {
        "name": "Kiran Kumar",
        "phone": _uniq_phone(),
        "consent_given": True,
        "consent_text": "I agree to be called by an AI assistant.",
    }

    # Case 1: Missing API key -> 401
    res = client.post("/api/v1/public/leads", json=lead_payload)
    assert res.status_code == 401

    # Case 2: Secret key in browser with Origin -> 403
    res = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": sec_key, "Origin": "https://random-site.com"},
        json=lead_payload,
    )
    assert res.status_code == 403
    assert "Secret keys must not be used in browsers" in res.text

    # Case 3: Publishable key from disallowed Origin -> 403
    res = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": pub_key, "Origin": "https://unauthorized-builder.com"},
        json=lead_payload,
    )
    assert res.status_code == 403
    assert "not permitted" in res.text

    # Case 4: Publishable key from allowed Origin -> 201 Created
    res = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": pub_key, "Origin": "https://allowed-builder.com"},
        json=lead_payload,
    )
    assert res.status_code == 201
    assert "lead_id" in res.json()


def test_public_leads_honeypot_discard():
    token, proj_id = _token_and_project("org_test_hp", "usr_lead_hp")
    r_sec = client.post(
        "/api/v1/api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Honeypot Key", "key_type": "secret", "project_id": proj_id},
    )
    assert r_sec.status_code == 201
    sec_key = r_sec.json()["raw_key"]

    # Submission with non-empty honeypot 'hp'
    res = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": sec_key},
        json={
            "name": "Bot Spammer",
            "phone": "9876500002",
            "hp": "http://spamsite.xyz",
            "consent_given": True,
        },
    )
    assert res.status_code == 202
    data = res.json()
    assert data["lead_id"] == "disc_hp"
    assert data["call"]["reason"] == "honeypot"

    # Verify no lead created in DB
    db = SessionLocal()
    try:
        found = db.query(Lead).filter(Lead.phone.in_(["+919876500002", "9876500002"])).first()
        assert found is None
    finally:
        db.close()


def test_public_leads_consent_and_validation():
    token, proj_id = _token_and_project("org_test_consent", "usr_lead_consent")
    r_sec = client.post(
        "/api/v1/api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Consent Key", "key_type": "secret", "project_id": proj_id},
    )
    assert r_sec.status_code == 201
    sec_key = r_sec.json()["raw_key"]

    # 1. Missing or False consent -> 422
    res_no_consent = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": sec_key},
        json={
            "name": "Vijay",
            "phone": "9876500003",
            "consent_given": False,
        },
    )
    assert res_no_consent.status_code == 422
    assert "consent required" in res_no_consent.text.lower()

    # 2. Invalid Indian phone number -> 422
    res_bad_phone = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": sec_key},
        json={
            "name": "Vijay",
            "phone": "12345",
            "consent_given": True,
        },
    )
    assert res_bad_phone.status_code == 422
    assert "Invalid Indian mobile number" in res_bad_phone.text

    # 3. Valid submission with form-urlencoded
    uniq_form_phone = f"98{int(uuid.uuid4().hex[:8], 16) % 100000000:08d}"
    res_form = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": sec_key, "Content-Type": "application/x-www-form-urlencoded"},
        data={
            "name": "Ravi Teja",
            "phone": f"+91 {uniq_form_phone[:5]} {uniq_form_phone[5:]}",
            "requirement": "3BHK Luxury Flat",
            "consent_given": "true",
            "consent_text": "I agree to receive a call regarding 3BHK flat.",
        },
    )
    assert res_form.status_code == 201
    lead_id = res_form.json()["lead_id"]

    # Verify consent stored securely with hashed IP
    db = SessionLocal()
    try:
        lead = db.query(Lead).filter(Lead.id == lead_id).first()
        assert lead is not None
        assert lead.phone == f"+91{uniq_form_phone}"  # stored like Instant Call stores it
        assert lead.consent_hash is not None
        assert len(lead.consent_hash) == 64
        assert lead.consent_ip_hash is not None
        assert len(lead.consent_ip_hash) == 64
    finally:
        db.close()


def test_public_leads_deduplication_and_idempotency():
    token, proj_id = _token_and_project("org_test_dedupe", "usr_lead_dedupe")
    r_sec = client.post(
        "/api/v1/api-keys",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Dedupe Key", "key_type": "secret", "project_id": proj_id},
    )
    assert r_sec.status_code == 201
    sec_key = r_sec.json()["raw_key"]

    idem_key = f"lead_idem_{uuid.uuid4().hex[:12]}"
    dedupe_phone = f"98{int(uuid.uuid4().hex[:8], 16) % 100000000:08d}"
    payload = {
        "name": "Ananya",
        "phone": dedupe_phone,
        "requirement": "East facing villa",
        "consent_given": True,
    }

    # First request with Idempotency-Key -> 201 Created
    res1 = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": sec_key, "Idempotency-Key": idem_key},
        json=payload,
    )
    assert res1.status_code == 201
    lead_id_1 = res1.json()["lead_id"]

    # Replay with same Idempotency-Key -> returns cached lead
    res2 = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": sec_key, "Idempotency-Key": idem_key},
        json=payload,
    )
    assert res2.status_code == 202
    assert res2.json()["lead_id"] == lead_id_1

    # Same phone again is a new enquiry record, and it is called.
    res_dedupe = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": sec_key},
        json={**payload, "name": "Updated visitor", "requirement": "Updated villa requirement"},
    )
    assert res_dedupe.status_code == 201
    data_dedupe = res_dedupe.json()
    assert data_dedupe["lead_id"] != lead_id_1
    assert data_dedupe["call"]["status"] == "QUEUED"
    from app.core.database import SessionLocal
    from app.models.models import Lead

    db = SessionLocal()
    try:
        original = db.query(Lead).filter(Lead.id == lead_id_1).first()
        created = db.query(Lead).filter(Lead.id == data_dedupe["lead_id"]).first()
        assert original is not None and original.name == "Ananya"
        assert original.requirement == "East facing villa"
        assert created is not None and created.name == "Updated visitor"
        assert created.requirement == "Updated villa requirement"
    finally:
        db.close()


def test_voice_events_webhook_signature_and_processing():
    run_id = uuid.uuid4().hex[:8]
    event_id = f"evt_voice_test_{run_id}"
    lead_id = f"lead_voice_webhook_{run_id}"
    now_ts = int(time.time())

    secret_str = (
        getattr(settings, "VOICE_WEBHOOK_SECRET", "")
        or getattr(settings, "VOICE_SERVICE_KEY", "")
    ).strip()
    assert secret_str, "Test environment must configure VOICE_WEBHOOK_SECRET or VOICE_SERVICE_KEY"
    secret = secret_str.encode("utf-8")

    db = SessionLocal()
    try:
        lead = Lead(
            id=lead_id,
            organization_id=TEST_ORG,
            name="Madhav",
            phone=f"98{int(run_id, 16) % 100000000:08d}",
            source="Website",
        )
        db.merge(lead)
        db.commit()
    finally:
        db.close()

    body = {
        "type": "call.completed",
        "payload": {
            "crm_lead_id": lead_id,
            "crm_org_id": TEST_ORG,
            "voice_call_id": f"vc_test_{run_id}",
            "status": "COMPLETED",
            "outcome": "APPOINTMENT_BOOKED",
            "duration_seconds": 125,
            "call_score": {"overall_score": 8.5, "sentiment": "POSITIVE"},
            "transcript": [
                {"role": "agent", "text": "నమస్కారం అండి, వెన్నెల హైట్స్ నుంచి."},
                {"role": "user", "text": "అవును, సైట్ విజిట్ ఎప్పుడు చూడవచ్చు?"},
            ],
            "booking": {
                "title": "Site Visit - Vennela Heights",
                "scheduled_at": "2026-10-31T11:00:00Z",
                "notes": "Customer requested morning site visit.",
            },
        },
    }
    raw_body = json.dumps(body).encode("utf-8")
    sig = hmac.new(secret, f"{now_ts}.".encode("utf-8") + raw_body, hashlib.sha256).hexdigest()

    # Case 1: Bad signature -> 403
    res_bad = client.post(
        "/api/v1/voice/events",
        headers={
            "X-Voice-Event-Id": event_id,
            "X-Voice-Timestamp": str(now_ts),
            "X-Voice-Signature": "invalid_sig_abc",
            "Content-Type": "application/json",
        },
        content=raw_body,
    )
    assert res_bad.status_code == 403

    # Case 2: Stale timestamp (> 5 min) -> 403
    old_ts = now_ts - 400
    old_sig = hmac.new(secret, f"{old_ts}.".encode("utf-8") + raw_body, hashlib.sha256).hexdigest()
    res_old = client.post(
        "/api/v1/voice/events",
        headers={
            "X-Voice-Event-Id": event_id,
            "X-Voice-Timestamp": str(old_ts),
            "X-Voice-Signature": old_sig,
            "Content-Type": "application/json",
        },
        content=raw_body,
    )
    assert res_old.status_code == 403

    # Case 3: Valid signature -> 200, updates lead and creates Appointment
    res_ok = client.post(
        "/api/v1/voice/events",
        headers={
            "X-Voice-Event-Id": event_id,
            "X-Voice-Timestamp": str(now_ts),
            "X-Voice-Signature": sig,
            "Content-Type": "application/json",
        },
        content=raw_body,
    )
    assert res_ok.status_code == 200
    assert res_ok.json()["status"] == "processed"

    # Verify Appointment created & Lead status updated
    db = SessionLocal()
    try:
        updated_lead = db.query(Lead).filter(Lead.id == lead_id).first()
        assert updated_lead.status == "APPOINTMENT_BOOKED"
        assert updated_lead.call_status == "COMPLETED"

        apt = db.query(Appointment).filter(Appointment.lead_id == lead_id).first()
        assert apt is not None
        assert apt.appointment_source in ("VOICE_AGENT", "AI_VOICE_AGENT")
        assert "Site Visit" in apt.title
    finally:
        db.close()


def test_dnc_sync_and_removal_audit():
    token = _token()
    headers = {"Authorization": f"Bearer {token}"}
    phone = "9876500007"

    # 1. Add to DNC
    res_add = client.post(
        "/api/v1/voice/dnc",
        headers=headers,
        json={"phone": phone, "reason": "Customer shouted do not call"},
    )
    assert res_add.status_code == 200
    assert res_add.json()["is_dnc"] is True

    # 2. Try removing without reason -> 422
    res_rem_bad = client.post(
        "/api/v1/voice/dnc/remove",
        headers=headers,
        json={"phone": phone, "reason": ""},
    )
    assert res_rem_bad.status_code == 422

    # 3. Remove with valid reason -> 200
    res_rem_ok = client.post(
        "/api/v1/voice/dnc/remove",
        headers=headers,
        json={"phone": phone, "reason": "Customer consented back via written email"},
    )
    assert res_rem_ok.status_code == 200
    assert res_rem_ok.json()["is_dnc"] is False

    # 4. Check audit log
    res_audit = client.get("/api/v1/voice/dnc/audit-logs", headers=headers)
    assert res_audit.status_code == 200
    logs = res_audit.json()
    actions = [l["action"] for l in logs if l["phone"] == phone]
    assert "ADD" in actions
    assert "REMOVE" in actions


def test_public_leads_bearer_host_origin_and_field_aliases():
    suffix = uuid.uuid4().hex[:8]
    token, proj_id = _token_and_project(f"org_test_alias_{suffix}", f"usr_lead_alias_{suffix}")
    headers = {"Authorization": f"Bearer {token}"}

    r_pub = client.post(
        "/api/v1/api-keys",
        headers=headers,
        json={
            "name": "Localhost 5000 Form",
            "key_type": "publishable",
            "project_id": proj_id,
            "allowed_origins": ["localhost:5000"],
        },
    )
    assert r_pub.status_code == 201, r_pub.text
    pub_key = r_pub.json()["raw_key"]

    pre = client.options(
        "/api/v1/public/leads",
        headers={
            "Origin": "http://localhost:5000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, Authorization, X-Requested-With",
        },
    )
    assert pre.status_code == 204
    allow_hdrs = pre.headers.get("access-control-allow-headers", "")
    assert "Authorization" in allow_hdrs
    assert "X-Requested-With" in allow_hdrs

    phone = f"94{int(uuid.uuid4().hex[:8], 16) % 100000000:08d}"
    res = client.post(
        "/api/v1/public/leads",
        headers={"Authorization": f"Bearer {pub_key}", "Origin": "http://localhost:5000"},
        json={
            "fullName": "Landing Visitor",
            "phoneNumber": phone,
            "query": "Need 3BHK brochure",
            "consent": 1,
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["name"] == "Landing Visitor"
    assert body["phone"] == f"+91{phone}"
    db = SessionLocal()
    try:
        saved = db.query(Lead).filter(Lead.id == body["lead_id"]).first()
        assert saved is not None and saved.requirement == "Need 3BHK brochure"
    finally:
        db.close()

    # Mismatched host is still blocked
    blocked = client.post(
        "/api/v1/public/leads",
        headers={"Authorization": f"Bearer {pub_key}", "Origin": "http://evil.example:5000"},
        json={
            "fullName": "Blocked Visitor",
            "phoneNumber": phone,
            "consent_given": True,
        },
    )
    assert blocked.status_code == 403

"""Feature-flagged CRM -> voice-platform /service integration tests (no network)."""
from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.main import app
from app.models.models import Organization, User
from app.services.auth_service import create_access_token, hash_password
from app.services import voice_service_client as voice

Base.metadata.create_all(bind=engine)
ensure_all_schema()
ORG = "org_test_voice_service"
client = TestClient(app)


def _token() -> str:
    db = SessionLocal()
    try:
        if not db.query(Organization).filter(Organization.id == ORG).first():
            db.add(Organization(id=ORG, name="Voice Service Homes", slug="voice-service-homes"))
        user = db.query(User).filter(User.id == "usr_test_voice_service").first()
        if not user:
            db.add(User(
                id="usr_test_voice_service", organization_id=ORG, name="Voice User",
                email="voice-service@example.test", role="ADMIN",
                password_hash=hash_password("unused"), must_change_password=False,
            ))
        db.commit()
        return create_access_token(
            user_id="usr_test_voice_service", email="voice-service@example.test",
            organization_id=ORG, role="ADMIN", must_change_password=False,
        )
    finally:
        db.close()


@pytest.fixture(autouse=True)
def _voice_enabled(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_PLATFORM_ENABLED", True)
    monkeypatch.setattr(settings, "VOICE_API_URL", "http://voice.test")
    monkeypatch.setattr(settings, "VOICE_SERVICE_KEY", "test-only-key")
    monkeypatch.setattr(settings, "VOICE_ORG_ID", ORG)


def _request(payload: dict) -> Any:
    return client.post("/api/v1/leads/instant-call", headers={"Authorization": f"Bearer {_token()}"}, json=payload)


def test_service_instant_call_creates_one_crm_row_and_passes_consent(monkeypatch):
    received: list[dict] = []

    voice_id = f"voice-abc-{uuid.uuid4().hex[:10]}"

    async def fake_create(payload: dict) -> voice.VoiceServiceResult:
        received.append(payload)
        return voice.VoiceServiceResult(True, 202, {"voice_call_id": voice_id, "status": "queued"})

    monkeypatch.setattr(voice, "create_instant_call", fake_create)
    response = _request({
        "name": "రవి కుమార్", "phone": "98765 43210", "event_id": f"voice-service-success-{uuid.uuid4().hex[:10]}",
        "consent_given": True, "consent_text": "Confirmed in CRM", "consent_captured_by": "usr_test_voice_service",
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["voice_call_id"] == voice_id
    assert received[0]["phone"] == "+919876543210"
    assert received[0]["consent"]["given"] is True
    assert received[0]["crm_call_id"] == body["call_id"]


def test_service_instant_call_requires_consent_and_valid_indian_mobile():
    no_consent = _request({"name": "Ravi", "phone": "9876543210"})
    assert no_consent.status_code == 422
    assert "consent" in no_consent.json()["detail"].lower()
    invalid = _request({"name": "Ravi", "phone": "5876543210", "consent_given": True})
    assert invalid.status_code == 422
    assert "valid Indian" in invalid.json()["detail"]


def test_final_voice_detail_is_snapshotted_and_recording_range_is_proxied(monkeypatch):
    async def fake_create(payload: dict) -> voice.VoiceServiceResult:
        return voice.VoiceServiceResult(True, 202, {"voice_call_id": f"voice-final-{uuid.uuid4().hex[:10]}", "status": "queued"})

    monkeypatch.setattr(voice, "create_instant_call", fake_create)
    created = _request({"name": "Ravi", "phone": "9876543210", "event_id": f"voice-service-final-{uuid.uuid4().hex[:10]}", "consent_given": True}).json()
    payload = {
        "status": "completed", "final": True, "outcome": "INTERESTED", "duration_seconds": 12,
        "summary": "సైట్ విజిట్ గురించి మాట్లాడారు", "lead_score": "High",
        "transcript": {"turns": [
            {"seq": 1, "speaker": "agent", "text": "నమస్తే", "started_ms": 0, "ended_ms": 1000},
            {"seq": 2, "speaker": "customer", "text": "చెప్పండి", "started_ms": 1200, "ended_ms": 1800},
        ]},
    }
    seen_orgs = []

    def fake_get_call(_id, org_id=None):
        seen_orgs.append(org_id)
        return voice.VoiceServiceResult(True, 200, payload)

    monkeypatch.setattr(voice, "get_call", fake_get_call)
    detail = client.get(f"/api/v1/calls/{created['call_id']}", headers={"Authorization": f"Bearer {_token()}"})
    assert detail.status_code == 200, detail.text
    assert [m["text"] for m in detail.json()["messages"]] == ["నమస్తే", "చెప్పండి"]
    # The platform only shows a call to its own organization, so the call's org must be sent.
    assert seen_orgs == [ORG]
    monkeypatch.setattr(voice, "get_call", lambda _id, org_id=None: pytest.fail("final call should read CRM snapshot"))
    assert client.get(f"/api/v1/calls/{created['call_id']}", headers={"Authorization": f"Bearer {_token()}"}).status_code == 200

    monkeypatch.setattr(
        voice, "get_recording",
        lambda _id, range_header, org_id=None: (
            (voice.VoiceServiceResult(True, 206, {}), b"bc", {"content-range": "bytes 1-2/3", "content-type": "audio/wav"})
            if org_id == ORG
            else pytest.fail(f"recording requested for org {org_id!r}, expected {ORG!r}")
        ),
    )
    recording = client.get(
        f"/api/v1/calls/{created['call_id']}/recording", headers={"Authorization": f"Bearer {_token()}", "Range": "bytes=1-2"}
    )
    assert recording.status_code == 206 and recording.content == b"bc"
    assert recording.headers["content-range"] == "bytes 1-2/3"


def test_voice_no_answer_and_busy_are_retryable():
    from app.services.lead_orchestrator import lead_orchestrator

    assert lead_orchestrator._is_retryable_outcome("NO-ANSWER", "NO-ANSWER")
    assert lead_orchestrator._is_retryable_outcome("BUSY", "BUSY")
    assert lead_orchestrator._is_retryable_outcome("TELEPHONY_DISPATCH_ERROR", "FAILED")
    assert not lead_orchestrator._is_retryable_outcome("CONVERSATION_COMPLETE", "COMPLETED")
    assert not lead_orchestrator._is_retryable_outcome("BLOCKED_DNC", "BLOCKED")


def test_unanswered_voice_call_is_read_back_and_retried_through_the_voice_platform(monkeypatch):
    import asyncio
    import uuid

    from app.core import calling_policy
    from app.models.models import CallJob, CallSession
    from app.services import call_queue_service as queue
    from app.services import plan_quota_service
    from app.services.lead_orchestrator import lead_orchestrator

    monkeypatch.setattr(calling_policy, "AUTO_RETRY_FAILED_ATTEMPTS", True)

    received: list[dict] = []
    run = uuid.uuid4().hex[:8]  # the SQLite test DB keeps rows between runs

    async def fake_create(payload: dict) -> voice.VoiceServiceResult:
        received.append(payload)
        return voice.VoiceServiceResult(True, 202, {"voice_call_id": f"voice-retry-{run}-{len(received)}", "status": "queued"})

    async def no_simulator(**_kwargs):
        pytest.fail("a voice-platform call must not be retried through the simulator")

    monkeypatch.setattr(voice, "create_instant_call", fake_create)
    monkeypatch.setattr(lead_orchestrator, "execute_instant_lead_call", no_simulator)
    monkeypatch.setattr(plan_quota_service, "assert_org_can_place_calls", lambda db, org: {})

    first = _request({
        "name": "Ravi", "phone": "9876500011", "event_id": f"voice-retry-{run}",
        "consent_given": True, "consent_text": "Agreed on the phone",
    }).json()
    first_voice_id = first["voice_call_id"]

    # 1. The voice platform sends no event for an unanswered call: the worker reads it back.
    def fake_get_call(voice_call_id, after_seq=None, org_id=None):
        if voice_call_id != first_voice_id:
            return voice.VoiceServiceResult(False, 503, {}, "not this test's call")
        assert org_id == ORG
        return voice.VoiceServiceResult(True, 200, {"status": "no-answer", "outcome": "no-answer", "final": True})

    monkeypatch.setattr(voice, "get_call", fake_get_call)
    queue.sync_unfinished_voice_calls()

    db = SessionLocal()
    try:
        original = db.query(CallSession).filter(CallSession.id == first["call_id"]).first()
        assert original.status == "NO-ANSWER"
        orig_form_id = original.form_submission_id

        # 2. The retry policy schedules it, then the worker runs the job.
        queue.schedule_eligible_auto_retries(db, ORG)
        job = next(
            j for j in db.query(CallJob).filter(CallJob.organization_id == ORG).all()
            if (j.payload or {}).get("original_call_id") == original.id
        )
        assert job.status == "QUEUED"
        job.status = "RUNNING"
        db.commit()
        job_id = job.id
    finally:
        db.close()

    asyncio.run(queue.process_job(job_id))

    # 3. The retry went to the voice platform with consent, as a new call in the same chain.
    assert len(received) == 2
    retry_payload = received[1]
    assert retry_payload["phone"] == "+919876500011"
    assert retry_payload["consent"]["given"] is True
    db = SessionLocal()
    try:
        job = db.query(CallJob).filter(CallJob.id == job_id).first()
        assert job.status == "COMPLETED", job.last_error
        retry_call = db.query(CallSession).filter(CallSession.id == job.call_session_id).first()
        assert retry_call.id == retry_payload["crm_call_id"]
        assert retry_call.voice_call_id == f"voice-retry-{run}-2"
        assert retry_call.original_call_id == first["call_id"]
        assert retry_call.retry_attempt == 1 and retry_call.retry_source == "AUTOMATIC"
        assert retry_call.form_submission_id == orig_form_id
    finally:
        db.close()


def test_website_api_lead_is_called_through_instant_call_auto(monkeypatch):
    """monkey.com form -> POST /public/leads -> CRM lead -> Instant Call Auto job -> voice platform call."""
    import asyncio
    import uuid

    from app.models.models import Application, CallJob, CallSession, Lead
    from app.services import call_queue_service as queue
    from app.services import plan_quota_service
    from app.services.api_key_service import create_api_key

    run = uuid.uuid4().hex[:8]  # the SQLite test DB keeps rows between runs
    org_id = f"org_web_{run}"
    db = SessionLocal()
    try:
        db.add(Organization(
            id=org_id, name="Monkey Homes", slug=f"monkey-homes-{run}",
            auto_call_new_leads=True, auto_call_delay_seconds=0,
        ))
        db.commit()
        _, raw_key = create_api_key(db, org_id, "monkey.com form", key_type="publishable", allowed_origins=["https://monkey.com"])
    finally:
        db.close()

    placed: list[dict] = []

    async def fake_create(payload: dict) -> voice.VoiceServiceResult:
        placed.append(payload)
        return voice.VoiceServiceResult(True, 202, {"voice_call_id": f"voice-web-{run}", "status": "queued"})

    monkeypatch.setattr(voice, "create_instant_call", fake_create)
    monkeypatch.setattr(plan_quota_service, "assert_org_can_place_calls", lambda db, org: {})
    phone_digits = f"98{int(run, 16) % 10**8:08d}"

    def submit(body: dict, key: str = raw_key):
        return client.post(
            "/api/v1/public/leads",
            headers={"X-Api-Key": key, "Origin": "https://monkey.com"},
            json=body,
        )

    form = {
        "full_name": "Ravi Kumar", "mobile": phone_digits, "email": "ravi@example.test",
        "message": "3BHK near Kokapet", "budget": "85 lakh", "preferred_floor": "5",
        "consent_given": True, "consent_text": "I agree to an AI call from Monkey Homes",
    }

    # Wrong key: rejected, nothing stored.
    assert submit(form, key="plk_pub_wrong_key_0000000000").status_code == 401

    res = submit(form)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["call"]["status"] == "QUEUED"

    db = SessionLocal()
    try:
        lead = db.query(Lead).filter(Lead.id == body["lead_id"]).first()
        assert lead.organization_id == org_id
        assert lead.phone == f"+91{phone_digits}" and lead.name == "Ravi Kumar"
        assert lead.requirement == "3BHK near Kokapet"
        assert lead.custom_fields["budget"] == "85 lakh" and lead.custom_fields["preferred_floor"] == "5"
        job = db.query(CallJob).filter(CallJob.lead_id == lead.id).one()
        assert job.call_source == "INSTANT_AUTO" and job.status == "QUEUED"
        job.status = "RUNNING"  # what claim_next_jobs does
        db.commit()
        job_id = job.id
    finally:
        db.close()

    asyncio.run(queue.process_job(job_id))

    # The call went through Instant Call to the voice platform, with the form's consent.
    assert len(placed) == 1
    assert placed[0]["phone"] == f"+91{phone_digits}"
    assert placed[0]["consent"]["text"] == "I agree to an AI call from Monkey Homes"
    db = SessionLocal()
    try:
        job = db.query(CallJob).filter(CallJob.id == job_id).first()
        assert job.status == "COMPLETED", job.last_error
        call = db.query(CallSession).filter(CallSession.id == job.call_session_id).first()
        assert call.call_source == "INSTANT_AUTO"  # listed under Instant Call -> Auto
        assert call.organization_id == org_id and call.lead_id == body["lead_id"]
        assert call.voice_call_id == f"voice-web-{run}"
        submission = db.query(Application).filter(Application.id == call.form_submission_id).first()
        assert submission.form_data["budget"] == "85 lakh"
        assert db.query(Lead).filter(Lead.organization_id == org_id).count() == 1  # no duplicate lead
    finally:
        db.close()

    # Same visitor again is a new enquiry record, and it queues its own call.
    again = submit({**form, "message": "Also 2BHK"})
    assert again.status_code == 201
    assert again.json()["lead_id"] != body["lead_id"]
    assert again.json()["call"]["status"] == "QUEUED"
    db = SessionLocal()
    try:
        assert db.query(CallJob).filter(CallJob.organization_id == org_id).count() == 2
        original = db.query(Lead).filter(Lead.id == body["lead_id"]).first()
        assert original is not None and original.requirement == "3BHK near Kokapet"
    finally:
        db.close()

    # A later API submission still dials immediately as its own first attempt.
    db = SessionLocal()
    try:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        org.auto_call_new_leads = False
        db.commit()
    finally:
        db.close()
    other_phone = f"97{int(run, 16) % 10**8:08d}"
    off = submit({**form, "mobile": other_phone})
    assert off.status_code == 201 and off.json()["call"]["status"] == "QUEUED"
    db = SessionLocal()
    try:
        assert db.query(CallJob).filter(CallJob.organization_id == org_id).count() == 3
    finally:
        db.close()


def test_instant_call_records_whatsapp_consent_on_an_existing_lead(monkeypatch):
    import uuid

    from app.models.models import Lead
    from app.services.project_service import ensure_default_project

    run = uuid.uuid4().hex[:8]  # the SQLite test DB keeps rows between runs
    phone = f"+9196{int(run, 16) % 10**8:08d}"
    db = SessionLocal()
    try:
        _token()  # creates the test org
        default_proj = ensure_default_project(db, ORG)
        db.add(Lead(id=f"lead_old_{run}", organization_id=ORG, project_id=default_proj.id, name="Old Lead", phone=phone, custom_fields={}))
        db.commit()
    finally:
        db.close()

    async def fake_create(payload: dict) -> voice.VoiceServiceResult:
        return voice.VoiceServiceResult(True, 202, {"voice_call_id": f"voice-consent-{run}", "status": "queued"})

    monkeypatch.setattr(voice, "create_instant_call", fake_create)
    res = _request({
        "name": "Old Lead", "phone": phone, "event_id": f"consent-{run}", "consent_given": True,
        "consent_text": "Agreed to a call and post-call WhatsApp messages",
    })
    assert res.status_code == 200, res.text

    db = SessionLocal()
    try:
        lead = db.query(Lead).filter(Lead.id == f"lead_old_{run}").first()
        assert lead.custom_fields["messaging_consent"] is True
        assert lead.custom_fields["consent_text"] == "Agreed to a call and post-call WhatsApp messages"
    finally:
        db.close()


def test_enquiry_calls_create_new_records_without_damaging_old_records(monkeypatch):
    """Repeated enquiries/calls for the same phone create new records and never overwrite old ones."""
    import asyncio
    import uuid

    from app.models.models import CallJob, CallSession, Lead
    from app.services import call_queue_service as queue
    from app.services import plan_quota_service
    from app.services.api_key_service import create_api_key

    run = uuid.uuid4().hex[:8]
    org_id = f"org_enq_iso_{run}"
    user_id = f"usr_enq_iso_{run}"
    email = f"enq-iso-{run}@example.test"
    db = SessionLocal()
    try:
        db.add(Organization(
            id=org_id,
            name=f"Enquiry Iso {run}",
            slug=f"enq-iso-{run}",
            auto_call_new_leads=True,
            auto_call_delay_seconds=0,
            is_access_approved=True,
            status="ACTIVE",
            platform_permissions={"billing_type": "PAYG", "website_integrations": True},
        ))
        db.add(User(
            id=user_id,
            organization_id=org_id,
            name="Enquiry Admin",
            email=email,
            role="ADMIN",
            password_hash=hash_password("unused"),
            must_change_password=False,
            status="ACTIVE",
        ))
        db.commit()
        _, pub_key = create_api_key(db, org_id, "website form", key_type="publishable", allowed_origins=["https://enq.example"])
        _, sec_key = create_api_key(db, org_id, "server form", key_type="secret")
    finally:
        db.close()

    token = create_access_token(
        user_id=user_id,
        email=email,
        organization_id=org_id,
        role="ADMIN",
        must_change_password=False,
    )
    auth_headers = {"Authorization": f"Bearer {token}"}

    call_seq = 0

    async def fake_create(payload: dict) -> voice.VoiceServiceResult:
        nonlocal call_seq
        call_seq += 1
        return voice.VoiceServiceResult(True, 202, {"voice_call_id": f"voice-enq-{run}-{call_seq}", "status": "queued"})

    monkeypatch.setattr(voice, "create_instant_call", fake_create)
    monkeypatch.setattr(plan_quota_service, "assert_org_can_place_calls", lambda db, org: {})
    phone_digits = f"95{int(run, 16) % 10**8:08d}"

    # 1. Two public website enquiries with the same phone but different names/requirements
    res1 = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": pub_key, "Origin": "https://enq.example"},
        json={"name": "Ananya", "phone": phone_digits, "requirement": "2BHK East", "consent_given": True},
    )
    assert res1.status_code == 201, res1.text
    lead1_id = res1.json()["lead_id"]

    res2 = client.post(
        "/api/v1/public/leads",
        headers={"X-Api-Key": pub_key, "Origin": "https://enq.example"},
        json={"name": "Sita", "phone": phone_digits, "requirement": "3BHK West", "consent_given": True},
    )
    assert res2.status_code == 201, res2.text
    lead2_id = res2.json()["lead_id"]
    assert lead2_id != lead1_id

    # Process both queued jobs
    db = SessionLocal()
    try:
        jobs = db.query(CallJob).filter(CallJob.organization_id == org_id).order_by(CallJob.created_at.asc()).all()
        assert len(jobs) == 2
        for j in jobs:
            j.status = "RUNNING"
        db.commit()
        job_ids = [j.id for j in jobs]
    finally:
        db.close()

    for jid in job_ids:
        asyncio.run(queue.process_job(jid))

    # 2. A third enquiry via /api/v1/applications/submit with the same phone & a third name
    res3 = client.post(
        "/api/v1/applications/submit",
        headers={"X-API-Key": sec_key},
        json={
            "customer_name": "Raju",
            "phone": phone_digits,
            "form_name": "Villa Enquiry",
            "form_data": {"requirement": "4BHK Villa"},
            "auto_call": True,
        },
    )
    assert res3.status_code == 200, res3.text
    app3_id = res3.json()["application_id"]

    # 3. A Quick Call (manual_entry) to the same phone with a fourth name
    res_quick = client.post(
        "/api/v1/leads/instant-call",
        headers=auth_headers,
        json={
            "name": "Kiran",
            "phone": phone_digits,
            "lead_context": "Quick follow up",
            "call_source": "INSTANT_AUTO",
            "call_type": "manual_entry",
            "platform_source": "Manual Lead Entry",
            "event_id": f"quick-{run}",
            "consent_given": True,
        },
    )
    assert res_quick.status_code == 200, res_quick.text

    # 4. Click Call again on Enquiry 1 (Ananya), passing lead_id and previous_call_id
    recent_before = client.get("/api/v1/api-keys/recent-submissions", headers=auth_headers)
    assert recent_before.status_code == 200, recent_before.text
    by_id = {row["id"]: row for row in recent_before.json()}
    assert set([lead1_id, lead2_id, app3_id]).issubset(by_id.keys())
    ananya_prev = by_id[lead1_id]["attempts"][-1]["id"]

    res_redial = client.post(
        "/api/v1/leads/instant-call",
        headers=auth_headers,
        json={
            "name": "Ananya",
            "phone": phone_digits,
            "lead_id": lead1_id,
            "lead_context": "2BHK East",
            "call_source": "INSTANT_AUTO",
            "call_type": "form_submission",
            "platform_source": "Website Form",
            "previous_call_id": ananya_prev,
            "event_id": f"form_call_{lead1_id}_{run}",
            "consent_given": True,
        },
    )
    assert res_redial.status_code == 200, res_redial.text

    # Verify all 3 enquiry rows retain their exact names, phones, and isolated attempt counts
    recent_after = client.get("/api/v1/api-keys/recent-submissions", headers=auth_headers)
    assert recent_after.status_code == 200, recent_after.text
    after_by_id = {row["id"]: row for row in recent_after.json()}
    assert after_by_id[lead1_id]["name"] == "Ananya"
    assert after_by_id[lead1_id]["requirement"] == "2BHK East"
    assert len(after_by_id[lead1_id]["attempts"]) == 2
    assert after_by_id[lead2_id]["name"] == "Sita"
    assert after_by_id[lead2_id]["requirement"] == "3BHK West"
    assert len(after_by_id[lead2_id]["attempts"]) == 1
    assert after_by_id[app3_id]["name"] == "Raju"
    assert len(after_by_id[app3_id]["attempts"]) == 1

    db = SessionLocal()
    try:
        all_leads = db.query(Lead).filter(Lead.organization_id == org_id).all()
        assert len(all_leads) == 4
        assert sorted(l.name for l in all_leads) == ["Ananya", "Kiran", "Raju", "Sita"]
    finally:
        db.close()

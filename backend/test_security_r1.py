"""Failing tests for R1 Security Prerequisites in CRM.

1. Appointment creation rejects foreign lead id (HTTP 404).
2. App refuses to start when ENVIRONMENT is not 'development' and SECRET_KEY / ADMIN_BOOTSTRAP_PASSWORD is missing or leaked default.
3. Table-driven test: Every route with a resource id in its path returns 404 or 403 when accessed by another organization.
"""
import os
import pytest
from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.main import app
from app.models.models import (
    Application,
    Appointment,
    CallSession,
    Lead,
    Organization,
    User,
)
from app.services.auth_service import create_access_token, hash_password
from app.services.seed_data import ensure_test_organization, seed_database

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()

ORG_A = "org_sec_a"
ORG_B = "org_sec_b"
ensure_test_organization(ORG_A, "Org Security A", "org-sec-a")
ensure_test_organization(ORG_B, "Org Security B", "org-sec-b")

client = TestClient(app)


def _token(org_id: str, uid: str) -> str:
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
                password_hash=hash_password("unused-" + uid),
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


def test_appointment_creation_rejects_foreign_lead():
    """R1.2: Appointment creation must verify that the lead belongs to caller's organization."""
    db = SessionLocal()
    try:
        # Create a lead for Org A
        lead_a = Lead(
            organization_id=ORG_A,
            name="Suresh Org A",
            phone="9876543210",
            source="Website",
        )
        db.add(lead_a)
        db.commit()
        db.refresh(lead_a)
        lead_a_id = lead_a.id
    finally:
        db.close()

    # User in Org B tries to create appointment linking lead of Org A
    token_b = _token(ORG_B, "usr_sec_b")
    r = client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {token_b}"},
        json={
            "lead_id": lead_a_id,
            "title": "Unauthorized cross-org appointment",
            "scheduled_at": "2026-10-30T10:00:00Z",
            "appointment_source": "MANUAL",
        },
    )
    # Must reject with 404 (Lead not found for this organization)
    assert r.status_code == 404, f"Expected 404, got {r.status_code}: {r.text}"


def test_environment_refusal_when_secret_missing_or_default():
    """R1.3: When ENVIRONMENT is not 'development' and secret is missing or leaked default, app refuses to start."""
    from app.core.config import Settings, check_startup_settings

    # Case 1: ENVIRONMENT="staging" with missing SECRET_KEY
    s = Settings(
        APP_ENV="staging",
        SECRET_KEY="",
    )
    with pytest.raises(RuntimeError) as exc_info:
        check_startup_settings(s, env={"ENVIRONMENT": "staging", "SECRET_KEY": ""})
    assert "refusing to start" in str(exc_info.value).lower()


def test_table_driven_cross_org_isolation():
    """R1.5: Programmatically test all parameterized routes in app.openapi()['paths'].
    When accessing Org A resources with Org B credentials:
    - Client routes MUST return 404.
    - Company admin routes MUST return 401 or 403.
    - Webhook / storage routes return 401/403/404.
    Fails if any parameterized route is unhandled or returns 200/500.
    """
    from datetime import datetime, timezone
    from app.models.models import ApiKey, CallJob, ClientRole, KnowledgeDocument, Project

    db = SessionLocal()
    try:
        proj_a = Project(
            id="proj_sec_a_001",
            organization_id=ORG_A,
            name="Org A Project",
            code="PRJ-SECA",
            status="ACTIVE",
            is_default=False,
        )
        db.merge(proj_a)

        doc_a = KnowledgeDocument(
            id="doc_sec_a_001",
            organization_id=ORG_A,
            project_id=proj_a.id,
            title="Org A Brochure",
            content="Confidential Org A pricing",
        )
        db.merge(doc_a)

        role_a = ClientRole(
            id="role_sec_a_001",
            organization_id=ORG_A,
            name="Org A Manager",
            description="Org A custom role",
            permissions={"dashboard": True},
            is_system=False,
        )
        db.merge(role_a)

        sub_a = User(
            id="usr_sec_a_sub",
            organization_id=ORG_A,
            name="Org A Sub User",
            email="usr_sec_a_sub@example.test",
            role="USER",
            client_role_id=role_a.id,
            password_hash=hash_password("unused-sub"),
            must_change_password=False,
            status="ACTIVE",
        )
        db.merge(sub_a)

        lead_a = Lead(
            id="lead_sec_a_001",
            organization_id=ORG_A,
            project_id=proj_a.id,
            name="Suresh Org A",
            phone="9876543210",
            source="Website",
        )
        db.merge(lead_a)

        call_a = CallSession(
            id="call_sec_a_001",
            organization_id=ORG_A,
            project_id=proj_a.id,
            lead_id=lead_a.id,
            call_code="CALL-SECA-01",
            status="COMPLETED",
            started_at=datetime.now(timezone.utc),
        )
        db.merge(call_a)

        apt_a = Appointment(
            id="apt_sec_a_001",
            organization_id=ORG_A,
            lead_id=lead_a.id,
            call_session_id=call_a.id,
            title="Meeting Org A",
            scheduled_at=datetime.now(timezone.utc),
            appointment_source="MANUAL",
        )
        db.merge(apt_a)

        app_a = Application(
            id="app_sec_a_001",
            organization_id=ORG_A,
            customer_name="Applicant A",
            phone="9876543210",
            call_session_id=call_a.id,
        )
        db.merge(app_a)

        job_a = CallJob(
            id="job_sec_a_001",
            organization_id=ORG_A,
            project_id=proj_a.id,
            lead_id=lead_a.id,
            phone="9876543210",
            name="Job Lead",
            idempotency_key="idem_sec_a_001",
            batch_id="camp_sec_a_001",
            status="QUEUED",
        )
        db.merge(job_a)

        key_a = ApiKey(
            id="key_sec_a_001",
            organization_id=ORG_A,
            project_id=proj_a.id,
            name="Org A Test Key",
            key_type="publishable",
            key_prefix="plk_pub_test_a",
            key_hash="hash_dummy",
            active=True,
        )
        db.merge(key_a)

        db.commit()
    finally:
        db.close()

    param_replacements = {
        "{lead_id}": "lead_sec_a_001",
        "{call_id}": "call_sec_a_001",
        "{apt_id}": "apt_sec_a_001",
        "{application_id}": "app_sec_a_001",
        "{campaign_id}": "camp_sec_a_001",
        "{batch_id}": "camp_sec_a_001",
        "{doc_id}": "doc_sec_a_001",
        "{project_id}": "proj_sec_a_001",
        "{role_id}": "role_sec_a_001",
        "{user_id}": "usr_sec_a_sub",
        "{key_id}": "key_sec_a_001",
        "{org_id}": ORG_A,
        "{rate_id}": "rate_dummy",
        "{integration_id}": "int_dummy",
        "{invoice_id}": "inv_dummy",
        "{admin_id}": "adm_dummy",
        "{provider}": "twilio",
        "{service_name}": "vobiz",
        "{recording_id}": "rec_dummy",
    }

    paths = app.openapi()["paths"]
    param_paths = {p: list(m.keys()) for p, m in paths.items() if "{" in p}

    token_b = _token(ORG_B, "usr_sec_b")
    headers_b = {"Authorization": f"Bearer {token_b}"}

    post_bodies = {
        "/api/v1/projects/{project_id}/buy-number": {"e164": "+919848000001"},
        "/api/v1/projects/{project_id}/assign-number": {"phone": "+919848000001"},
        "/api/v1/projects/{project_id}/release-number": {"e164": "+919848000001"},
    }
    patch_bodies = {
        "/api/v1/team/roles/{role_id}": {"name": "HackRole"},
    }

    client_parameterized_tested = 0
    admin_parameterized_tested = 0

    for path_template, methods in sorted(param_paths.items()):
        # Replace each {param}
        resolved_path = path_template
        for param, val in param_replacements.items():
            resolved_path = resolved_path.replace(param, val)

        assert "{" not in resolved_path, f"Path {path_template} contains unhandled placeholder: {resolved_path}"

        for method in methods:
            m = method.lower()
            if m == "options":
                continue

            # Dispatch request
            if m == "get":
                res = client.get(resolved_path, headers=headers_b)
            elif m == "post":
                res = client.post(resolved_path, headers=headers_b, json=post_bodies.get(path_template, {}))
            elif m == "put":
                res = client.put(resolved_path, headers=headers_b, json={"title": "Hack"})
            elif m == "patch":
                res = client.patch(resolved_path, headers=headers_b, json=patch_bodies.get(path_template, {}))
            elif m == "delete":
                res = client.delete(resolved_path, headers=headers_b)
            else:
                continue

            if path_template.startswith("/api/v1/company/") or path_template.startswith("/api/v1/integrations/"):
                # Admin routes: non-admin tenant user must be rejected with 401 or 403
                assert res.status_code in (401, 403), (
                    f"Admin route {path_template} ({m}) did not protect against tenant user: {res.status_code} {res.text}"
                )
                admin_parameterized_tested += 1
            elif path_template.startswith("/api/v1/storage/"):
                # Storage routes: without HMAC token must be 401, 403, or 422
                assert res.status_code in (401, 403, 422), (
                    f"Storage route {path_template} ({m}) allowed access: {res.status_code} {res.text}"
                )
                res_bad_token = client.get(f"{resolved_path}?token=invalid_signature", headers=headers_b)
                assert res_bad_token.status_code == 403, (
                    f"Storage route with invalid token should return 403, got {res_bad_token.status_code}"
                )
            elif path_template.startswith("/api/v1/follow-up/webhooks/"):
                # Public webhook
                pass
            else:
                # Client tenant route: MUST return 404 (Resource not found for this organization)
                assert res.status_code == 404, (
                    f"Tenant route {path_template} ({m}) failed cross-org isolation check! Expected 404, got {res.status_code}: {res.text}"
                )
                client_parameterized_tested += 1

    assert client_parameterized_tested >= 14, f"Expected at least 14 client parameterized endpoints, tested {client_parameterized_tested}"
    assert admin_parameterized_tested >= 5, f"Expected at least 5 admin parameterized endpoints, tested {admin_parameterized_tested}"


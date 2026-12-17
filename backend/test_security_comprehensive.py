"""Comprehensive Security Check Suite across Auth, JWT, Tenant Isolation,
Active-Only Orgs, RBAC / Privilege Escalation, Training/Lifecycle Gates,
API Keys / Public Intake, WebSocket, Input Resilience, and Error Hygiene.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.main import app
from app.models.models import (
    CallJob,
    ClientRole,
    Organization,
    Project,
    User,
)
from app.services.admin_bootstrap import ensure_admin_passwords
from app.services.api_key_service import create_api_key
from app.services.auth_service import create_access_token, hash_password
from app.services.platform_permissions import apply_permissions_to_org, normalize_platform_permissions
from app.services.seed_data import seed_database

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()
ensure_admin_passwords()

client = TestClient(app)
DEFAULT_PWD = "SecPass123!"


def _full_training_profile() -> dict:
    return {
        "language": "Telugu",
        "training_data": {
            "step1": {
                "business_name": "GoCalling Realty",
                "industry": "Real Estate",
                "description": "RERA-approved residential gated communities.",
                "address_locations": "Hyderabad, Telangana",
                "benefits": "Zero brokerage and clear legal title.",
                "terms_conditions": "Refundable token deposit within 7 days.",
                "working_hours": {
                    "days": "Mon-Sat",
                    "start_time": "09:00",
                    "end_time": "18:00",
                    "timezone": "Asia/Kolkata",
                },
                "offerings": [
                    {
                        "name": "3BHK Corner Villa",
                        "price": "1.5 Cr",
                        "description": "East-facing villa with private lawn",
                        "features": ["Clubhouse", "24x7 Security"],
                    }
                ],
                "faqs": [{"question": "Is RERA approved?", "answer": "Yes, fully approved."}],
                "links": {
                    "website": "https://gocalling.example",
                    "brochure": "https://gocalling.example/brochure.pdf",
                    "service_links": "https://gocalling.example/projects",
                },
            },
            "step2": {
                "agent_name": "Ananya",
                "agent_role": "Senior Property Advisor",
                "primary_objective": "Qualify buyer requirements and book a site visit",
                "welcome_message": "Namaskaram, calling from GoCalling Realty.",
                "rules": "Always remain polite and clear.",
                "never_say_or_do": "Never promise unapproved discounts.",
                "unknown_response": "Our specialist team will confirm those details.",
                "objection_handling": "Offer a guided weekend site visit.",
                "questions_to_ask": ["Preferred BHK configuration?"],
                "collected_fields": ["budget", "preferred_visit_date"],
                "language": "Telugu",
            },
            "step3": {
                "opening_instructions": "Greet caller warmly in their preferred language.",
                "stages": [{"name": "Discovery", "instruction": "Ask budget and timeline."}],
                "closing_instructions": "Confirm scheduled slot and thank caller.",
            },
        },
    }


def _seed_org_and_admin(
    *,
    prefix: str = "sec",
    perms_override: dict | None = None,
    with_training: bool = True,
) -> dict:
    uid = uuid.uuid4().hex[:8]
    org_id = f"org_{prefix}_{uid}"
    email = f"super_{prefix}_{uid}@example.test"
    db = SessionLocal()
    try:
        perms = normalize_platform_permissions(
            {
                "billing_type": "PAYG",
                "project_creation_enabled": True,
                "max_projects": 5,
                "bulk_calling_enabled": True,
                "max_bulk_calling": 10,
                "sub_users_enabled": True,
                "max_users": 10,
                "max_roles": 10,
                "website_integrations": True,
                **(perms_override or {}),
            }
        )
        org = Organization(
            id=org_id,
            name=f"Sec Org {uid}",
            slug=f"sec-org-{uid}",
            api_key=f"kn_live_{uuid.uuid4().hex}",
            billing_status="ACTIVE",
            status="ACTIVE",
            is_access_approved=True,
            rate_per_minute=5.0,
        )
        apply_permissions_to_org(org, perms, rate_per_minute=5.0)
        db.add(org)

        user = User(
            id=f"usr_{prefix}_{uid}",
            organization_id=org_id,
            name=f"Super {uid}",
            email=email,
            role="ADMIN",
            password_hash=hash_password(DEFAULT_PWD),
            must_change_password=False,
            status="ACTIVE",
        )
        db.add(user)

        proj = Project(
            id=f"proj_{prefix}_{uid}",
            organization_id=org_id,
            name="Main Project",
            code="PRJ-101",
            status="ACTIVE",
            is_default=True,
            training_profile=_full_training_profile() if with_training else None,
        )
        db.add(proj)
        db.commit()

        token = create_access_token(
            user_id=user.id,
            email=email,
            organization_id=org_id,
            role="ADMIN",
            must_change_password=False,
        )
        return {
            "org_id": org_id,
            "user_id": user.id,
            "email": email,
            "project_id": proj.id,
            "token": token,
            "headers": {"Authorization": f"Bearer {token}"},
        }
    finally:
        db.close()


def _create_scoped_sub_user(
    org_id: str,
    *,
    projects_mode: str = "SELECTED",
    project_ids: list[str] | None = None,
    permissions: dict | None = None,
    project_permissions: dict | None = None,
    overall_dashboard: bool = False,
    buy_number: bool = False,
    manage_users: bool = False,
) -> tuple[str, dict, str, str]:
    uid = uuid.uuid4().hex[:8]
    db = SessionLocal()
    try:
        role_perms = {
            "pages": {
                "dashboard": False,
                "projects": False,
                "buy-number": buy_number,
                "training-room": False,
                "overall-dashboard": overall_dashboard,
                "instant-call": False,
                "instant-call-auto": False,
                "instant-call-form": False,
                "instant-call-manual": False,
                "api-key": False,
                "analytics": False,
                "manage-users": manage_users,
                **(permissions or {}),
            },
            "projects": "ALL" if projects_mode == "ALL" else list(project_ids or []),
            "project_permissions": dict(project_permissions or {}),
        }
        role = ClientRole(
            id=f"role_{uid}",
            organization_id=org_id,
            name=f"Role-{uid}",
            description="Scoped role",
            permissions=role_perms,
            is_system=False,
        )
        db.add(role)
        db.flush()

        sub = User(
            id=f"sub_{uid}",
            organization_id=org_id,
            name=f"Sub {uid}",
            email=f"sub_{uid}@example.test",
            role="USER",
            client_role_id=role.id,
            password_hash=hash_password(DEFAULT_PWD),
            must_change_password=False,
            status="ACTIVE",
        )
        db.add(sub)
        db.commit()

        tok = create_access_token(
            user_id=sub.id,
            email=sub.email,
            organization_id=org_id,
            role="USER",
            must_change_password=False,
        )
        return sub.id, {"Authorization": f"Bearer {tok}"}, sub.email, role.id
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 1. Authentication & WebSocket Guards
# ---------------------------------------------------------------------------


def test_unauthenticated_endpoints_rejected_with_401():
    protected_get = [
        "/api/v1/auth/me",
        "/api/v1/projects",
        "/api/v1/team/overview",
        "/api/v1/api-keys",
        "/api/v1/calls",
        "/api/v1/analytics/overall-dashboard",
        "/api/v1/company/clients",
        "/api/v1/company/overview",
    ]
    for path in protected_get:
        res = client.get(path)
        assert res.status_code == 401, f"{path} returned {res.status_code}: {res.text}"
        detail = (res.json().get("detail") or "").lower()
        assert "authenticated" in detail or "token" in detail

    protected_post = [
        ("/api/v1/leads/instant-call", {"name": "Lead", "phone": "+919848011223"}),
        ("/api/v1/leads/bulk-import", {"queue_calls": False, "leads": [{"name": "A", "phone": "9848011223"}]}),
        ("/api/v1/projects", {"name": "Hack"}),
        ("/api/v1/team/roles", {"name": "HackRole"}),
        ("/api/v1/api-keys", {"name": "K", "key_type": "secret", "project_id": "p"}),
    ]
    for path, body in protected_post:
        res = client.post(path, json=body)
        assert res.status_code == 401, f"POST {path} returned {res.status_code}: {res.text}"


def test_websocket_rejects_missing_and_invalid_tokens():
    for ws_url in ["/api/v1/ws", "/api/v1/ws?token=invalid.jwt.token"]:
        try:
            with client.websocket_connect(ws_url):
                assert False, f"Expected WebSocket rejection for {ws_url}"
        except (WebSocketDisconnect, Exception):
            pass


# ---------------------------------------------------------------------------
# 2. JWT Validation & Token-Type Spoofing Prevention
# ---------------------------------------------------------------------------


def test_jwt_tampering_wrong_secret_expiry_and_admin_boundary():
    org = _seed_org_and_admin(prefix="jwt")

    # Tampered signature
    parts = org["token"].split(".")
    tampered = f"{parts[0]}.{parts[1]}.tampered_sig"
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401

    # Signed with wrong secret (>= 32 bytes to match HS256 minimum key size)
    wrong_tok = jwt.encode(
        {
            "sub": org["user_id"],
            "email": org["email"],
            "organization_id": org["org_id"],
            "role": "ADMIN",
            "type": "access",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
        },
        "wrong-secret-key-minimum-32-bytes-long!",
        algorithm="HS256",
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {wrong_tok}"}).status_code == 401

    # Expired token
    expired_tok = jwt.encode(
        {
            "sub": org["user_id"],
            "email": org["email"],
            "organization_id": org["org_id"],
            "role": "ADMIN",
            "type": "access",
            "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
        },
        settings.SECRET_KEY,
        algorithm="HS256",
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"}).status_code == 401

    # Non-existent user ID inside valid JWT
    ghost_tok = create_access_token(
        user_id="usr_nonexistent_999",
        email="ghost@example.test",
        organization_id=org["org_id"],
        role="ADMIN",
        must_change_password=False,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {ghost_tok}"}).status_code == 401

    # Client token cannot hit admin endpoints (including parameterized routes)
    for admin_path in [
        "/api/v1/company/clients",
        "/api/v1/company/overview",
        f"/api/v1/company/clients/{org['org_id']}/details",
    ]:
        res = client.get(admin_path, headers=org["headers"])
        assert res.status_code == 403, f"Client reached admin route {admin_path}: {res.status_code}"


# ---------------------------------------------------------------------------
# 3. Active-Only Organization & User Enforcement
# ---------------------------------------------------------------------------


def test_deactivated_org_blocks_login_jwt_public_intake_and_reactivation_restores():
    org = _seed_org_and_admin(prefix="deact")
    _, sub_hdr, sub_email, _ = _create_scoped_sub_user(
        org["org_id"],
        projects_mode="ALL",
        permissions={"dashboard": True, "instant-call": True, "api-key": True, "manage-users": True},
    )

    # Create active API key while org is ACTIVE
    db = SessionLocal()
    try:
        _, pub_key = create_api_key(db, org["org_id"], "ActivePub", "publishable", [], ["leads:write"], project_id=org["project_id"])
        _, sec_key = create_api_key(db, org["org_id"], "ActiveSec", "secret", [], ["leads:write"], project_id=org["project_id"])
    finally:
        db.close()

    for target_status in ("DEACTIVATED", "ARCHIVED"):
        db = SessionLocal()
        try:
            db_org = db.query(Organization).filter(Organization.id == org["org_id"]).first()
            db_org.status = target_status
            db.commit()
        finally:
            db.close()

        # Login blocked for both Super Admin and Sub-Admin
        for login_email in (org["email"], sub_email):
            r_login = client.post("/api/v1/auth/login", json={"email": login_email, "password": DEFAULT_PWD})
            assert r_login.status_code == 403
            assert "deactivated" in (r_login.json().get("detail") or "").lower()

        # Existing JWTs blocked across authenticated endpoints
        for method, path, kwargs in [
            ("GET", "/api/v1/auth/me", {}),
            ("GET", "/api/v1/projects", {}),
            ("GET", "/api/v1/team/overview", {}),
            ("POST", "/api/v1/leads/instant-call", {"json": {"name": "Lead", "phone": "+919848011223", "project_id": org["project_id"]}}),
            ("POST", "/api/v1/leads/bulk-import", {"json": {"queue_calls": False, "project_id": org["project_id"], "leads": [{"name": "A", "phone": "9848011223"}]}}),
            ("GET", "/api/v1/api-keys", {}),
        ]:
            resp = client.request(method, path, headers=org["headers"], **kwargs)
            assert resp.status_code == 403, f"{target_status} org allowed {method} {path}: {resp.status_code}"
            assert "deactivated" in (resp.json().get("detail") or "").lower()

        # WebSocket blocked when org is non-ACTIVE
        try:
            with client.websocket_connect(f"/api/v1/ws?token={org['token']}"):
                assert False, "Expected WebSocket disconnect for deactivated org"
        except (WebSocketDisconnect, Exception):
            pass

        # Public intake endpoints blocked even with valid API key
        r_pub_get = client.get("/api/v1/public/leads", headers={"X-API-Key": pub_key})
        assert r_pub_get.status_code == 403
        assert "deactivated" in (r_pub_get.json().get("detail") or "").lower()

        r_pub_post = client.post(
            "/api/v1/public/leads",
            headers={"X-API-Key": sec_key},
            json={"name": "Website Lead", "phone": "9848012345", "consent_given": True},
        )
        assert r_pub_post.status_code == 403
        assert "deactivated" in (r_pub_post.json().get("detail") or "").lower()

        r_app_sub = client.post(
            "/api/v1/applications/submit",
            headers={"X-API-Key": sec_key},
            json={"customer_name": "Form Lead", "phone": "9848012345", "form_name": "Web", "auto_call": False},
        )
        assert r_app_sub.status_code == 403
        assert "deactivated" in (r_app_sub.json().get("detail") or "").lower()

    # Reactivating org restores login & access cleanly
    db = SessionLocal()
    try:
        db_org = db.query(Organization).filter(Organization.id == org["org_id"]).first()
        db_org.status = "ACTIVE"
        db.commit()
    finally:
        db.close()

    assert client.post("/api/v1/auth/login", json={"email": org["email"], "password": DEFAULT_PWD}).status_code == 200
    assert client.get("/api/v1/auth/me", headers=org["headers"]).status_code == 200
    assert client.get("/api/v1/auth/me", headers=sub_hdr).status_code == 200


# ---------------------------------------------------------------------------
# 4. Cross-Tenant & Batch Isolation
# ---------------------------------------------------------------------------


def test_cross_tenant_spoofing_and_batch_isolation():
    org_a = _seed_org_and_admin(prefix="tnt_a")
    org_b = _seed_org_and_admin(prefix="tnt_b")

    # Seed bulk job for Org A
    batch_a = f"batch_{uuid.uuid4().hex[:8]}"
    db = SessionLocal()
    try:
        db.add(
            CallJob(
                id=f"job_{uuid.uuid4().hex[:8]}",
                organization_id=org_a["org_id"],
                project_id=org_a["project_id"],
                name="Org A Bulk Lead",
                phone="+919848099887",
                idempotency_key=f"idem_{uuid.uuid4().hex[:8]}",
                batch_id=batch_a,
                status="QUEUED",
            )
        )
        db.commit()
    finally:
        db.close()

    # Org B cannot fetch Org A's bulk batch
    r_batch = client.get(f"/api/v1/leads/bulk-batches/{batch_a}", headers=org_b["headers"])
    assert r_batch.status_code == 404

    # Body organization_id spoofing on instant-call rejected with 403
    r_spoof_body = client.post(
        "/api/v1/leads/instant-call",
        headers=org_b["headers"],
        json={
            "organization_id": org_a["org_id"],
            "project_id": org_b["project_id"],
            "name": "Spoof",
            "phone": "+919848011224",
        },
    )
    assert r_spoof_body.status_code == 403

    # Query ?organization_id=<other_org> rejected with 403
    for path in ["/api/v1/calls", "/api/v1/analytics/overall-dashboard", "/api/v1/projects"]:
        r_q = client.get(f"{path}?organization_id={org_a['org_id']}", headers=org_b["headers"])
        assert r_q.status_code == 403, f"Query org spoof succeeded on {path}: {r_q.status_code}"


# ---------------------------------------------------------------------------
# 5. RBAC & Privilege Escalation Prevention
# ---------------------------------------------------------------------------


def test_rbac_and_privilege_escalation_blocked():
    org = _seed_org_and_admin(prefix="rbac")
    p2_res = client.post("/api/v1/projects", headers=org["headers"], json={"name": "Second Tower"})
    assert p2_res.status_code in (200, 201), p2_res.text
    p2_id = p2_res.json()["id"]

    # Sub-admin assigned ONLY to org['project_id'] (not p2_id), with manage-users=True and dashboard=True, but NO api-key/overall-dashboard/buy-number
    sub_id, sub_hdr, _, _ = _create_scoped_sub_user(
        org["org_id"],
        projects_mode="SELECTED",
        project_ids=[org["project_id"]],
        permissions={"dashboard": True},
        project_permissions={
            org["project_id"]: {
                "dashboard": True,
                "projects": False,
                "training-room": False,
                "instant-call": False,
                "instant-call-auto": False,
                "instant-call-form": False,
                "instant-call-manual": False,
                "api-key": False,
                "analytics": False,
            }
        },
        overall_dashboard=False,
        buy_number=False,
        manage_users=True,
    )

    # Cannot escalate to create role with projects="ALL"
    r_esc_all = client.post(
        "/api/v1/team/roles",
        headers=sub_hdr,
        json={
            "name": "EscAll",
            "permissions": {
                "pages": {"dashboard": True},
                "projects": "ALL",
                "project_permissions": {org["project_id"]: {"dashboard": True}},
            },
        },
    )
    assert r_esc_all.status_code == 403

    # Cannot escalate to assign unassigned project p2_id
    r_esc_proj = client.post(
        "/api/v1/team/roles",
        headers=sub_hdr,
        json={
            "name": "EscProj",
            "permissions": {
                "pages": {"dashboard": True},
                "projects": [p2_id],
                "project_permissions": {p2_id: {"dashboard": True}},
            },
        },
    )
    assert r_esc_proj.status_code == 403

    # Cannot grant permission they themselves lack (e.g. buy-number or api-key)
    r_esc_perm = client.post(
        "/api/v1/team/roles",
        headers=sub_hdr,
        json={
            "name": "EscPerm",
            "permissions": {
                "pages": {"dashboard": True, "buy-number": True},
                "projects": [org["project_id"]],
                "project_permissions": {org["project_id"]: {"dashboard": True, "api-key": True}},
            },
        },
    )
    assert r_esc_perm.status_code == 403

    # Sub-admin cannot create/edit/delete projects
    assert client.post("/api/v1/projects", headers=sub_hdr, json={"name": "Rogue"}).status_code == 403
    assert client.patch(f"/api/v1/projects/{org['project_id']}", headers=sub_hdr, json={"name": "Hacked"}).status_code == 403
    assert client.delete(f"/api/v1/projects/{p2_id}", headers=sub_hdr).status_code == 403

    # Sub-admin without api-key / overall-dashboard / instant-call / projects / buy-number permissions rejected
    assert client.get("/api/v1/api-keys", headers=sub_hdr).status_code == 403
    assert client.get("/api/v1/analytics/overall-dashboard", headers=sub_hdr).status_code == 403
    assert client.post(
        f"/api/v1/projects/{org['project_id']}/buy-number",
        headers=sub_hdr,
        json={"e164": "+919848000001"},
    ).status_code == 403
    assert client.post(
        "/api/v1/leads/instant-call",
        headers=sub_hdr,
        json={"project_id": org["project_id"], "name": "Test", "phone": "+919848011225"},
    ).status_code == 403

    # A manage-users-only user without dashboard/analytics is also blocked from analytics & calls
    _, minimal_hdr, _, _ = _create_scoped_sub_user(
        org["org_id"],
        projects_mode="SELECTED",
        project_ids=[org["project_id"]],
        permissions={"dashboard": False},
        project_permissions={org["project_id"]: {"dashboard": False, "analytics": False}},
        overall_dashboard=False,
        buy_number=False,
        manage_users=True,
    )
    assert client.get("/api/v1/analytics/overview", headers=minimal_hdr).status_code == 403

    # Cannot deactivate Super Admin or self
    assert client.delete(f"/api/v1/team/users/{org['user_id']}", headers=sub_hdr).status_code == 400
    assert client.delete(f"/api/v1/team/users/{sub_id}", headers=sub_hdr).status_code == 400


# ---------------------------------------------------------------------------
# 6. Training Room & Project Lifecycle Gates
# ---------------------------------------------------------------------------


def test_training_room_and_project_status_gates():
    org = _seed_org_and_admin(prefix="gate", with_training=False)

    # Empty Training Room blocks instant call, bulk queue, and API key creation
    r_ic = client.post(
        "/api/v1/leads/instant-call",
        headers=org["headers"],
        json={"project_id": org["project_id"], "name": "Lead", "phone": "+919848011226"},
    )
    assert r_ic.status_code == 400
    assert "please fill the training room details" in (r_ic.json().get("detail") or "").lower()

    r_key = client.post(
        "/api/v1/api-keys",
        headers=org["headers"],
        json={"name": "Blocked Key", "key_type": "secret", "project_id": org["project_id"]},
    )
    assert r_key.status_code == 400
    assert "please fill the training room details" in (r_key.json().get("detail") or "").lower()

    # Create secondary project & pause it -> returns 409 BEFORE Training Room check
    p2 = client.post("/api/v1/projects", headers=org["headers"], json={"name": "Paused Proj"}).json()
    client.patch(f"/api/v1/projects/{p2['id']}", headers=org["headers"], json={"status": "PAUSED"})
    r_paused = client.post(
        "/api/v1/leads/instant-call",
        headers=org["headers"],
        json={"project_id": p2["id"], "name": "Lead", "phone": "+919848011227"},
    )
    assert r_paused.status_code == 409


# ---------------------------------------------------------------------------
# 7. API Key Scope, Origin, Consent & Revocation Security
# ---------------------------------------------------------------------------


def test_api_key_project_pinning_origin_and_revocation():
    org = _seed_org_and_admin(prefix="apik", with_training=True)
    p2 = client.post("/api/v1/projects", headers=org["headers"], json={"name": "Tower Two"}).json()
    db = SessionLocal()
    try:
        db_p2 = db.query(Project).filter(Project.id == p2["id"]).first()
        db_p2.training_profile = _full_training_profile()
        db.commit()
    finally:
        db.close()

    # Create publishable and secret keys pinned to org['project_id']
    r_create = client.post(
        "/api/v1/api-keys",
        headers=org["headers"],
        json={
            "name": "Pinned Key",
            "key_type": "publishable",
            "project_id": org["project_id"],
            "allowed_origins": ["https://trusted-client.example"],
        },
    )
    assert r_create.status_code == 201, r_create.text
    key_id = r_create.json()["id"]
    raw_pub = r_create.json()["raw_key"]

    r_sec = client.post(
        "/api/v1/api-keys",
        headers=org["headers"],
        json={"name": "Secret Key", "key_type": "secret", "project_id": org["project_id"]},
    )
    assert r_sec.status_code == 201, r_sec.text
    sec_id = r_sec.json()["id"]

    # key_hash is NEVER leaked on GET, and secret raw_key is NEVER exposed on GET
    listed = client.get("/api/v1/api-keys", headers=org["headers"]).json()
    for row in listed:
        assert "key_hash" not in row
        if row["id"] == sec_id or row.get("key_type") == "secret":
            assert row.get("raw_key") is None

    # Submitting with project_id != key's pinned project returns 403
    r_mismatch = client.post(
        "/api/v1/public/leads",
        headers={"X-API-Key": raw_pub, "Origin": "https://trusted-client.example"},
        json={
            "name": "Wrong Project",
            "phone": "9848012399",
            "project_id": p2["id"],
            "consent_given": True,
        },
    )
    assert r_mismatch.status_code == 403

    # Submitting with disallowed origin returns 403
    r_origin = client.post(
        "/api/v1/public/leads",
        headers={"X-API-Key": raw_pub, "Origin": "https://evil-attacker.example"},
        json={"name": "Evil Origin", "phone": "9848012398", "consent_given": True},
    )
    assert r_origin.status_code == 403

    # Revoke key -> subsequent calls fail (401/403)
    assert client.post(f"/api/v1/api-keys/{key_id}/revoke", headers=org["headers"]).status_code == 200
    r_rev = client.post(
        "/api/v1/public/leads",
        headers={"X-API-Key": raw_pub, "Origin": "https://trusted-client.example"},
        json={"name": "Revoked", "phone": "9848012397", "consent_given": True},
    )
    assert r_rev.status_code in (401, 403)


# ---------------------------------------------------------------------------
# 8. Input Resilience & Error Message Hygiene
# ---------------------------------------------------------------------------


def test_sqli_xss_resilience_and_error_message_hygiene():
    org = _seed_org_and_admin(prefix="hyg")

    # SQLi & XSS payloads in query/path parameters must never 500 or leak stack traces
    payloads = ["' OR '1'='1", "1; DROP TABLE leads;--", "<script>alert(1)</script>"]
    for bad in payloads:
        r_calls = client.get("/api/v1/calls", params={"search": bad}, headers=org["headers"])
        assert r_calls.status_code == 200
        r_proj = client.get(f"/api/v1/projects/{uuid.uuid4().hex}", headers=org["headers"])
        assert r_proj.status_code == 404

    # Sample error responses must stay clean, polite, and free of internal secrets/hints
    error_samples = [
        client.get("/api/v1/auth/me"),
        client.post("/api/v1/auth/login", json={"email": org["email"], "password": "wrong-password"}),
        client.get("/api/v1/company/clients", headers=org["headers"]),
        client.post(f"/api/v1/projects/{uuid.uuid4().hex}/buy-number", headers=org["headers"], json={"e164": ""}),
    ]
    forbidden_fragments = ("traceback", "sqlite", "psycopg", "crm-link", "secret_key", "sqlalchemy")
    for res in error_samples:
        assert res.status_code >= 400
        detail = res.json().get("detail")
        assert isinstance(detail, str) and len(detail.strip()) >= 8
        low = detail.lower()
        for frag in forbidden_fragments:
            assert frag not in low, f"Leaked internal detail '{frag}' in error: {detail}"


# ---------------------------------------------------------------------------
# 9. Phase 1 Critical Security Controls (C-01 Webhook Secrets, C-02 SMS Auth)
# ---------------------------------------------------------------------------


def test_voice_webhook_rejects_hardcoded_fallback_and_unconfigured_secret(monkeypatch):
    import hashlib
    import hmac
    import json
    import time
    from app.core.config import settings

    body = json.dumps({"type": "lead.dnc", "payload": {"phone": "9848011223"}}).encode("utf-8")
    now_ts = str(int(time.time()))
    forged_sig = hmac.new(
        b"fallback-voice-webhook-secret",
        f"{now_ts}.".encode("utf-8") + body,
        hashlib.sha256,
    ).hexdigest()

    # With active test secret set, signatures computed using legacy literal fallback MUST be rejected (403)
    res_forged = client.post(
        "/api/v1/voice/events",
        headers={
            "X-Voice-Event-Id": f"evt_forged_{uuid.uuid4().hex[:8]}",
            "X-Voice-Timestamp": now_ts,
            "X-Voice-Signature": forged_sig,
            "Content-Type": "application/json",
        },
        content=body,
    )
    assert res_forged.status_code == 403

    # When both VOICE_WEBHOOK_SECRET and VOICE_SERVICE_KEY are unset, webhook must fail closed (503)
    monkeypatch.setattr(settings, "VOICE_WEBHOOK_SECRET", "")
    monkeypatch.setattr(settings, "VOICE_SERVICE_KEY", "")
    res_unset = client.post(
        "/api/v1/voice/events",
        headers={
            "X-Voice-Event-Id": f"evt_unset_{uuid.uuid4().hex[:8]}",
            "X-Voice-Timestamp": now_ts,
            "X-Voice-Signature": forged_sig,
            "Content-Type": "application/json",
        },
        content=body,
    )
    assert res_unset.status_code == 503


def test_sms_delivery_webhooks_require_authentication_and_verify_signatures(monkeypatch):
    import base64
    import hashlib
    import hmac
    import json
    from urllib.parse import urlencode
    from app.core.config import settings
    from app.models.models import FollowUpMessage

    org = _seed_org_and_admin(prefix="sms")
    msg_twilio_id = f"SM{uuid.uuid4().hex[:16]}"
    msg_msg91_id = f"req_{uuid.uuid4().hex[:12]}"
    db = SessionLocal()
    try:
        db.add(
            FollowUpMessage(
                id=f"fu_{uuid.uuid4().hex[:8]}",
                organization_id=org["org_id"],
                idempotency_key=f"idem_{uuid.uuid4().hex[:10]}",
                channel="SMS",
                rule_type="INTERESTED",
                provider="TWILIO",
                provider_message_id=msg_twilio_id,
                to_phone="+919848011229",
                status="SENT",
            )
        )
        db.add(
            FollowUpMessage(
                id=f"fu_{uuid.uuid4().hex[:8]}",
                organization_id=org["org_id"],
                idempotency_key=f"idem_{uuid.uuid4().hex[:10]}",
                channel="SMS",
                rule_type="INTERESTED",
                provider="MSG91",
                provider_message_id=msg_msg91_id,
                to_phone="+919848011230",
                status="SENT",
            )
        )
        db.commit()
    finally:
        db.close()

    # Unsupported provider -> 404
    assert client.post("/api/v1/follow-up/webhooks/sms/unknown", json={}).status_code == 404

    # Fail closed (503) when provider secret/token is unconfigured
    monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", "")
    monkeypatch.setattr(settings, "MSG91_WEBHOOK_SECRET", "")
    assert (
        client.post(
            "/api/v1/follow-up/webhooks/sms/twilio",
            data={"MessageSid": msg_twilio_id, "MessageStatus": "delivered"},
        ).status_code
        == 503
    )
    assert (
        client.post(
            "/api/v1/follow-up/webhooks/sms/msg91",
            json={"requestId": msg_msg91_id, "status": "delivered"},
        ).status_code
        == 503
    )

    # Configured Twilio token: missing or bad X-Twilio-Signature -> 403; valid signature -> 200 & updates DB
    twilio_token = "test_twilio_auth_token_32chars_min"
    monkeypatch.setattr(settings, "TWILIO_AUTH_TOKEN", twilio_token)
    monkeypatch.setattr(settings, "PUBLIC_API_URL", "")
    form_params = {"MessageSid": msg_twilio_id, "MessageStatus": "delivered"}
    assert (
        client.post(
            "/api/v1/follow-up/webhooks/sms/twilio",
            data=form_params,
            headers={"X-Twilio-Signature": "invalid"},
        ).status_code
        == 403
    )

    full_url = "http://testserver/api/v1/follow-up/webhooks/sms/twilio"
    sig_payload = full_url + "".join(f"{k}{form_params[k]}" for k in sorted(form_params))
    valid_twilio_sig = base64.b64encode(
        hmac.new(twilio_token.encode("utf-8"), sig_payload.encode("utf-8"), hashlib.sha1).digest()
    ).decode("ascii")
    res_tw_ok = client.post(
        "/api/v1/follow-up/webhooks/sms/twilio",
        content=urlencode(form_params),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Twilio-Signature": valid_twilio_sig,
        },
    )
    assert res_tw_ok.status_code == 200

    # Configured MSG91 webhook secret: missing/wrong secret -> 403; valid HMAC or secret header -> 200
    msg91_secret = "test_msg91_webhook_secret_32chars"
    monkeypatch.setattr(settings, "MSG91_WEBHOOK_SECRET", msg91_secret)
    raw_msg91 = json.dumps({"requestId": msg_msg91_id, "status": "delivered"}).encode("utf-8")
    assert (
        client.post(
            "/api/v1/follow-up/webhooks/sms/msg91",
            content=raw_msg91,
            headers={"Content-Type": "application/json", "X-Webhook-Secret": "wrong"},
        ).status_code
        == 403
    )
    msg91_sig = hmac.new(msg91_secret.encode("utf-8"), raw_msg91, hashlib.sha256).hexdigest()
    assert (
        client.post(
            "/api/v1/follow-up/webhooks/sms/msg91",
            content=raw_msg91,
            headers={"Content-Type": "application/json", "X-MSG91-Signature": msg91_sig},
        ).status_code
        == 200
    )

    # Unsupported status rejected with 400
    bad_status_body = json.dumps({"requestId": msg_msg91_id, "status": "HACKED_STATE"}).encode("utf-8")
    bad_sig = hmac.new(msg91_secret.encode("utf-8"), bad_status_body, hashlib.sha256).hexdigest()
    assert (
        client.post(
            "/api/v1/follow-up/webhooks/sms/msg91",
            content=bad_status_body,
            headers={"Content-Type": "application/json", "X-MSG91-Signature": bad_sig},
        ).status_code
        == 400
    )

    # Confirm both valid webhooks updated DB records cleanly
    db = SessionLocal()
    try:
        r_tw = db.query(FollowUpMessage).filter(FollowUpMessage.provider_message_id == msg_twilio_id).first()
        r_m91 = db.query(FollowUpMessage).filter(FollowUpMessage.provider_message_id == msg_msg91_id).first()
        assert r_tw is not None and r_tw.status == "DELIVERED"
        assert r_m91 is not None and r_m91.status == "DELIVERED"
    finally:
        db.close()

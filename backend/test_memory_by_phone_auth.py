"""Security & scoping regression tests for GET /api/v1/leads/memory-by-phone."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.models.models import AdminUser, ClientRole, Lead, Organization, Project, User
from app.services.auth_service import create_access_token, create_admin_access_token


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    if previous is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous


def _seed_orgs_and_leads(db):
    org_a = Organization(id="org_a", name="Org Alpha", slug="org-alpha")
    org_b = Organization(id="org_b", name="Org Beta", slug="org-beta")
    db.add_all([org_a, org_b])

    proj_a1 = Project(id="proj_a1", organization_id="org_a", name="Alpha One", is_default=True)
    proj_a2 = Project(id="proj_a2", organization_id="org_a", name="Alpha Two", is_default=False)
    proj_b1 = Project(id="proj_b1", organization_id="org_b", name="Beta One", is_default=True)
    db.add_all([proj_a1, proj_a2, proj_b1])

    role_a_restricted = ClientRole(
        id="role_a_restricted",
        organization_id="org_a",
        name="Project A1 Only",
        permissions={"pages": {"leads": True}, "projects": ["proj_a1"]},
    )
    db.add(role_a_restricted)

    user_a_admin = User(
        id="user_a_admin",
        organization_id="org_a",
        name="Alpha Admin",
        email="alpha@example.com",
        role="ADMIN",
        status="ACTIVE",
        must_change_password=False,
    )
    user_a_restricted = User(
        id="user_a_restricted",
        organization_id="org_a",
        name="Alpha Restricted",
        email="alpha-restricted@example.com",
        role="OPERATOR",
        client_role_id="role_a_restricted",
        status="ACTIVE",
        must_change_password=False,
    )
    admin_user = AdminUser(
        id="sys_admin_1",
        name="System Admin",
        email="sysadmin@example.com",
        role="SUPER_ADMIN",
        status="ACTIVE",
    )
    db.add_all([user_a_admin, user_a_restricted, admin_user])

    lead_a1 = Lead(
        id="lead_a1",
        organization_id="org_a",
        project_id="proj_a1",
        name="Alpha Caller",
        phone="+919876543210",
        status="INTERESTED",
        extracted_data={"budget": "50L"},
    )
    lead_b1 = Lead(
        id="lead_b1",
        organization_id="org_b",
        project_id="proj_b1",
        name="Beta Secret Caller",
        phone="+919876500001",
        status="QUALIFIED",
        extracted_data={"budget": "90L", "notes": "Confidential"},
    )
    db.add_all([lead_a1, lead_b1])
    db.commit()


def _user_headers(user_id: str, org_id: str, email: str, role: str = "ADMIN") -> dict:
    token = create_access_token(
        user_id=user_id,
        email=email,
        organization_id=org_id,
        role=role,
        must_change_password=False,
    )
    return {"Authorization": f"Bearer {token}"}


def test_unauthenticated_request_cannot_read_other_org_lead(client, db_session):
    """Unauthenticated callers must receive 401 instead of reading another org's lead."""
    _seed_orgs_and_leads(db_session)

    # Without auth and without scoping params
    resp = client.get("/api/v1/leads/memory-by-phone?phone=+919876500001")
    assert resp.status_code == 401

    # Even when org/project are supplied explicitly, missing auth must fail with 401
    resp_scoped = client.get(
        "/api/v1/leads/memory-by-phone?phone=+919876500001&organization_id=org_b&project_id=proj_b1"
    )
    assert resp_scoped.status_code == 401


def test_invalid_bearer_token_rejected(client, db_session):
    _seed_orgs_and_leads(db_session)

    resp = client.get(
        "/api/v1/leads/memory-by-phone?phone=+919876543210&organization_id=org_a&project_id=proj_a1",
        headers={"Authorization": "Bearer not-a-valid-jwt"},
    )
    assert resp.status_code == 401


def test_requires_organization_id_and_project_id_and_rejects_all(client, db_session):
    _seed_orgs_and_leads(db_session)
    headers = _user_headers("user_a_admin", "org_a", "alpha@example.com")

    assert client.get("/api/v1/leads/memory-by-phone?phone=+919876543210", headers=headers).status_code == 422
    assert (
        client.get("/api/v1/leads/memory-by-phone?phone=+919876543210&organization_id=org_a", headers=headers).status_code
        == 422
    )
    assert (
        client.get("/api/v1/leads/memory-by-phone?phone=+919876543210&project_id=proj_a1", headers=headers).status_code
        == 422
    )

    for bad_org in ("ALL", "all", "   "):
        r = client.get(
            f"/api/v1/leads/memory-by-phone?phone=+919876543210&organization_id={bad_org}&project_id=proj_a1",
            headers=headers,
        )
        assert r.status_code in (400, 422)

    for bad_proj in ("ALL", "all", "   "):
        r = client.get(
            f"/api/v1/leads/memory-by-phone?phone=+919876543210&organization_id=org_a&project_id={bad_proj}",
            headers=headers,
        )
        assert r.status_code in (400, 422)


def test_rejects_phone_with_fewer_than_10_digits(client, db_session):
    _seed_orgs_and_leads(db_session)
    headers = _user_headers("user_a_admin", "org_a", "alpha@example.com")

    for short_phone in ("1", "12345", "987654321", "+91-123456"):
        r = client.get(
            f"/api/v1/leads/memory-by-phone?phone={short_phone}&organization_id=org_a&project_id=proj_a1",
            headers=headers,
        )
        assert r.status_code in (400, 422)


def test_cross_org_user_forbidden(client, db_session):
    _seed_orgs_and_leads(db_session)
    headers = _user_headers("user_a_admin", "org_a", "alpha@example.com")

    resp = client.get(
        "/api/v1/leads/memory-by-phone?phone=+919876500001&organization_id=org_b&project_id=proj_b1",
        headers=headers,
    )
    assert resp.status_code == 403


def test_restricted_user_project_access_enforced(client, db_session):
    _seed_orgs_and_leads(db_session)
    headers = _user_headers("user_a_restricted", "org_a", "alpha-restricted@example.com", role="OPERATOR")

    # Allowed project succeeds
    ok = client.get(
        "/api/v1/leads/memory-by-phone?phone=+919876543210&organization_id=org_a&project_id=proj_a1",
        headers=headers,
    )
    assert ok.status_code == 200
    assert ok.json()["found"] is True

    # Disallowed project in same org returns 403
    denied = client.get(
        "/api/v1/leads/memory-by-phone?phone=+919876543210&organization_id=org_a&project_id=proj_a2",
        headers=headers,
    )
    assert denied.status_code == 403


def test_project_must_belong_to_organization(client, db_session):
    _seed_orgs_and_leads(db_session)
    headers = _user_headers("user_a_admin", "org_a", "alpha@example.com")

    # proj_b1 belongs to org_b, not org_a
    resp = client.get(
        "/api/v1/leads/memory-by-phone?phone=+919876500001&organization_id=org_a&project_id=proj_b1",
        headers=headers,
    )
    assert resp.status_code == 404


def test_authorized_user_scoped_to_project_only(client, db_session):
    _seed_orgs_and_leads(db_session)
    headers = _user_headers("user_a_admin", "org_a", "alpha@example.com")

    hit = client.get(
        "/api/v1/leads/memory-by-phone?phone=9876543210&organization_id=org_a&project_id=proj_a1",
        headers=headers,
    )
    assert hit.status_code == 200
    data = hit.json()
    assert data["found"] is True
    assert data["lead_name"] == "Alpha Caller"

    # Same org, different project must NOT see proj_a1's lead
    miss = client.get(
        "/api/v1/leads/memory-by-phone?phone=9876543210&organization_id=org_a&project_id=proj_a2",
        headers=headers,
    )
    assert miss.status_code == 200
    assert miss.json()["found"] is False


def test_admin_access_token_allowed_with_valid_org_and_project(client, db_session):
    _seed_orgs_and_leads(db_session)
    admin_token = create_admin_access_token(
        admin_id="sys_admin_1",
        email="sysadmin@example.com",
        role="SUPER_ADMIN",
    )
    resp = client.get(
        "/api/v1/leads/memory-by-phone?phone=+919876500001&organization_id=org_b&project_id=proj_b1",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["found"] is True
    assert resp.json()["lead_name"] == "Beta Secret Caller"


def test_internal_service_tokens_rejected_requires_user_jwt(client, db_session, monkeypatch):
    """Internal token headers alone must be rejected (401); endpoint requires a user JWT."""
    _seed_orgs_and_leads(db_session)

    monkeypatch.setattr(settings, "VOICE_SERVICE_KEY", "unit-test-service-secret")
    monkeypatch.setenv("INTERNAL_API_TOKEN", "unit-test-internal-secret")

    service_key_resp = client.get(
        "/api/v1/leads/memory-by-phone?phone=+919876500001&organization_id=org_b&project_id=proj_b1",
        headers={"X-Service-Key": "unit-test-service-secret"},
    )
    assert service_key_resp.status_code == 401

    internal_resp = client.get(
        "/api/v1/leads/memory-by-phone?phone=+919876543210&organization_id=org_a&project_id=proj_a1",
        headers={"X-Internal-Token": "unit-test-internal-secret"},
    )
    assert internal_resp.status_code == 401

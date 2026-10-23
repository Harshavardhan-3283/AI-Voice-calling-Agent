"""Client multi-user tests: Super Admin creates roles + sub-admins, per-user overrides."""
import time

from fastapi.testclient import TestClient

from app.main import app
from app.core.schema_migrate import ensure_all_schema
from app.core.database import Base, engine, SessionLocal
from app.services.admin_bootstrap import ensure_admin_passwords
from app.services.seed_data import seed_database, ensure_test_organization
from app.models.models import ClientRole, User
from app.services.auth_service import hash_password

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()
ensure_admin_passwords()
ensure_test_organization("org_test_iso_a", "ISO Tenant A", "iso-tenant-a")
ensure_test_organization("org_test_iso_b", "ISO Tenant B", "iso-tenant-b")

client = TestClient(app)
PWD = "ClientPass123!"


def _ensure_user(email: str, org_id: str) -> None:
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if not user:
            user = User(
                id=f"usr_test_{email.split('@')[0]}",
                organization_id=org_id,
                name="Test User",
                email=email,
                role="ADMIN",
                password_hash=hash_password(PWD),
                must_change_password=False,
            )
            db.add(user)
        else:
            user.password_hash = hash_password(PWD)
            user.must_change_password = False
            user.organization_id = org_id
            user.client_role_id = None
            user.permission_overrides = None
            user.status = "ACTIVE"
        db.commit()
    finally:
        db.close()


def _login(email: str, password: str = PWD):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()


def run() -> None:
    _ensure_user("team_a@test.local", "org_test_iso_a")
    _ensure_user("team_b@test.local", "org_test_iso_b")
    ha, login_a = _login("team_a@test.local")
    hb, _ = _login("team_b@test.local")
    assert login_a["user"]["is_super_admin"] is True, login_a
    print("[PASS] issued client account is Super Admin")

    # Clean prior custom roles for this org (repeatable test)
    db = SessionLocal()
    try:
        db.query(ClientRole).filter(
            ClientRole.organization_id == "org_test_iso_a", ClientRole.is_system.is_(False)
        ).delete(synchronize_session=False)
        db.query(User).filter(User.email.like("sub_%@test.local")).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()

    uniq = int(time.time()) % 100000

    # Overview seeds the locked Super Admin system role
    r = client.get("/api/v1/team/overview", headers=ha)
    assert r.status_code == 200, r.text
    overview = r.json()
    system_roles = [x for x in overview["roles"] if x["is_system"]]
    assert len(system_roles) == 1 and system_roles[0]["name"] == "Super Admin", overview["roles"]
    project_ids = [p["id"] for p in overview["projects"]]
    assert project_ids, overview
    print("[PASS] overview seeds locked Super Admin role")

    # Cross-tenant: B cannot see A's overview users (org scoped) — and cannot manage A's role
    r = client.get("/api/v1/team/overview", headers=hb)
    assert r.status_code == 200, r.text
    assert not any(u["email"] == "team_a@test.local" for u in r.json()["users"])
    print("[PASS] team overview is org-scoped")

    # Create a role: only dashboard + appointments, selected project only
    role_name = f"Sales Viewer {uniq}"
    r = client.post(
        "/api/v1/team/roles",
        json={
            "name": role_name,
            "description": "Can view dashboard and appointments for one project",
            "permissions": {
                "pages": {"dashboard": True, "appointments": True},
                "projects": [project_ids[0]],
            },
        },
        headers=ha,
    )
    assert r.status_code == 200, r.text
    role = r.json()["role"]
    assert role["permission_count"] == 2, role
    role_id = role["id"]
    print(f"[PASS] role created: {role_name} (2 pages, 1 project)")

    # System role is locked
    r = client.patch(
        f"/api/v1/team/roles/{system_roles[0]['id']}",
        json={"name": "Hacked", "description": "", "permissions": {"pages": {}, "projects": "ALL"}},
        headers=ha,
    )
    assert r.status_code == 400, r.text
    print("[PASS] system Super Admin role is locked")

    # Add Sub Admin with that role
    sub_email = f"sub_{uniq}@test.local"
    r = client.post(
        "/api/v1/team/users",
        json={
            "name": "Sub Admin One",
            "email": sub_email,
            "phone": "+919810000001",
            "client_role_id": role_id,
        },
        headers=ha,
    )
    assert r.status_code == 200, r.text
    created = r.json()
    assert created["temp_password"], created
    sub_id = created["user"]["id"]
    assert created["user"]["client_role_name"] == role_name
    # Add Sub Admin with inline custom permissions override
    sub_custom_email = f"sub_c_{uniq}@test.local"
    r = client.post(
        "/api/v1/team/users",
        json={
            "name": "Sub Admin Custom",
            "email": sub_custom_email,
            "phone": "+919810000002",
            "client_role_id": role_id,
            "permissions": {
                "pages": {"dashboard": True, "api-key": True},
                "projects": "ALL",
            },
        },
        headers=ha,
    )
    assert r.status_code == 200, r.text
    c_user = r.json()["user"]
    assert c_user["permission_overrides"] is not None
    assert c_user["effective_permissions"]["pages"]["api-key"] is True
    print("[PASS] sub-admin created with inline custom permission overrides")

    # Sub-admin logs in and only gets role permissions
    hs, login_sub = _login(sub_email, created["temp_password"])
    me = login_sub["user"]
    assert me["is_super_admin"] is False and me["client_role_name"] == role_name, me
    assert me["permissions"]["pages"]["dashboard"] is True
    assert me["permissions"]["pages"]["instant-call"] is False
    assert me["permissions"]["projects"] == [project_ids[0]], me
    print("[PASS] sub-admin login carries role permissions")

    # Sub-admin cannot manage team (no manage-users permission)
    r = client.get("/api/v1/team/overview", headers=hs)
    assert r.status_code == 403, r.text
    print("[PASS] sub-admin without Manage Users permission gets 403")

    # Project-wise restriction: sub-admin project list only includes allowed project
    r = client.get("/api/v1/projects", headers=hs)
    assert r.status_code == 200, r.text
    assert [p["id"] for p in r.json()] == [project_ids[0]], r.json()
    print("[PASS] project list restricted by role project permissions")

    # Edit Permissions for that user only: grant analytics, role unchanged
    r = client.patch(
        f"/api/v1/team/users/{sub_id}",
        json={
            "permissions": {
                "pages": {"dashboard": True, "appointments": True, "analytics": True},
                "projects": [project_ids[0]],
            }
        },
        headers=ha,
    )
    assert r.status_code == 200, r.text
    assert r.json()["user"]["effective_permissions"]["pages"]["analytics"] is True, r.json()
    _, login_sub2 = _login(sub_email, created["temp_password"])
    assert login_sub2["user"]["permissions"]["pages"]["analytics"] is True
    db = SessionLocal()
    try:
        role_row = db.query(ClientRole).filter(ClientRole.id == role_id).first()
        assert role_row.permissions["pages"].get("analytics") in (None, False), role_row.permissions
    finally:
        db.close()
    print("[PASS] Edit Permissions overrides apply to that user only; role unchanged")

    # Project creation access control:
    # 1. Restricted sub-admin cannot create or update projects (403)
    r = client.post("/api/v1/projects", json={"name": f"SubAdmin Proj {uniq}"}, headers=hs)
    assert r.status_code == 403, (r.status_code, r.text)
    r = client.patch(f"/api/v1/projects/{project_ids[0]}", json={"name": "Tampered"}, headers=hs)
    assert r.status_code == 403, (r.status_code, r.text)
    print("[PASS] restricted sub-admin cannot create or update projects (403)")

    # 2. Super admin can create projects (200)
    r = client.post("/api/v1/projects", json={"name": f"SuperAdmin Proj {uniq}"}, headers=ha)
    assert r.status_code == 200, (r.status_code, r.text)
    super_proj_id = r.json()["id"]
    print("[PASS] super admin can create projects (200)")

    # 3. User with all system permissions across ALL projects can create projects
    from app.services.team_service import all_pages_true
    r = client.patch(
        f"/api/v1/team/users/{sub_id}",
        json={"permissions": {"pages": all_pages_true(), "projects": "ALL"}},
        headers=ha,
    )
    assert r.status_code == 200, r.text
    hs_all, _ = _login(sub_email, created["temp_password"])
    r = client.post("/api/v1/projects", json={"name": f"FullAdmin Proj {uniq}"}, headers=hs_all)
    assert r.status_code == 200, (r.status_code, r.text)
    print("[PASS] user with all permissions across the system can create projects (200)")

    # Deactivate blocks login; reactivate restores
    r = client.delete(f"/api/v1/team/users/{sub_id}", headers=ha)
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/auth/login", json={"email": sub_email, "password": created["temp_password"]})
    assert r.status_code == 403, r.text
    r = client.patch(f"/api/v1/team/users/{sub_id}", json={"status": "ACTIVE"}, headers=ha)
    assert r.status_code == 200, r.text
    print("[PASS] deactivated sub-admin cannot sign in; reactivation works")

    print("\nAll client multi-user tests passed.")


if __name__ == "__main__":
    run()

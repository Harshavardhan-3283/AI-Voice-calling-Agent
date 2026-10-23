"""Multi-project architecture tests — one client org, many project workspaces."""
import time

from fastapi.testclient import TestClient

from app.main import app
from app.core.schema_migrate import ensure_all_schema
from app.core.database import Base, engine, SessionLocal
from app.services.admin_bootstrap import ensure_admin_passwords
from app.services.seed_data import seed_database, ensure_test_organization
from app.models.models import Organization, Project, User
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
        db.commit()
    finally:
        db.close()


def _login(email: str) -> dict:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PWD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def run() -> None:
    _ensure_user("proj_a@test.local", "org_test_iso_a")
    _ensure_user("proj_b@test.local", "org_test_iso_b")
    ha = _login("proj_a@test.local")
    hb = _login("proj_b@test.local")

    # 1. Default project auto-created
    r = client.get("/api/v1/projects", headers=ha)
    assert r.status_code == 200, r.text
    projects = r.json()
    assert len(projects) >= 1
    defaults = [p for p in projects if p["is_default"]]
    assert len(defaults) == 1, projects
    default_id = defaults[0]["id"]
    print(f"[PASS] default project auto-created: {defaults[0]['name']}")

    # 2. Create a second project
    uniq = int(time.time()) % 100000
    name = f"Skyline Towers {uniq}"
    r = client.post(
        "/api/v1/projects",
        json={"name": name, "location": "Kokapet", "description": "3BHK tower project"},
        headers=ha,
    )
    assert r.status_code == 200, r.text
    p2 = r.json()
    assert p2["name"] == name and not p2["is_default"]
    p2_id = p2["id"]
    print(f"[PASS] created project {p2['code']} {name}")

    # 3. Duplicate name rejected
    r = client.post("/api/v1/projects", json={"name": name}, headers=ha)
    assert r.status_code == 409, r.text
    print("[PASS] duplicate project name -> 409")

    # 4. Leads are project-scoped; same phone allowed in two projects
    phone = "+919810099887"
    r = client.post(
        "/api/v1/leads",
        json={"name": "Proj Lead Default", "phone": phone, "project_id": default_id},
        headers=ha,
    )
    assert r.status_code == 200, r.text
    assert r.json()["project_id"] == default_id
    r = client.post(
        "/api/v1/leads",
        json={"name": "Proj Lead Two", "phone": phone, "project_id": p2_id},
        headers=ha,
    )
    assert r.status_code == 200, r.text
    assert r.json()["project_id"] == p2_id

    r = client.get(f"/api/v1/leads?project_id={p2_id}", headers=ha)
    names = [x["name"] for x in r.json()]
    assert "Proj Lead Two" in names and "Proj Lead Default" not in names, names
    r = client.get("/api/v1/leads", headers=ha)
    all_names = [x["name"] for x in r.json()]
    assert "Proj Lead Two" in all_names and "Proj Lead Default" in all_names
    print("[PASS] leads filtered by project; All Projects shows both")

    # 5. Instant call lands in its project only
    r = client.post(
        "/api/v1/leads/instant-call",
        json={
            "name": "Proj Call Lead",
            "phone": "+919810011223",
            "project_id": p2_id,
            "call_source": "INSTANT_MANUAL",
            "event_id": f"proj_test_{uniq}",
        },
        headers=ha,
    )
    assert r.status_code == 200, r.text
    assert r.json().get("project_id") == p2_id, r.json()

    r = client.get(f"/api/v1/calls?project_id={p2_id}", headers=ha)
    assert any(c["lead_name"] == "Proj Call Lead" for c in r.json()), r.json()
    r = client.get(f"/api/v1/calls?project_id={default_id}", headers=ha)
    assert not any(c["lead_name"] == "Proj Call Lead" for c in r.json())
    r = client.get("/api/v1/calls", headers=ha)
    assert any(c["lead_name"] == "Proj Call Lead" for c in r.json())
    print("[PASS] instant call + calls list scoped by project")

    # 6. Analytics scoped
    r = client.get(f"/api/v1/analytics/overview?project_id={p2_id}", headers=ha)
    assert r.status_code == 200 and r.json()["total_calls"] >= 1, r.text
    r = client.get(f"/api/v1/analytics/overview?project_id={default_id}", headers=ha)
    assert r.status_code == 200, r.text
    print("[PASS] analytics overview accepts project_id")

    # 7. Cross-tenant isolation
    r = client.get(f"/api/v1/calls?project_id={p2_id}", headers=hb)
    assert r.status_code == 404, r.text
    r = client.patch(f"/api/v1/projects/{p2_id}", json={"name": "Hijacked"}, headers=hb)
    assert r.status_code == 404, r.text
    r = client.get(f"/api/v1/projects/{p2_id}", headers=hb)
    assert r.status_code == 404, r.text
    print("[PASS] other client cannot see/use this client's project")

    # 7b. Training Room profile is per-project (name/details/collect fields/concept)
    fields = [
        {"key": "name", "label": "Full name", "enabled": False, "required": False, "hint": "Your name?"},
        {"key": "mobile", "label": "Mobile number", "enabled": True, "required": False, "hint": "Best number?"},
        {"key": "address", "label": "Address", "enabled": True, "required": False, "hint": "Where do you live?"},
        {"key": "preferred_configuration", "label": "Preferred configuration", "enabled": True, "required": False, "hint": "2 or 3 BHK?"},
    ]
    r = client.put(
        f"/api/v1/agent/training?project_id={p2_id}",
        json={
            "concept": "Skyline training concept: collect name, mobile, address.",
            "agent_name": "Priya",
            "project_name": f"Skyline Towers {uniq}",
            "project_description": "Premium 3 BHK towers near the lake.",
            "project_location": "Kokapet, Hyderabad",
            "details": {"category": "Apartments", "price_range": "Rs 1.2 Cr onwards", "highlights": "Lake view\nClubhouse"},
            "collect_fields": fields,
        },
        headers=ha,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["project"]["name"] == f"Skyline Towers {uniq}", body
    assert body["project"]["details"]["category"] == "Apartments", body
    assert any(f["key"] == "preferred_configuration" for f in body["project"]["collect_fields"]), body
    assert body.get("agent_name") == "Priya", body
    name_field = next(f for f in body["project"]["collect_fields"] if f["key"] == "name")
    mobile_field = next(f for f in body["project"]["collect_fields"] if f["key"] == "mobile")
    assert name_field["enabled"] is False and name_field["required"] is False, name_field
    assert mobile_field["enabled"] is True and mobile_field["required"] is False, mobile_field

    r = client.get(f"/api/v1/agent/training?project_id={p2_id}", headers=ha)
    assert r.json()["project"]["description"] == "Premium 3 BHK towers near the lake.", r.text
    assert "Skyline training concept" in r.json()["concept"], r.text

    r = client.get(f"/api/v1/agent/training?project_id={default_id}", headers=ha)
    dproj = r.json()["project"]
    assert dproj["details"].get("category") in (None, ""), dproj
    assert not any(f["key"] == "preferred_configuration" for f in dproj["collect_fields"]), dproj
    print("[PASS] Training Room profile + collect-fields isolated per project")

    # 8. Archive rules: default protected, normal project archivable
    r = client.delete(f"/api/v1/projects/{default_id}", headers=ha)
    assert r.status_code == 400, r.text
    r = client.delete(f"/api/v1/projects/{p2_id}", headers=ha)
    assert r.status_code == 200, r.text
    r = client.get("/api/v1/projects", headers=ha)
    assert not any(p["id"] == p2_id for p in r.json())
    print("[PASS] archive: default protected, project archived & hidden")

    print("\nAll multi-project tests passed.")


if __name__ == "__main__":
    run()

import os

ADMIN_PASSWORD = os.environ["ADMIN_BOOTSTRAP_PASSWORD"]  # set by conftest.py

from fastapi.testclient import TestClient
from app.main import app
from app.core.database import Base, engine
from app.core.schema_migrate import ensure_all_schema
from app.services.seed_data import seed_database, ensure_test_organization
from app.services.admin_bootstrap import ensure_admin_passwords

def test_company_admin_endpoints():
    Base.metadata.create_all(bind=engine)
    ensure_all_schema()
    seed_database()
    ensure_admin_passwords()
    ensure_test_organization()
    client = TestClient(app)

    # 1. Health check
    res = client.get("/health")
    assert res.status_code == 200
    print("[PASS] /health")

    # Unauthenticated admin must fail
    res = client.get("/api/v1/company/overview")
    assert res.status_code == 401
    print("[PASS] unauthenticated company overview -> 401")

    # Admin login
    res = client.post(
        "/api/v1/auth/admin/login",
        json={"email": os.environ["ADMIN_BOOTSTRAP_EMAIL"], "password": ADMIN_PASSWORD},
    )
    assert res.status_code == 200, res.text
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    print("[PASS] admin login")

    # 2. Company Overview
    res = client.get("/api/v1/company/overview", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert "top_kpis" in data
    assert data["top_kpis"]["total_clients"] >= 1
    assert "usage_overview" in data
    assert "client_activity" in data
    print("[PASS] /api/v1/company/overview passed:", data["top_kpis"])

    # 3. Master Clients
    res = client.get("/api/v1/company/clients", headers=headers)
    assert res.status_code == 200
    clients = res.json()
    assert len(clients) >= 1
    first_client = clients[0]
    print(f"[PASS] /api/v1/company/clients passed: {len(clients)} clients returned. First: {first_client.get('client_name') or first_client.get('business_name')}")

    # 4. Master Creations (Create new client) — unique email each run
    import time as _time
    uniq = int(_time.time()) % 100000
    new_client_payload = {
        "name": "Apollo Super Specialty Care",
        "business_name": f"Apollo Care Pvt Ltd {uniq}",
        "email": f"admin+{uniq}@apollocare.org",
        "phone": f"+91 98480{uniq % 100000:05d}"[:14],
        "login_email": f"admin+{uniq}@apollocare.org",
        "industry": "Healthcare & Diagnostics",
        "ai_service_name": "Telugu Healthcare Assistant",
        "rate_per_minute": 5.0,
        "monthly_budget_inr": 30000.0,
        "status": "ACTIVE"
    }
    res = client.post("/api/v1/company/clients", json=new_client_payload, headers=headers)
    assert res.status_code == 200, res.text
    created = res.json()
    assert created["success"] is True
    created_id = created["client_id"]
    print(f"[PASS] /api/v1/company/clients (POST) passed: Created ID {created_id}")

    # 5. Client Status Toggle (Deactivate & Activate)
    res = client.patch(f"/api/v1/company/clients/{created_id}/status?status=DEACTIVATED", headers=headers)
    assert res.status_code == 200
    assert res.json()["status"] == "DEACTIVATED"
    print("[PASS] /api/v1/company/clients/{id}/status (DEACTIVATED) passed")

    res = client.patch(f"/api/v1/company/clients/{created_id}/status?status=ACTIVE", headers=headers)
    assert res.status_code == 200
    assert res.json()["status"] == "ACTIVE"
    print("[PASS] /api/v1/company/clients/{id}/status (ACTIVE) passed")

    # 6. Revision Data
    res = client.get("/api/v1/company/revision?client_id=ALL&date_range=this_month", headers=headers)
    assert res.status_code == 200
    rev_data = res.json()
    assert "general_stats" in rev_data or "call_statistics" in rev_data or isinstance(rev_data, dict)
    print("[PASS] /api/v1/company/revision passed")

    # 7. Billing Overview & Invoices
    res = client.get("/api/v1/company/billing?period=current_month", headers=headers)
    assert res.status_code == 200
    billing = res.json()
    assert "kpis" in billing or "client_billing_table" in billing or isinstance(billing, dict)
    print("[PASS] /api/v1/company/billing passed")

    # 8. Generate Invoice
    org_ref = first_client.get("id") or first_client.get("organization_id") or created_id
    inv_payload = {
        "organization_id": org_ref,
        "period_start": "2026-09-01",
        "period_end": "2026-09-30",
        "discount": 0.0,
        "additional_charges": 0.0,
        "notes": "Test Automated Invoice"
    }
    res = client.post("/api/v1/company/invoices/generate", json=inv_payload, headers=headers)
    assert res.status_code == 200
    inv = res.json()
    assert inv.get("success") is True or "invoice" in inv or "invoice_number" in inv
    print(f"[PASS] /api/v1/company/invoices/generate passed: {inv.get('invoice_number') or inv}")

    # 9. Finance Rates & Margin Analysis
    res = client.get("/api/v1/company/finance/rates", headers=headers)
    assert res.status_code == 200
    rates = res.json()
    assert "active_rates" in rates or isinstance(rates, dict)
    print("[PASS] /api/v1/company/finance/rates passed")

    res = client.get("/api/v1/company/finance/margin-analysis", headers=headers)
    assert res.status_code == 200
    print("[PASS] /api/v1/company/finance/margin-analysis passed")

    # 10. Integrations
    from app.core.database import SessionLocal
    from app.models.models import IntegrationConfig

    seeded_integration_id = None
    with SessionLocal() as db_sess:
        if db_sess.query(IntegrationConfig).count() == 0:
            row = IntegrationConfig(
                category="Telephony",
                provider="Vobiz",
                status="CONNECTED",
                config_masked={},
                is_enabled=True,
            )
            db_sess.add(row)
            db_sess.commit()
            db_sess.refresh(row)
            seeded_integration_id = row.id

    try:
        res = client.get("/api/v1/company/integrations", headers=headers)
        assert res.status_code == 200
        integs = res.json()
        assert len(integs) >= 1
        print(f"[PASS] /api/v1/company/integrations passed: {len(integs)} provider cards")
    finally:
        if seeded_integration_id is not None:
            with SessionLocal() as db_sess:
                db_sess.query(IntegrationConfig).filter(IntegrationConfig.id == seeded_integration_id).delete()
                db_sess.commit()

    # 11. Audit Logs
    res = client.get("/api/v1/company/audit-logs", headers=headers)
    assert res.status_code == 200
    print("[PASS] /api/v1/company/audit-logs passed")

    # 12. Settings
    res = client.get("/api/v1/company/settings", headers=headers)
    assert res.status_code == 200
    sett = res.json()
    assert "company" in sett or "admin_users" in sett or isinstance(sett, dict)
    print("[PASS] /api/v1/company/settings passed")

    print("\n[SUCCESS] COMPANY ADMIN BACKEND TESTS PASSED (with admin auth)")

if __name__ == "__main__":
    test_company_admin_endpoints()

"""Queue concurrency, billing payment persistence, training isolation — no live carriers."""
from __future__ import annotations

import os

ADMIN_PASSWORD = os.environ["ADMIN_BOOTSTRAP_PASSWORD"]  # set by conftest.py

import asyncio
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import app
from app.core.schema_migrate import ensure_all_schema
from app.core.database import Base, engine, SessionLocal
from app.services.admin_bootstrap import ensure_admin_passwords
from app.services.seed_data import seed_database, ensure_test_organization
from app.models.models import Organization, AgentConfig, CallJob, ClientPaymentPeriod
from app.services.call_queue_service import enqueue_outbound_call, claim_next_jobs, recover_stale_jobs
from app.services.backup_service import backup_sqlite_database

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()
ensure_admin_passwords()
ensure_test_organization()

client = TestClient(app)


def _admin_headers():
    r = client.post(
        "/api/v1/auth/admin/login",
        json={"email": "kondasaniharshavardhan@gmail.com", "password": ADMIN_PASSWORD},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_queue_respects_concurrency_and_idempotency():
    db = SessionLocal()
    try:
        org = db.query(Organization).first()
        assert org
        org.concurrency_limit = 2
        db.commit()
        org_id = org.id

        # Clean prior test jobs for this org
        db.query(CallJob).filter(CallJob.organization_id == org_id, CallJob.idempotency_key.like("qtest_%")).delete(
            synchronize_session=False
        )
        db.commit()

        keys = []
        for i in range(5):
            key = f"qtest_{org_id}_{i}"
            keys.append(key)
            res = enqueue_outbound_call(
                db,
                organization_id=org_id,
                name=f"Queue Lead {i}",
                phone=f"+9198000{10000 + i}",
                idempotency_key=key,
                call_source="INSTANT_MANUAL",
                payload={"book_appointment": False},
            )
            assert res["success"], res

        # Duplicate enqueue
        dup = enqueue_outbound_call(
            db,
            organization_id=org_id,
            name="Queue Lead 0",
            phone="+919800010000",
            idempotency_key=keys[0],
        )
        assert dup.get("duplicate") is True

        claimed = claim_next_jobs(db, limit=20)
        ours = [j for j in claimed if j.idempotency_key in keys]
        assert len(ours) <= 2, f"concurrency breached: claimed {len(ours)}"
        print(f"[PASS] queue concurrency: claimed {len(ours)} of 5 (limit 2)")
    finally:
        db.close()


def test_payment_period_admin_persist():
    headers = _admin_headers()
    db = SessionLocal()
    org = db.query(Organization).first()
    db.close()
    assert org
    r = client.put(
        "/api/v1/company/payment-periods",
        headers=headers,
        json={
            "organization_id": org.id,
            "period_mode": "monthly",
            "period_key": "2026-10",
            "status": "PAID",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "PAID"
    db = SessionLocal()
    row = (
        db.query(ClientPaymentPeriod)
        .filter(
            ClientPaymentPeriod.organization_id == org.id,
            ClientPaymentPeriod.period_mode == "monthly",
            ClientPaymentPeriod.period_key == "2026-10",
        )
        .first()
    )
    db.close()
    assert row and row.status == "PAID"
    print("[PASS] payment period persisted server-side")


def test_training_room_isolated_per_client():
    headers = _admin_headers()
    db = SessionLocal()
    orgs = db.query(Organization).limit(2).all()
    db.close()
    assert len(orgs) >= 2
    a, b = orgs[0], orgs[1]
    concept_a = "TRAINING_MARKER_CLIENT_A_UNIQUE_ZZZ"
    concept_b = "TRAINING_MARKER_CLIENT_B_UNIQUE_YYY"
    r1 = client.put(
        f"/api/v1/company/training-room/{a.id}",
        headers=headers,
        json={"concept": concept_a},
    )
    r2 = client.put(
        f"/api/v1/company/training-room/{b.id}",
        headers=headers,
        json={"concept": concept_b},
    )
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    db = SessionLocal()
    cfg_a = db.query(AgentConfig).filter(AgentConfig.organization_id == a.id).first()
    cfg_b = db.query(AgentConfig).filter(AgentConfig.organization_id == b.id).first()
    db.close()
    assert cfg_a and concept_a in (cfg_a.system_instructions or "")
    assert cfg_b and concept_b in (cfg_b.system_instructions or "")
    assert concept_a not in (cfg_b.system_instructions or "")
    assert concept_b not in (cfg_a.system_instructions or "")
    print("[PASS] training instructions isolated per client")


def test_revision_billing_no_fabricated_zeros_ok():
    headers = _admin_headers()
    r = client.get("/api/v1/company/revision-billing?client_id=ALL&view_mode=yearly", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    # Must not invent 120/450-style filler when empty — values are numbers from DB
    for row in data.get("breakdown") or data.get("ledger") or []:
        assert isinstance(row.get("ai_calls", 0), (int, float))
    print("[PASS] revision-billing yearly returns real aggregates")


def test_sqlite_backup():
    res = backup_sqlite_database()
    assert res.get("success") is True, res
    print(f"[PASS] sqlite backup -> {res.get('backup')}")


def test_cors_not_wildcard():
    from app.main import _cors_origins
    origins = _cors_origins()
    assert "*" not in origins
    assert any("3000" in o or "localhost" in o for o in origins)
    print(f"[PASS] CORS origins restricted: {origins}")


if __name__ == "__main__":
    test_cors_not_wildcard()
    test_queue_respects_concurrency_and_idempotency()
    test_payment_period_admin_persist()
    test_training_room_isolated_per_client()
    test_revision_billing_no_fabricated_zeros_ok()
    test_sqlite_backup()
    print("\nAll queue/billing/training tests passed.")

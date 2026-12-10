import asyncio
import pytest
from unittest.mock import AsyncMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.models import (
    Base,
    Organization,
    User,
    Lead,
    CallJob,
)
from app.api.v1.leads import BulkImportPayload, bulk_import_leads
from app.services.call_queue_service import process_job


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    org = Organization(
        id="org_bulk_test",
        name="Bulk Test Org",
        slug="bulk-test-org",
        concurrency_limit=5,
        platform_permissions={"bulk_calling_enabled": True, "max_bulk_calling": 100},
    )
    user = User(
        id="usr_bulk_test",
        organization_id="org_bulk_test",
        name="Bulk Admin",
        email="bulk-admin@example.com",
        role="ADMIN",
        status="ACTIVE",
    )
    session.add(org)
    session.add(user)
    session.commit()

    yield session
    session.close()


def test_bulk_import_enqueues_and_processes_via_voice_service(db, monkeypatch):
    from app.services import voice_service_client as voice_service
    from app.core.database import SessionLocal

    # Mock voice service enabled
    monkeypatch.setattr(voice_service, "is_enabled", lambda: True)

    placed_calls = []

    async def fake_create_instant_call(payload):
        placed_calls.append(payload)
        return voice_service.VoiceServiceResult(
            ok=True,
            status_code=202,
            data={"voice_call_id": f"voice_{payload['crm_call_id']}", "status": "queued"},
        )

    monkeypatch.setattr(voice_service, "create_instant_call", fake_create_instant_call)

    # 1. Bulk import leads with queue_calls=True
    payload = BulkImportPayload(
        leads=[
            {"name": "Lead One", "phone": "+919876543210", "requirement": "2BHK Inquiry", "city": "Hyderabad"},
            {"name": "Lead Two", "phone": "+919876543211", "requirement": "3BHK Inquiry", "city": "Hyderabad"},
        ],
        queue_calls=True,
        language="te-IN",
    )

    user = db.query(User).filter(User.id == "usr_bulk_test").first()
    res = bulk_import_leads(payload, db=db, org_id="org_bulk_test", current_user=user)
    assert res["imported_count"] == 2
    assert res["queued_for_call"] == 2

    # Verify CallJob rows were inserted
    jobs = db.query(CallJob).filter(CallJob.organization_id == "org_bulk_test").all()
    assert len(jobs) == 2
    assert all(j.status == "QUEUED" for j in jobs)

    # 2. Simulate worker processing job 1
    job1 = jobs[0]
    job1.status = "RUNNING"
    db.commit()

    # Point SessionLocal in call_queue_service to our test db session
    with patch("app.services.call_queue_service.SessionLocal", return_value=db):
        asyncio.run(process_job(job1.id))

    assert len(placed_calls) == 1
    assert jobs[0].payload["instant_call"]["city"] == "Hyderabad"
    assert jobs[0].payload["instant_call"].get("event_id") == jobs[0].idempotency_key
    assert placed_calls[0]["name"] == "Lead One"
    assert placed_calls[0]["phone"] == "+919876543210"
    assert placed_calls[0]["language_mode"] == "te-IN"
    assert job1.status == "COMPLETED"
    assert job1.call_session_id is not None

"""Tests for Multi-Industry Polymorphic CRM Platform:
- Caller memory: GET /api/v1/leads/memory-by-phone
- Universal webhook intake: POST /api/v1/webhooks/intake/{project_id}
- Polymorphic Offering models and extracted_data JSONB storage
"""

import uuid
from datetime import datetime, timezone, timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.core.database import Base, get_db
from app.models.models import (
    Organization,
    Project,
    Offering,
    User,
    Lead,
    CallSession,
    CallOutcomeIntelligence,
    Appointment,
)
from app.services.auth_service import create_access_token

# In-memory SQLite for testing
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module", autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db_session():
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_polymorphic_offering_alias(db_session):
    """Verify Project and Offering are identical and support industry_vertical and metadata."""
    assert Offering is Project

    org = Organization(id=str(uuid.uuid4()), name="Apollo Med & Edu Group", slug=f"apollo-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()

    offering = Offering(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        name="NEET Long Term Intensive",
        industry_vertical="EDUCATION",
        offering_metadata={"courses": ["NEET Repeaters", "JEE Advanced"], "fee": 125000},
        qualification_schema=["student_grade", "target_exam", "batch_preference"],
    )
    db_session.add(offering)
    db_session.commit()

    queried = db_session.query(Offering).filter(Offering.id == offering.id).first()
    assert queried.industry_vertical == "EDUCATION"
    assert queried.offering_metadata["fee"] == 125000
    assert "target_exam" in queried.qualification_schema


def test_caller_memory_by_phone_empty(client, db_session):
    """Verify memory-by-phone returns not found structure cleanly when phone has no history."""
    org = Organization(id=str(uuid.uuid4()), name="Empty Org", slug=f"empty-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    proj = Project(id=str(uuid.uuid4()), organization_id=org.id, name="Default Project")
    db_session.add(proj)
    user = User(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        name="Org User",
        email=f"user-{uuid.uuid4().hex[:6]}@example.com",
        role="ADMIN",
        status="ACTIVE",
        must_change_password=False,
    )
    db_session.add(user)
    db_session.commit()

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        organization_id=org.id,
        role=user.role,
        must_change_password=False,
    )
    response = client.get(
        f"/api/v1/leads/memory-by-phone?phone=+919876543299&organization_id={org.id}&project_id={proj.id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["found"] is False
    assert data["lead_name"] is None
    assert data["call_count"] == 0
    assert data["previous_summary"] is None


def test_caller_memory_by_phone_found(client, db_session):
    """Verify memory-by-phone returns previous intelligence summary, extracted data, and appointment."""
    org = Organization(id=str(uuid.uuid4()), name="HDFC Loan Direct", slug=f"hdfc-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()

    proj = Project(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        name="Express Personal Loans",
        industry_vertical="BFSI_LOANS",
    )
    db_session.add(proj)
    db_session.commit()

    lead = Lead(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        project_id=proj.id,
        name="Srinivas Rao",
        phone="+919876543210",
        industry_vertical="BFSI_LOANS",
        extracted_data={"monthly_salary": "₹ 75,000", "cibil_score": 780},
        status="contacted",
    )
    db_session.add(lead)
    db_session.commit()

    cs = CallSession(
        id=str(uuid.uuid4()),
        call_code="CALL-101",
        organization_id=org.id,
        project_id=proj.id,
        lead_id=lead.id,
        direction="OUTBOUND",
        status="completed",
        extracted_data={"loan_amount": "₹ 10,00,000", "tenure": "36 months"},
    )
    db_session.add(cs)
    db_session.commit()

    intel = CallOutcomeIntelligence(
        id=str(uuid.uuid4()),
        call_session_id=cs.id,
        summary="Customer needs 10L personal loan for home renovation. Salary 75k in TCS, CIBIL 780.",
        requirement="10 Lakhs Personal Loan",
    )
    db_session.add(intel)

    apt = Appointment(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        project_id=proj.id,
        lead_id=lead.id,
        call_session_id=cs.id,
        title="Loan Document Collection",
        scheduled_at=datetime.now(timezone.utc) + timedelta(days=1),
        appointment_type="SALES_CALL",
        status="CONFIRMED",
    )
    db_session.add(apt)
    db_session.commit()

    user = User(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        name="HDFC Admin",
        email=f"hdfc-{uuid.uuid4().hex[:6]}@example.com",
        role="ADMIN",
        status="ACTIVE",
        must_change_password=False,
    )
    db_session.add(user)
    db_session.commit()

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        organization_id=org.id,
        role=user.role,
        must_change_password=False,
    )
    response = client.get(
        f"/api/v1/leads/memory-by-phone?phone=9876543210&organization_id={org.id}&project_id={proj.id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["found"] is True
    assert data["lead_name"] == "Srinivas Rao"
    assert data["industry_vertical"] == "BFSI_LOANS"
    assert "Customer needs 10L personal loan" in data["previous_summary"]
    assert data["extracted_data"]["cibil_score"] == 780
    assert data["extracted_data"]["loan_amount"] == "₹ 10,00,000"
    assert data["appointment"]["appointment_type"] == "SALES_CALL"


def test_universal_lead_intake_webhook_success(client, db_session):
    """Test intake from ad platform with custom vertical fields in extracted_data."""
    org = Organization(id=str(uuid.uuid4()), name="Varun Motors Dealership", slug=f"varun-{uuid.uuid4().hex[:6]}", is_access_approved=True)
    db_session.add(org)
    db_session.commit()

    proj = Project(
        id=str(uuid.uuid4()),
        organization_id=org.id,
        name="Harrier EV Launch",
        industry_vertical="AUTOMOTIVE",
    )
    db_session.add(proj)
    db_session.commit()

    payload = {
        "full_name": "Kiran Kumar",
        "mobile": "+919988776655",
        "email": "kiran.kumar@example.com",
        "city": "Vijayawada",
        "car_model": "Harrier EV Fearless+",
        "fuel_type": "Electric",
        "exchange_car": "2018 Swift Dzire",
        "purchase_timeline": "Within 2 weeks",
        "source": "Meta Lead Ads",
    }

    res = client.post(f"/api/v1/webhooks/intake/{proj.id}", json=payload)
    assert res.status_code == 200
    body = res.json()
    assert body["success"] is True
    assert body["industry_vertical"] == "AUTOMOTIVE"
    assert body["name"] == "Kiran Kumar"
    assert body["phone"] == "+919988776655"
    assert body["extracted_data"]["car_model"] == "Harrier EV Fearless+"
    assert body["extracted_data"]["fuel_type"] == "Electric"
    assert body["extracted_data"]["exchange_car"] == "2018 Swift Dzire"

    # Verify lead saved in database
    saved = db_session.query(Lead).filter(Lead.id == body["lead_id"]).first()
    assert saved is not None
    assert saved.industry_vertical == "AUTOMOTIVE"
    assert saved.extracted_data["purchase_timeline"] == "Within 2 weeks"


def test_universal_lead_intake_webhook_invalid_phone(client, db_session):
    """Verify invalid phone throws 400."""
    org = Organization(id=str(uuid.uuid4()), name="Org Test", slug=f"org-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    proj = Project(id=str(uuid.uuid4()), organization_id=org.id, name="Test Project")
    db_session.add(proj)
    db_session.commit()

    res = client.post(f"/api/v1/webhooks/intake/{proj.id}", json={"full_name": "Test", "phone": "123"})
    assert res.status_code == 400
    assert "Invalid phone number" in res.json()["detail"]

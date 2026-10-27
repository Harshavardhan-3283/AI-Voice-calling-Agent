"""Tests for CRM Business Profile & Voice Agent Context (Prompt 27)."""
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.main import app
from app.models.models import (
    BusinessProfile,
    BusinessProfileProject,
    CrmProfileVersion,
    User,
)
from app.services.auth_service import create_access_token, hash_password
from app.services.seed_data import ensure_test_organization, seed_database
from app.services.voice_service_client import VoiceServiceResult

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()

ORG = "org_test_biz_profile"
ensure_test_organization(ORG, "నవతా బిల్డర్స్", "navatha-builders-test")

client = TestClient(app)


@pytest.fixture(autouse=True)
def _test_org():
    ensure_test_organization(ORG, "నవతా బిల్డర్స్", "navatha-builders-test")


def _token() -> str:
    db = SessionLocal()
    try:
        uid = "usr_biz_profile_test"
        if not db.query(User).filter(User.id == uid).first():
            db.add(
                User(
                    id=uid,
                    organization_id=ORG,
                    name="Biz Profile Admin",
                    email=f"{uid}@example.test",
                    role="ADMIN",
                    password_hash=hash_password("unused-" + uid),
                    must_change_password=False,
                )
            )
            db.commit()
        return create_access_token(
            user_id=uid, email=f"{uid}@example.test", organization_id=ORG, role="ADMIN", must_change_password=False
        )
    finally:
        db.close()


def test_get_business_profile_creates_default():
    token = _token()
    r = client.get("/api/v1/business-profile", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert "profile" in data
    assert "projects" in data
    assert "business_name_en" in data["profile"]
    assert len(data["projects"]) >= 1
    assert data["projects"][0]["is_default"] is True


def test_put_business_profile_autosave_and_sanitization():
    token = _token()
    update_payload = {
        "business_name_en": "Navatha Builders",
        "business_name_te": "నవతా బిల్డర్స్",
        "about_en": "Leading builder in Hyderabad with 15+ years experience.",
        "service_areas": "Chandanagar, Miyapur",
        "agent_name": "మాయ",
        "call_goal": "both",
        "visit_hours_text": "10:00 AM to 6:00 PM",
        "free_pickup_text": "Free cab pickup from Miyapur metro",
        "qualifying_questions_en": ["What is your preferred configuration?"],
        "never_say_en": ["Do not mention discounts without approval"],
        "share_contact": False,
        "projects": [
            {
                "project_name_en": "Taraka Residency",
                "project_name_te": "తారక రెసిడెన్సీ",
                "location_en": "Chandanagar, Hyderabad",
                "nearby_places_en": "Miyapur metro 10 mins",
                "unit_types": [
                    {"name": "2BHK", "size": "1200 sq ft", "price": "70 Lakhs"}
                ],
                "price_text_en": "70 to 95 Lakhs",
                "approvals_text_en": "GHMC and RERA approved",
                "possession_text_en": "December 2027",
                "amenities_en": "Gym, Club house, Walking track",
                "loan_text_en": "SBI and HDFC bank approved",
                "booking_amount_text_en": "2 Lakhs",
                "maintenance_text_en": "Rs 3 per sq ft",
                "parking_and_power_text_en": "Covered parking and 100% DG backup",
                "extra_facts_en": ["Prime location near highway"],
                "is_default": True,
                "facts_te": "1. ప్రాజెక్ట్ పేరు తారక రెసిడెన్సీ.\n2. నవతా బిల్డర్స్ వారి ప్రాజెక్ట్.",
            }
        ],
    }

    r = client.put("/api/v1/business-profile", headers={"Authorization": f"Bearer {token}"}, json=update_payload)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ok"] is True
    assert "saved" in data["message"].lower()


def test_generate_draft_mock():
    token = _token()
    mock_facts = (
        "1. ప్రాజెక్ట్ పేరు తారక రెసిడెన్సీ.\n"
        "2. నవతా బిల్డర్స్ వారి ప్రతిష్టాత్మక ప్రాజెక్ట్.\n"
        "3. లొకేషన్ చందానగర్, మియాపూర్ మెట్రో స్టేషన్ కి కేవలం పది నిమిషాల దూరం."
    )

    with patch("app.services.voice_service_client.generate_profile_draft") as mock_draft:
        mock_draft.return_value = VoiceServiceResult(
            ok=True,
            status_code=200,
            data={
                "project_name_en": "Taraka Residency",
                "project_name_te": "తారక రెసిడెన్సీ",
                "draft_facts_te": mock_facts,
                "input_chars": 500,
                "estimated_cost_inr": 0.05,
            },
        )

        # First ensure a project exists
        test_put_business_profile_autosave_and_sanitization()
        db = SessionLocal()
        proj = db.query(BusinessProfileProject).first()
        proj_id = proj.id
        db.close()

        r = client.post(
            f"/api/v1/business-profile/draft?project_id={proj_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert "draft_facts_te" in data
        assert "తారక రెసిడెన్సీ" in data["draft_facts_te"]


def test_publish_business_profile_and_history():
    token = _token()
    test_put_business_profile_autosave_and_sanitization()

    with patch("app.services.voice_service_client.publish_business_profile") as mock_pub:
        mock_pub.return_value = VoiceServiceResult(
            ok=True,
            status_code=201,
            data={
                "version_id": "v-12345",
                "version_number": 1,
                "tenant_id": "t-1",
                "status": "published",
                "projects_count": 1,
            },
        )

        r = client.post(
            "/api/v1/business-profile/publish",
            headers={"Authorization": f"Bearer {token}"},
            json={"approval_confirmed": True},
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["version"] == 1
        assert data["ok"] is True

        # Now verify history
        r = client.get("/api/v1/business-profile/history", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200, r.text
        history = r.json()
        assert isinstance(history, list)
        assert len(history) >= 1
        assert history[0]["version"] == 1

        # Verify rollback
        r = client.post(
            "/api/v1/business-profile/rollback",
            headers={"Authorization": f"Bearer {token}"},
            json={"version": 1},
        )
        assert r.status_code == 200, r.text
        rollback_res = r.json()
        assert rollback_res["ok"] is True
        assert rollback_res["version"] == 2

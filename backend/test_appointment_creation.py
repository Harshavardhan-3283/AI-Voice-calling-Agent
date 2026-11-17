import uuid
import pytest
from datetime import datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.models import (
    Base,
    Organization,
    Lead,
    CallSession,
    Appointment,
)
from app.api.v1.calls import _sync_voice_snapshot
from app.api.v1.voice_events import _handle_call_completed


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    org = Organization(id="org_apt_test", name="Apt Test Org", slug="apt-test-org")
    session.add(org)
    lead = Lead(
        id="lead_apt_test",
        organization_id="org_apt_test",
        name="Sai Gagan",
        phone="+919876543210",
        status="CALLING",
    )
    session.add(lead)
    session.commit()

    yield session
    session.close()


def test_sync_voice_snapshot_creates_appointment_for_booking(db):
    call = CallSession(
        id="call_booking_1",
        call_code="CALL-BOOK-1",
        organization_id="org_apt_test",
        lead_id="lead_apt_test",
        status="CALLING",
        call_source="INSTANT_MANUAL",
    )
    db.add(call)
    db.commit()

    payload = {
        "status": "completed",
        "final": True,
        "booking": {
            "date": "2026-11-15",
            "time_slot": "11:00",
            "datetime": "2026-11-15T11:00:00+05:30",
            "location": "Project Experience Center",
        },
    }

    _sync_voice_snapshot(db, call, payload)

    apts = db.query(Appointment).filter(Appointment.call_session_id == call.id).all()
    assert len(apts) == 1
    apt = apts[0]
    assert apt.title == "Site Visit - Sai Gagan"
    assert apt.location_or_link == "Project Experience Center"
    assert apt.status == "UPCOMING"
    assert apt.appointment_source == "AI_VOICE_AGENT"

    lead = db.query(Lead).filter(Lead.id == "lead_apt_test").first()
    assert lead.status == "APPOINTMENT_BOOKED"


def test_sync_voice_snapshot_creates_appointment_for_callback(db):
    call = CallSession(
        id="call_callback_1",
        call_code="CALL-CB-1",
        organization_id="org_apt_test",
        lead_id="lead_apt_test",
        status="CALLING",
        call_source="INSTANT_MANUAL",
    )
    db.add(call)
    db.commit()

    payload = {
        "status": "completed",
        "final": True,
        "callback": {
            "date": "2026-11-04",
            "time": "18:00",
            "datetime": "2026-11-04T18:00:00+05:30",
            "requested_for": "2026-11-04T18:00:00+05:30",
        },
    }

    _sync_voice_snapshot(db, call, payload)

    apts = db.query(Appointment).filter(Appointment.call_session_id == call.id).all()
    assert len(apts) == 1
    apt = apts[0]
    assert apt.title == "Scheduled Consultation - Sai Gagan"
    assert apt.location_or_link == "Phone Call"
    assert apt.status == "UPCOMING"
    assert "2026-11-04" in str(apt.scheduled_at)
    assert apt.appointment_source == "AI_VOICE_AGENT"

    lead = db.query(Lead).filter(Lead.id == "lead_apt_test").first()
    assert lead.status == "APPOINTMENT_BOOKED"


def test_voice_event_call_completed_creates_appointment_for_callback(db):
    call = CallSession(
        id="call_event_cb_1",
        call_code="CALL-EVT-1",
        organization_id="org_apt_test",
        lead_id="lead_apt_test",
        voice_call_id="vc_event_cb_1",
        status="CALLING",
        call_source="INSTANT_AUTO",
    )
    db.add(call)
    db.commit()

    payload = {
        "status": "completed",
        "voice_call_id": "vc_event_cb_1",
        "crm_call_id": "call_event_cb_1",
        "crm_lead_id": "lead_apt_test",
        "crm_org_id": "org_apt_test",
        "callback": {
            "date": "2026-11-05",
            "time": "15:00",
            "datetime": "2026-11-05T15:00:00+05:30",
            "requested_for": "2026-11-05T15:00:00+05:30",
        },
    }

    _handle_call_completed(db, payload)
    db.commit()

    apts = db.query(Appointment).filter(Appointment.call_session_id == call.id).all()
    assert len(apts) == 1
    apt = apts[0]
    assert apt.title == "Scheduled Consultation - Sai Gagan"
    assert apt.location_or_link == "Phone Call"
    assert apt.status == "UPCOMING"

    lead = db.query(Lead).filter(Lead.id == "lead_apt_test").first()
    assert lead.status == "APPOINTMENT_BOOKED"

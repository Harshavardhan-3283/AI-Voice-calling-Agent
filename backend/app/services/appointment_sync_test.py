"""Appointment sync keeps one row and replaces the time when the caller changes it."""
from datetime import datetime

from app.services.appointment_sync import apply_booking


class Appointment:
    call_session_id = "column"

    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.notes = kwargs.get("notes")
        self.status = kwargs.get("status")
        self.scheduled_at = kwargs.get("scheduled_at")


class Lead:
    organization_id = "org"
    id = "lead"
    project_id = "project"


class Call:
    id = "call"
    call_source = "INSTANT_AUTO"


class DB:
    def __init__(self, row=None):
        self.row = row
        self.added = []

    def query(self, _cls):
        return self

    def filter(self, *_args):
        return self

    def first(self):
        return self.row

    def add(self, obj):
        self.added.append(obj)


def test_change_replaces_the_saved_time():
    existing = Appointment(
        notes="Booked Monday",
        status="SCHEDULED",
        scheduled_at=datetime(2026, 12, 7, 10, 0),
        title="Visit",
    )
    db = DB(existing)
    result = apply_booking(
        db,
        Lead(),
        Call(),
        {"datetime": "2026-12-09T10:00:00", "title": "Visit"},
        appointment_cls=Appointment,
        now=datetime(2026, 12, 9, 9, 0),
    )
    assert result["action"] == "updated"
    assert existing.scheduled_at == datetime(2026, 12, 9, 10, 0)
    assert "2026-12-07T10:00:00" in existing.notes
    assert db.added == []


def test_cancel_marks_the_same_row():
    existing = Appointment(notes="", status="SCHEDULED", scheduled_at=datetime(2026, 12, 7, 10, 0), title="Visit")
    result = apply_booking(DB(existing), Lead(), Call(), {"status": "CANCELLED"}, appointment_cls=Appointment)
    assert result["action"] == "cancelled"
    assert existing.status == "CANCELLED"


def test_first_booking_is_created_once():
    db = DB(None)
    result = apply_booking(
        db,
        Lead(),
        Call(),
        {"datetime": "2026-12-07T10:00:00"},
        appointment_cls=Appointment,
    )
    assert result["action"] == "created"
    assert len(db.added) == 1
    assert db.added[0].scheduled_at == datetime(2026, 12, 7, 10, 0)

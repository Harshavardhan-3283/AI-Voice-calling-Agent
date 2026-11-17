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
    CallRecording,
    ConversationMessage,
    CallOutcomeIntelligence,
    Appointment,
    Application,
    FollowUpMessage,
)
from app.services.lead_orchestrator import lead_orchestrator


@pytest.fixture
def db_session():
    # In-memory SQLite for fast, isolated test
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()

    # Seed an organization and lead
    org = Organization(id="org_test_clean", name="Test Real Estate", slug="test-re")
    session.add(org)
    lead = Lead(
        id="lead_test_clean",
        organization_id="org_test_clean",
        name="Sai Gagan",
        phone="+919876543210",
        status="PENDING_CALL",
    )
    session.add(lead)
    session.commit()

    yield session
    session.close()


def test_clean_replacement_answered_call_purges_unanswered_attempts(db_session):
    now = datetime.now(timezone.utc)
    root_call_id = "call_attempt_0"

    # Attempt 0: Failed / Unanswered
    call_0 = CallSession(
        id=root_call_id,
        call_code="MAN-1000",
        organization_id="org_test_clean",
        lead_id="lead_test_clean",
        direction="OUTBOUND",
        call_source="INSTANT_MANUAL",
        form_submission_id="app_123",
        status="Call Failed",
        outcome="TELEPHONY_DISPATCH_ERROR",
        duration_seconds=0,
        retry_attempt=0,
        original_call_id=None,
        created_at=now,
    )
    rec_0 = CallRecording(id="rec_0", call_session_id=call_0.id, storage_key="recordings/0.mp3", duration_seconds=0)
    app = Application(
        id="app_123",
        organization_id="org_test_clean",
        customer_name="Sai Gagan",
        phone="+919876543210",
        call_session_id=call_0.id,
    )
    db_session.add_all([call_0, rec_0, app])
    db_session.commit()

    # Attempt 1: Failed / Busy
    call_1 = CallSession(
        id="call_attempt_1",
        call_code="MAN-1001",
        organization_id="org_test_clean",
        lead_id="lead_test_clean",
        direction="OUTBOUND",
        call_source="INSTANT_MANUAL",
        form_submission_id="app_123",
        status="Busy",
        outcome="BUSY",
        duration_seconds=0,
        retry_attempt=1,
        original_call_id=root_call_id,
        created_at=now,
    )
    db_session.add(call_1)
    db_session.flush()

    # Purge should remove call_0 and keep call_1
    purged = lead_orchestrator.purge_prior_unanswered_attempts(db_session, call_1)
    db_session.commit()
    assert purged == 1

    # Verify only call_1 exists, and Application was re-linked to call_1
    remaining_calls = db_session.query(CallSession).all()
    assert len(remaining_calls) == 1
    assert remaining_calls[0].id == "call_attempt_1"
    assert db_session.query(Application).first().call_session_id == "call_attempt_1"
    assert db_session.query(CallRecording).filter(CallRecording.call_session_id == "call_attempt_0").first() is None

    # Now Attempt 2 is placed and ANSWERED (Call #5 in user's example)
    call_2 = CallSession(
        id="call_attempt_2",
        call_code="MAN-1002",
        organization_id="org_test_clean",
        lead_id="lead_test_clean",
        direction="OUTBOUND",
        call_source="INSTANT_MANUAL",
        form_submission_id="app_123",
        status="COMPLETED",
        outcome="CONVERSATION_COMPLETE",
        duration_seconds=180,
        retry_attempt=2,
        original_call_id=root_call_id,
        created_at=now,
    )
    rec_2 = CallRecording(id="rec_2", call_session_id=call_2.id, storage_key="recordings/2.mp3", duration_seconds=180)
    msg_2 = ConversationMessage(id="msg_2", call_session_id=call_2.id, speaker="AI", text="నమస్తే", language="te-IN")
    intel_2 = CallOutcomeIntelligence(id="intel_2", call_session_id=call_2.id, summary="Completed conversation")
    apt_2 = Appointment(
        id="apt_2",
        organization_id="org_test_clean",
        lead_id="lead_test_clean",
        call_session_id=call_1.id,  # Points to old call initially
        title="Consultation",
        scheduled_at=now,
    )
    db_session.add_all([call_2, rec_2, msg_2, intel_2, apt_2])
    db_session.flush()

    # Purge should clean up call_1 and keep only answered call_2
    purged_2 = lead_orchestrator.purge_prior_unanswered_attempts(db_session, call_2)
    db_session.commit()
    assert purged_2 == 1

    # Verify only call_2 exists!
    all_calls = db_session.query(CallSession).all()
    assert len(all_calls) == 1
    assert all_calls[0].id == "call_attempt_2"
    assert all_calls[0].duration_seconds == 180
    assert all_calls[0].status == "COMPLETED"

    # Verify Appointment and Application were re-linked to call_2
    assert db_session.query(Appointment).first().call_session_id == "call_attempt_2"
    assert db_session.query(Application).first().call_session_id == "call_attempt_2"

    # Verify recording, messages, and intelligence of call_2 are preserved intact
    assert db_session.query(CallRecording).filter(CallRecording.call_session_id == "call_attempt_2").first() is not None
    assert db_session.query(ConversationMessage).filter(ConversationMessage.call_session_id == "call_attempt_2").first() is not None
    assert db_session.query(CallOutcomeIntelligence).filter(CallOutcomeIntelligence.call_session_id == "call_attempt_2").first() is not None


def test_clean_replacement_when_all_attempts_unanswered(db_session):
    now = datetime.now(timezone.utc)
    root_call_id = "call_root"

    # Simulate 5 unanswered attempts (0, 1, 2, 3, 4)
    calls = []
    for i in range(5):
        c = CallSession(
            id=root_call_id if i == 0 else f"call_attempt_{i}",
            call_code=f"MAN-100{i}",
            organization_id="org_test_clean",
            lead_id="lead_test_clean",
            direction="OUTBOUND",
            call_source="INSTANT_MANUAL",
            status="No Answer" if i < 4 else "No Answer",
            outcome="NO_ANSWER",
            duration_seconds=0,
            retry_attempt=i,
            original_call_id=root_call_id if i > 0 else None,
            created_at=now,
        )
        calls.append(c)
        db_session.add(c)
        db_session.flush()

    # The 5th attempt (attempt 4) purges attempts 0..3
    latest_attempt = calls[-1]
    purged = lead_orchestrator.purge_prior_unanswered_attempts(db_session, latest_attempt)
    db_session.commit()

    assert purged == 4
    remaining = db_session.query(CallSession).all()
    assert len(remaining) == 1
    assert remaining[0].id == "call_attempt_4"
    assert remaining[0].retry_attempt == 4


def test_clean_replacement_does_not_purge_other_answered_calls(db_session):
    now = datetime.now(timezone.utc)

    # An earlier call from a previous campaign was successfully answered
    old_answered_call = CallSession(
        id="old_answered_call",
        call_code="MAN-OLD-999",
        organization_id="org_test_clean",
        lead_id="lead_test_clean",
        direction="OUTBOUND",
        call_source="INSTANT_MANUAL",
        status="COMPLETED",
        outcome="CONVERSATION_COMPLETE",
        duration_seconds=120,
        retry_attempt=0,
        original_call_id=None,
        created_at=now,
    )
    db_session.add(old_answered_call)
    db_session.commit()

    # New separate call chain
    new_call = CallSession(
        id="new_call_0",
        call_code="MAN-NEW-001",
        organization_id="org_test_clean",
        lead_id="lead_test_clean",
        direction="OUTBOUND",
        call_source="INSTANT_MANUAL",
        status="QUEUED",
        outcome="PENDING",
        duration_seconds=0,
        retry_attempt=0,
        original_call_id=None,
        created_at=now,
    )
    db_session.add(new_call)
    db_session.flush()

    purged = lead_orchestrator.purge_prior_unanswered_attempts(db_session, new_call)
    db_session.commit()

    assert purged == 0
    # Both calls must remain because old_answered_call is answered and in a separate chain
    assert db_session.query(CallSession).count() == 2


def test_clean_replacement_call_5_picked_up_exact_user_flow(db_session):
    """
    Exact user scenario:
    The agent called 5 times (Call 1, Call 2, Call 3, Call 4, Call 5).
    Customer picked at Call 5.
    Instead of forming 5 records (call, call#1, call#2, call#3, call#4, call#5),
    keep only Call #5 because the customer picked that call, and clean up empty recordings.
    """
    now = datetime.now(timezone.utc)
    root_call_id = "call_attempt_0"

    # Calls 1..4 (attempts 0..3) fail / unanswered
    for i in range(4):
        cid = root_call_id if i == 0 else f"call_attempt_{i}"
        call = CallSession(
            id=cid,
            call_code=f"MAN-100{i}",
            organization_id="org_test_clean",
            lead_id="lead_test_clean",
            direction="OUTBOUND",
            call_source="INSTANT_MANUAL",
            status="No Answer" if i % 2 == 0 else "Busy",
            outcome="NO_ANSWER" if i % 2 == 0 else "BUSY",
            duration_seconds=0,
            retry_attempt=i,
            original_call_id=root_call_id if i > 0 else None,
            created_at=now,
        )
        rec = CallRecording(id=f"rec_{i}", call_session_id=cid, storage_key=f"recordings/{cid}.mp3", duration_seconds=0)
        db_session.add_all([call, rec])
    db_session.commit()

    assert db_session.query(CallSession).count() == 4
    assert db_session.query(CallRecording).count() == 4

    # Call 5 (attempt 4) is placed and customer answers!
    call_5 = CallSession(
        id="call_attempt_4",
        call_code="MAN-1004",
        organization_id="org_test_clean",
        lead_id="lead_test_clean",
        direction="OUTBOUND",
        call_source="INSTANT_MANUAL",
        status="COMPLETED",
        outcome="CONVERSATION_COMPLETE",
        duration_seconds=210,
        retry_attempt=4,
        original_call_id=root_call_id,
        created_at=now,
    )
    rec_5 = CallRecording(
        id="rec_4",
        call_session_id="call_attempt_4",
        storage_key="recordings/call_attempt_4.mp3",
        duration_seconds=210,
    )
    msg_5 = ConversationMessage(
        id="msg_call_5",
        call_session_id="call_attempt_4",
        speaker="AI",
        text="నమస్కారం! నేను రియల్ ఎస్టేట్ అసిస్టెంట్ మాట్లాడుతున్నాను.",
        language="te-IN",
    )
    intel_5 = CallOutcomeIntelligence(
        id="intel_call_5",
        call_session_id="call_attempt_4",
        summary="Customer answered Call #5 and agreed on consultation.",
        sentiment="Positive",
    )
    db_session.add_all([call_5, rec_5, msg_5, intel_5])
    db_session.flush()

    # Run clean replacement
    purged = lead_orchestrator.purge_prior_unanswered_attempts(db_session, call_5)
    db_session.commit()

    # All 4 prior unanswered calls and their recordings are purged
    assert purged == 4

    # In the database: EXACTLY ONE CALL SESSION REMAINS!
    all_sessions = db_session.query(CallSession).all()
    assert len(all_sessions) == 1
    remaining = all_sessions[0]
    assert remaining.id == "call_attempt_4"
    assert remaining.retry_attempt == 4  # Represents Attempt 5
    assert remaining.duration_seconds == 210
    assert remaining.status == "COMPLETED"

    # Only 1 recording remains: Call 5's recording! Empty recordings 0..3 are gone!
    all_recs = db_session.query(CallRecording).all()
    assert len(all_recs) == 1
    assert all_recs[0].call_session_id == "call_attempt_4"
    assert all_recs[0].duration_seconds == 210

    # Call 5's conversation message and intelligence are intact
    assert db_session.query(ConversationMessage).count() == 1
    assert db_session.query(ConversationMessage).first().text.startswith("నమస్కారం")
    assert db_session.query(CallOutcomeIntelligence).count() == 1


"""One-off / administrative cleanup script to purge historical duplicate retry attempt records.

Implements Option A (Clean Replacement):
- For any retry chain with an answered call: keeps only the answered call, purging prior unanswered attempts.
- For any retry chain where all attempts failed: keeps only the latest attempt, purging earlier failed attempts.
- Re-links any linked Applications, Appointments, and FollowUpMessages to the remaining call.
"""
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.database import SessionLocal
from app.models.models import (
    CallSession,
    CallRecording,
    ConversationMessage,
    CallOutcomeIntelligence,
    Appointment,
    Application,
    FollowUpMessage,
    CallJob,
    Lead,
)
from app.services.lead_orchestrator import lead_orchestrator


def run_cleanup(dry_run: bool = True):
    db = SessionLocal()
    try:
        # Group calls by lead_id
        leads = db.query(Lead).all()
        total_purged = 0

        for lead in leads:
            calls = (
                db.query(CallSession)
                .filter(CallSession.lead_id == lead.id)
                .order_by(CallSession.created_at.asc())
                .all()
            )
            if len(calls) <= 1:
                continue

            # Group calls into chains by root_id
            chains = {}
            for c in calls:
                root_id = c.original_call_id or c.id
                chains.setdefault(root_id, []).append(c)

            for root_id, chain_calls in chains.items():
                if len(chain_calls) <= 1:
                    continue

                # Sort by retry_attempt ascending, created_at ascending
                sorted_calls = sorted(
                    chain_calls,
                    key=lambda x: (x.retry_attempt if x.retry_attempt is not None else 0, x.created_at or 0)
                )

                # Check if any call was answered
                answered_calls = [
                    c for c in sorted_calls
                    if (c.duration_seconds or 0) > 0
                    and not lead_orchestrator._is_retryable_outcome(c.outcome, c.status)
                    and str(c.status or "").upper() in ("COMPLETED", "ANSWERED", "APPOINTMENT BOOKED")
                ]

                if answered_calls:
                    # Keep the latest answered call
                    keeper = answered_calls[-1]
                else:
                    # Keep the latest attempt
                    keeper = sorted_calls[-1]

                to_purge = [c for c in sorted_calls if c.id != keeper.id]
                # Filter to_purge: only purge if unanswered
                to_purge = [
                    c for c in to_purge
                    if not (
                        (c.duration_seconds or 0) > 0
                        and not lead_orchestrator._is_retryable_outcome(c.outcome, c.status)
                        and str(c.status or "").upper() in ("COMPLETED", "ANSWERED", "APPOINTMENT BOOKED")
                    )
                ]

                if not to_purge:
                    continue

                print(f"[Lead {lead.name} ({lead.phone[-4:]})] Chain {root_id}: Keeping {keeper.id} ({keeper.call_code}, attempt {keeper.retry_attempt}, status {keeper.status}), Purging {len(to_purge)} call(s):")
                for p in to_purge:
                    print(f"   - {p.id} ({p.call_code}, attempt {p.retry_attempt}, status {p.status}, dur {p.duration_seconds}s)")

                if not dry_run:
                    for p in to_purge:
                        # Re-link FKs
                        db.query(Appointment).filter(Appointment.call_session_id == p.id).update(
                            {"call_session_id": keeper.id}, synchronize_session=False
                        )
                        db.query(Application).filter(Application.call_session_id == p.id).update(
                            {"call_session_id": keeper.id}, synchronize_session=False
                        )
                        db.query(FollowUpMessage).filter(FollowUpMessage.call_session_id == p.id).update(
                            {"call_session_id": keeper.id}, synchronize_session=False
                        )
                        db.query(CallJob).filter(CallJob.call_session_id == p.id).update(
                            {"call_session_id": keeper.id}, synchronize_session=False
                        )

                        # Delete child records
                        db.query(CallRecording).filter(CallRecording.call_session_id == p.id).delete(synchronize_session=False)
                        db.query(ConversationMessage).filter(ConversationMessage.call_session_id == p.id).delete(synchronize_session=False)
                        db.query(CallOutcomeIntelligence).filter(CallOutcomeIntelligence.call_session_id == p.id).delete(synchronize_session=False)

                        db.delete(p)
                        total_purged += 1

                    # Ensure keeper has original_call_id set to root_id
                    if not keeper.original_call_id:
                        keeper.original_call_id = root_id
                    db.flush()

        if not dry_run:
            db.commit()
            print(f"\nCleanup complete! Total purged: {total_purged} call sessions.")
        else:
            print(f"\nDry run complete! Run with --apply to commit changes.")
    finally:
        db.close()


if __name__ == "__main__":
    apply_changes = "--apply" in sys.argv
    run_cleanup(dry_run=not apply_changes)

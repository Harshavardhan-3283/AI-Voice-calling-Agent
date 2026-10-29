"""
Database helpers for tests / rare manual cleanup.

App startup must NEVER call purge_* — only Base.metadata.create_all / schema migrate.
seed_database() is schema-only (no deletes).
"""
from typing import Optional
import logging

from sqlalchemy.orm import Session
from app.core.database import SessionLocal, Base, engine
from app.models.models import (
    Organization,
    Invoice,
    AuditLog,
    FollowUpSettings,
    FollowUpMessage,
    FinanceRate,
    IntegrationConfig,
    ClientPaymentPeriod,
    AdminUser,
    CallJob,
    WebhookEvent,
)

logger = logging.getLogger(__name__)

# Legacy seeded demo tenants + automated-test fixture IDs ONLY.
# Do NOT include CLI-* — Master Creations assigns CLI-101, CLI-102, … to real clients.
DEMO_ORG_IDS = (
    "org_agent_01",
    "org_aura_realty",
    "org_kims_health",
    "org_apex_edtech",
    "org_varun_homes",
    "org_varun_motors",
    "org_manepally",
    "org_manepally_jewels",
    "org_sr_infra",
    "org_sv_solar",
    "org_devdoes",
    "org_test_01",
    "org_test_iso_a",
    "org_test_iso_b",
    "b82b8abb-e91f-4d8a-9d78-019d6f034233",
)

# Name markers for disposable test fixtures only (substring match on org.name).
# Keep this list narrow — broad markers previously deleted real clients.
DEMO_ORG_NAME_MARKERS = (
    "test client",
    "iso tenant",
)

# Mock admin accounts from older seeds (keep only env-bootstrapped admins).
DEMO_ADMIN_IDS = (
    "adm_kavitha",
    "adm_suresh",
    "adm_raghav",
    "admin_primary_001",
)

# Known mock finance rate IDs in PostgreSQL.
DEMO_FINANCE_RATE_IDS = (
    "rate_voice_active",
    "rate_voice_hist_1",
    "rate_voice_hist_2",
    "rate_dedicated_hour",
    "rate_priority_calling",
    "rate_current_02",
    "rate_historical_01",
    "rate_hourly_03",
    "rate_standard_01",
    "rate_enterprise_02",
    "rate_startup_03",
)


def _delete_org_by_id(db: Session, org_id: str) -> bool:
    """Remove an org and common child rows that may lack DB-level ON DELETE CASCADE."""
    from app.models.models import (
        User,
        Lead,
        AgentConfig,
        Application,
        Appointment,
        CallSession,
        Project,
        ClientRole,
        KnowledgeDocument,
        SubscriptionEnquiry,
        CallingSettings,
        ApiKey,
        BusinessProfile,
        CrmProfileVersion,
        RateHistory,
        DncAuditLog,
    )

    from app.models.models import (
        ConversationMessage,
        CallRecording,
        CallOutcomeIntelligence,
    )
    # Delete grandchild rows tied to CallSession before deleting CallSession
    try:
        session_ids = [s[0] for s in db.query(CallSession.id).filter(CallSession.organization_id == org_id).all()]
        if session_ids:
            db.query(ConversationMessage).filter(ConversationMessage.call_session_id.in_(session_ids)).delete(synchronize_session=False)
            db.query(CallRecording).filter(CallRecording.call_session_id.in_(session_ids)).delete(synchronize_session=False)
            db.query(CallOutcomeIntelligence).filter(CallOutcomeIntelligence.call_session_id.in_(session_ids)).delete(synchronize_session=False)
    except Exception:
        pass

    child_models = (
        Invoice,
        AuditLog,
        FollowUpMessage,
        FollowUpSettings,
        ClientPaymentPeriod,
        CallJob,
        DncAuditLog,
        RateHistory,
        ApiKey,
        CallingSettings,
        CrmProfileVersion,
        BusinessProfile,
        KnowledgeDocument,
        SubscriptionEnquiry,
        Appointment,
        Application,
        CallSession,
        Lead,
        AgentConfig,
        ClientRole,
        User,
        Project,
    )
    for model in child_models:
        try:
            db.query(model).filter(model.organization_id == org_id).delete(synchronize_session=False)
        except Exception:
            pass
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        return False
    db.delete(org)
    return True


def _collect_purge_ids(db: Session) -> list[str]:
    """IDs safe to delete on startup — never Master Creations CLI-* tenants."""
    ids: set[str] = set(DEMO_ORG_IDS)
    for org in db.query(Organization).all():
        oid = org.id or ""
        name = (org.name or "").strip().lower()
        # Explicit automated-test prefix only
        if oid.startswith("org_test_"):
            ids.add(oid)
            continue
        # Never purge real signup / Master Creations tenants
        if oid.startswith("CLI-"):
            continue
        if any(marker in name for marker in DEMO_ORG_NAME_MARKERS):
            ids.add(oid)
    return sorted(ids)


def purge_demo_organizations(db: Optional[Session] = None) -> int:
    own = db is None
    if own:
        db = SessionLocal()
    removed = 0
    try:
        for org_id in _collect_purge_ids(db):
            if _delete_org_by_id(db, org_id):
                removed += 1
        if removed:
            db.commit()
        else:
            db.rollback()
    except Exception:
        db.rollback()
        raise
    finally:
        if own:
            db.close()
    return removed


def purge_all_organizations(db: Optional[Session] = None) -> int:
    own = db is None
    if own:
        db = SessionLocal()
    removed = 0
    try:
        for org in db.query(Organization).all():
            if _delete_org_by_id(db, org.id):
                removed += 1
        if removed:
            db.commit()
        else:
            db.rollback()
    except Exception:
        db.rollback()
        raise
    finally:
        if own:
            db.close()
    return removed


def _is_mock_finance_rate(rate: FinanceRate) -> bool:
    rid = (rate.id or "").lower()
    if rate.id in DEMO_FINANCE_RATE_IDS:
        return True
    # Legacy seed id patterns — real Master-created rates use rate_{timestamp}_{hex}
    for prefix in (
        "rate_voice_",
        "rate_dedicated_",
        "rate_priority_",
        "rate_current_",
        "rate_historical_",
        "rate_hourly_",
        "rate_hist_",
        "rate_standard_",
        "rate_enterprise_",
        "rate_startup_",
    ):
        if rid.startswith(prefix):
            return True
    return False


def purge_mock_finance_and_platform_data(
    db: Optional[Session] = None,
    *,
    wipe_all_finance_rates: bool = False,
) -> dict:
    """
    Wipe mock finance rates, invoices, payment periods, audit logs,
    orphan call jobs / webhook events, and non-primary mock admins.

    Real rates created via Finance Setup (rate_<timestamp>_…) are kept unless
    wipe_all_finance_rates=True (one-shot clean slate).
    """
    own = db is None
    if own:
        db = SessionLocal()
    counts = {
        "finance_rates": 0,
        "invoices": 0,
        "payment_periods": 0,
        "audit_logs": 0,
        "call_jobs": 0,
        "webhook_events": 0,
        "mock_admins": 0,
        "integration_usage_reset": 0,
    }
    try:
        if wipe_all_finance_rates:
            counts["finance_rates"] = db.query(FinanceRate).delete(synchronize_session=False)
        else:
            for rate in db.query(FinanceRate).all():
                if _is_mock_finance_rate(rate):
                    db.delete(rate)
                    counts["finance_rates"] += 1

        # Only wipe invoices tied to known demo / missing orgs — never blast all invoices
        for inv in db.query(Invoice).all():
            org_id = inv.organization_id or ""
            if (
                org_id in DEMO_ORG_IDS
                or org_id.startswith("org_test_")
                or not db.query(Organization).filter(Organization.id == org_id).first()
            ):
                db.delete(inv)
                counts["invoices"] += 1
        # Orphan payment rows for deleted demo orgs / leftover mock periods
        for period in db.query(ClientPaymentPeriod).all():
            org_id = period.organization_id or ""
            if (
                org_id in DEMO_ORG_IDS
                or org_id.startswith("org_test_")
                or org_id.startswith("org_kar_")
                or not db.query(Organization).filter(Organization.id == org_id).first()
            ):
                db.delete(period)
                counts["payment_periods"] += 1

        # Do not delete the entire audit log on every startup
        for log in db.query(AuditLog).all():
            org_id = getattr(log, "organization_id", None) or ""
            if (
                org_id in DEMO_ORG_IDS
                or str(org_id).startswith("org_test_")
                or (
                    org_id
                    and not db.query(Organization).filter(Organization.id == org_id).first()
                )
            ):
                db.delete(log)
                counts["audit_logs"] += 1
        # Jobs / webhooks tied to missing orgs
        for job in db.query(CallJob).all():
            if not db.query(Organization).filter(Organization.id == job.organization_id).first():
                db.delete(job)
                counts["call_jobs"] += 1
        for ev in db.query(WebhookEvent).all():
            org_id = getattr(ev, "organization_id", None) or ""
            if org_id and not db.query(Organization).filter(Organization.id == org_id).first():
                db.delete(ev)
                counts["webhook_events"] += 1

        for admin_id in DEMO_ADMIN_IDS:
            n = db.query(AdminUser).filter(AdminUser.id == admin_id).delete(synchronize_session=False)
            counts["mock_admins"] += n

        for integ in db.query(IntegrationConfig).all():
            if integ.usage_stats:
                integ.usage_stats = {}
                counts["integration_usage_reset"] += 1

        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        if own:
            db.close()
    return counts


def purge_firestore_mock_collections() -> dict:
    """No-op — PostgreSQL is the only CRM store; Firebase client is unused."""
    return {}


def purge_firestore_clients() -> int:
    return 0


def ensure_test_organization(
    org_id: str = "org_test_01",
    name: str = "Test Client Org",
    slug: str = "test-client-org",
) -> Organization:
    """Disposable org for automated tests only — purged again on next seed/startup."""
    db = SessionLocal()
    try:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if org:
            return org
        org = Organization(
            id=org_id,
            name=name,
            slug=slug,
            industry="Testing",
            status="ACTIVE",
            billing_status="ACTIVE",
            concurrency_limit=2,
        )
        db.add(org)
        db.commit()
        db.refresh(org)
        return org
    finally:
        db.close()


def seed_database():
    """Ensure SQLAlchemy tables exist. Never deletes organizations, users, or CRM data.

    Purge helpers in this module are opt-in only (manual CLI / tests) — they must
    not run on API process start or uvicorn reload.
    """
    Base.metadata.create_all(bind=engine)
    logger.info("[seed] Schema ensured — no data purge on startup")


if __name__ == "__main__":
    print(
        "Refusing automatic wipe. seed_database() only creates tables.\n"
        "To purge demo fixtures intentionally, call purge_demo_organizations() "
        "or purge_all_organizations() from a one-off script — never from app startup."
    )

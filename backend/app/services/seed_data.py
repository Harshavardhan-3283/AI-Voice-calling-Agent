"""
Database bootstrap — schema only. No demo / mock data.

Master-created clients and admin-created finance rates are the only business data.
Automated-test fixtures and legacy mock seeds are purged on every startup.
"""
from typing import Optional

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

# Legacy seeded demo tenants + automated-test fixture IDs.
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
    # Legacy SQL seed (removed) — asus demo client UUID
    "b82b8abb-e91f-4d8a-9d78-019d6f034233",
)

DEMO_ORG_NAME_MARKERS = (
    "test client",
    "iso tenant",
    "apollo care",
    "apollo super",
    "devdoes",
    "phani exports",
    "gagan exports",
    "asus",
    "arunya",
)

# Mock admin accounts from older seeds (keep only env-bootstrapped admins).
DEMO_ADMIN_IDS = (
    "adm_kavitha",
    "adm_suresh",
    "adm_raghav",
    "admin_primary_001",
)

# Known mock finance rate document IDs (SQL + Firestore).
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

FIRESTORE_MOCK_COLLECTIONS = (
    "clients",
    "finance_rates",
    "integrations",
    "audit_logs",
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
    ids: set[str] = set(DEMO_ORG_IDS)
    for org in db.query(Organization).all():
        oid = org.id or ""
        name = (org.name or "").strip().lower()
        if oid.startswith("org_test_"):
            ids.add(oid)
        if any(marker in name for marker in DEMO_ORG_NAME_MARKERS):
            ids.add(oid)
        if oid.startswith("CLI-CLI-"):
            ids.add(oid)
        if oid.startswith("CLI-") and oid[4:].isdigit():
            try:
                n = int(oid[4:])
                if 109 <= n <= 200:
                    ids.add(oid)
            except ValueError:
                pass
        if name == "harsha":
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

        counts["invoices"] = db.query(Invoice).delete(synchronize_session=False)
        # Orphan payment rows for deleted demo orgs / all leftover mock periods
        for period in db.query(ClientPaymentPeriod).all():
            org_id = period.organization_id or ""
            if (
                org_id in DEMO_ORG_IDS
                or org_id.startswith("org_test_")
                or org_id.startswith("org_kar_")
                or (org_id.startswith("CLI-") and org_id[4:].isdigit() and 109 <= int(org_id[4:]) <= 200)
                or not db.query(Organization).filter(Organization.id == org_id).first()
            ):
                db.delete(period)
                counts["payment_periods"] += 1

        counts["audit_logs"] = db.query(AuditLog).delete(synchronize_session=False)
        # Jobs / webhooks tied to missing orgs
        for job in db.query(CallJob).all():
            if not db.query(Organization).filter(Organization.id == job.organization_id).first():
                db.delete(job)
                counts["call_jobs"] += 1
        counts["webhook_events"] = db.query(WebhookEvent).delete(synchronize_session=False)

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
    """No-op when Firebase is disabled (PostgreSQL is primary)."""
    counts: dict[str, int] = {}
    try:
        from app.core.config import settings
        from app.core.firebase import get_firestore_client

        if not settings.USE_FIREBASE_DB:
            return counts
        fs = get_firestore_client()
        if not fs:
            return counts
        for col in FIRESTORE_MOCK_COLLECTIONS:
            removed = 0
            for doc in fs.collection(col).stream():
                doc.reference.delete()
                removed += 1
            counts[col] = removed
    except Exception:
        pass
    return counts


def purge_firestore_clients() -> int:
    return purge_firestore_mock_collections().get("clients", 0)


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
    """Ensure tables exist; purge legacy mock orgs, finance rates, and Firestore mocks."""
    Base.metadata.create_all(bind=engine)
    db: Session = SessionLocal()
    try:
        purge_demo_organizations(db)
        purge_mock_finance_and_platform_data(db)
    except Exception:
        db.rollback()
    finally:
        db.close()
    purge_firestore_mock_collections()


if __name__ == "__main__":
    n = purge_all_organizations()
    f = purge_mock_finance_and_platform_data(wipe_all_finance_rates=True)
    fs = purge_firestore_mock_collections()
    print(f"Clean slate: orgs={n}, finance/platform={f}, firestore={fs}")

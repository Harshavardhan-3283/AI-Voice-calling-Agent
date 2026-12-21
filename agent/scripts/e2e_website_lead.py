#!/usr/bin/env python3
"""
E2E Website Lead Intake Test Suite (Prompt 28 R10)
Tests:
- API key generation (publishable & secret)
- Public lead intake with cryptographic proof of consent
- Database persistence of consent proof & call status
- Negative test matrix:
  1. Missing key -> 401
  2. Secret key in browser (with Origin) -> 403
  3. Disallowed origin -> 403
  4. Missing consent -> 422
  5. Invalid phone -> 422
  6. Honeypot filled -> 202 discarded, no DB record
  7. Rate limit -> 429
  8. Deduplication -> 202 deduplicated
- Signed voice event webhook (call.completed) -> lead status & timeline update
- Automated cleanup unless --keep-data is passed
"""

import argparse
import hashlib
import hmac
import json
import os
import sys
import time
import uuid

# Ensure backend path is on sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
# CRM checkout: $CRM_DIR, else agent-repo/ inside this project, else the parent folder
# (when this project is the agent/ folder of the CRM repo).
CRM_DIR = os.environ.get("CRM_DIR") or (
    os.path.join(PROJECT_ROOT, "agent-repo")
    if os.path.isdir(os.path.join(PROJECT_ROOT, "agent-repo", "backend"))
    else os.path.dirname(PROJECT_ROOT)
)
BACKEND_DIR = os.path.join(CRM_DIR, "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)
os.chdir(BACKEND_DIR)

from fastapi.testclient import TestClient
from app.main import app
from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.services.seed_data import seed_database
from app.models.models import Organization, ApiKey, Lead, User
from app.services.api_key_service import create_api_key

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()

client = TestClient(app)

PASS = "\033[92mPASS\033[0m"
FAIL = "\033[91mFAIL\033[0m"


def main():
    parser = argparse.ArgumentParser(description="E2E Website Lead Intake Test")
    parser.add_argument("--keep-data", action="store_true", help="Keep test database rows after test")
    args = parser.parse_args()

    results = []

    def record(name: str, passed: bool, detail: str = ""):
        results.append((name, passed, detail))
        status = PASS if passed else FAIL
        print(f"[{status}] {name} {f'({detail})' if detail else ''}")

    db = SessionLocal()
    test_run_id = uuid.uuid4().hex[:8]
    org_id = f"org_e2e_{test_run_id}"
    allowed_origin = "https://vennelaheights.example.com"
    disallowed_origin = "https://unauthorized-site.com"

    try:
        print("\n=== E2E WEBSITE LEAD INTAKE TEST MATRIX ===")

        # 0. Setup test organization & admin user
        org = Organization(
            id=org_id,
            name="Vennela Heights E2E",
            slug=f"vennela-e2e-{test_run_id}",
            status="ACTIVE",
            auto_call_new_leads=True,
            auto_call_delay_seconds=0,
            auto_call_sources=["website"],
        )
        db.add(org)

        admin_user = User(
            id=f"usr_e2e_{test_run_id}",
            organization_id=org_id,
            email=f"admin_{test_run_id}@example.com",
            name="E2E Admin",
            role="ADMIN",
            password_hash="test_hash",
            must_change_password=False,
        )
        db.add(admin_user)
        db.commit()

        # Create publishable and secret keys
        _, pub_raw_key = create_api_key(
            db=db,
            org_id=org_id,
            name="E2E Publishable Form Key",
            key_type="publishable",
            allowed_origins=[allowed_origin, "http://localhost:3000"],
            created_by=admin_user.id,
        )
        _, sec_raw_key = create_api_key(
            db=db,
            org_id=org_id,
            name="E2E Secret Server Key",
            key_type="secret",
            allowed_origins=[],
            created_by=admin_user.id,
        )

        test_phone = f"+9198{int(time.time()) % 100000000:08d}"
        consent_statement = "నేను వెన్నెల హైట్స్ ప్రతినిధి నుండి వాయిస్ కాల్ ద్వారా వివరాలు పొందడానికి అంగీకరిస్తున్నాను."

        # 1. Positive Lead Submission
        lead_payload = {
            "name": "Kiran Kumar",
            "phone": test_phone,
            "email": "kiran@example.com",
            "notes": "Interested in 3BHK East Facing unit",
            "consent_given": True,
            "consent_text": consent_statement,
            "source_url": f"{allowed_origin}/contact",
        }
        res = client.post(
            "/api/v1/public/leads",
            json=lead_payload,
            headers={
                "X-Api-Key": pub_raw_key,
                "Origin": allowed_origin,
                "X-Forwarded-For": "203.0.113.10",
            },
        )
        t1_ok = res.status_code == 201 and "lead_id" in res.json()
        created_lead_id = res.json().get("lead_id") if t1_ok else None
        record("T1: Positive Lead Intake (Publishable Key + Allowed Origin)", t1_ok, f"Status: {res.status_code}")

        # 2. Database Verification
        lead_db = db.query(Lead).filter(Lead.id == created_lead_id).first() if created_lead_id else None
        clean_10 = "".join(ch for ch in test_phone if ch.isdigit())[-10:]
        t2_ok = (
            lead_db is not None
            and lead_db.name == "Kiran Kumar"
            and lead_db.phone in (test_phone, clean_10)
            and bool(lead_db.consent_text)
            and bool(lead_db.consent_hash)
            and len(lead_db.consent_hash) == 64
            and lead_db.call_status in ["QUEUED", "DISPATCHED", "SKIPPED", "PENDING_DISPATCH"]
        )
        record(
            "T2: Database Persistence & Consent Proof Hash",
            t2_ok,
            f"Hash: {lead_db.consent_hash[:16]}... Call: {lead_db.call_status}" if lead_db else "No lead",
        )

        # 3. Call Dispatch / Skip Status Verification
        t3_ok = lead_db is not None and lead_db.call_status in ["QUEUED", "DISPATCHED", "SKIPPED", "PENDING_DISPATCH"]
        record("T3: Automatic Call Dispatch / Gate Evaluation", t3_ok, f"Status: {lead_db.call_status if lead_db else 'N/A'}")

        # 4. Negative: Missing Key
        res_no_key = client.post("/api/v1/public/leads", json=lead_payload)
        t4_ok = res_no_key.status_code == 401
        record("T4: Rejection of Request Missing API Key", t4_ok, f"Status: {res_no_key.status_code}")

        # 5. Negative: Secret Key in Browser
        res_sec_browser = client.post(
            "/api/v1/public/leads",
            json=lead_payload,
            headers={"X-Api-Key": sec_raw_key, "Origin": allowed_origin},
        )
        t5_ok = res_sec_browser.status_code == 403
        record("T5: Rejection of Secret Key in Browser (Origin header present)", t5_ok, f"Status: {res_sec_browser.status_code}")

        # 6. Negative: Disallowed Origin
        res_bad_origin = client.post(
            "/api/v1/public/leads",
            json=lead_payload,
            headers={"X-Api-Key": pub_raw_key, "Origin": disallowed_origin},
        )
        t6_ok = res_bad_origin.status_code == 403
        record("T6: Rejection of Disallowed Origin", t6_ok, f"Status: {res_bad_origin.status_code}")

        # 7. Negative: Missing Consent
        bad_consent_payload = dict(lead_payload)
        bad_consent_payload["consent_given"] = False
        bad_consent_payload["phone"] = f"+9198{int(time.time() + 10) % 100000000:08d}"
        res_no_consent = client.post(
            "/api/v1/public/leads",
            json=bad_consent_payload,
            headers={"X-Api-Key": pub_raw_key, "Origin": allowed_origin},
        )
        t7_ok = res_no_consent.status_code == 422
        record("T7: Rejection of Submission Missing Consent", t7_ok, f"Status: {res_no_consent.status_code}")

        # 8. Negative: Invalid Phone
        bad_phone_payload = dict(lead_payload)
        bad_phone_payload["phone"] = "not_a_valid_number_123"
        res_bad_phone = client.post(
            "/api/v1/public/leads",
            json=bad_phone_payload,
            headers={"X-Api-Key": pub_raw_key, "Origin": allowed_origin},
        )
        t8_ok = res_bad_phone.status_code == 422
        record("T8: Rejection of Invalid Phone Format", t8_ok, f"Status: {res_bad_phone.status_code}")

        # 9. Negative: Honeypot Filled
        hp_phone = f"+9198{int(time.time() + 20) % 100000000:08d}"
        hp_payload = dict(lead_payload)
        hp_payload["phone"] = hp_phone
        hp_payload["hp"] = "I am a web scraper spam bot"
        res_hp = client.post(
            "/api/v1/public/leads",
            json=hp_payload,
            headers={"X-Api-Key": pub_raw_key, "Origin": allowed_origin},
        )
        # Should return 202 Accepted but discard lead without saving to DB
        hp_lead_in_db = db.query(Lead).filter(Lead.phone == hp_phone).first()
        t9_ok = res_hp.status_code == 202 and hp_lead_in_db is None
        record("T9: Honeypot Spam Discard (HTTP 202, no DB record)", t9_ok, f"Status: {res_hp.status_code}, DB record: {hp_lead_in_db is not None}")

        # 10. Negative: Rate Limiting
        # Trigger 21 requests from a dedicated test IP
        rate_ip = "198.51.100.99"
        got_429 = False
        for idx in range(25):
            r_rate = client.post(
                "/api/v1/public/leads",
                json={
                    "name": f"Spam {idx}",
                    "phone": f"+9198{idx:08d}",
                    "consent_given": True,
                    "consent_text": consent_statement,
                },
                headers={
                    "X-Api-Key": pub_raw_key,
                    "Origin": allowed_origin,
                    "X-Forwarded-For": rate_ip,
                },
            )
            if r_rate.status_code == 429:
                got_429 = True
                break
        record("T10: Rate Limiting Enforcement (HTTP 429 on surge)", got_429, f"Triggered 429: {got_429}")

        # 11. Deduplication (Same phone within 24 hours)
        dedup_payload = dict(lead_payload)
        dedup_payload["phone"] = test_phone  # Same phone as T1
        res_dedup = client.post(
            "/api/v1/public/leads",
            json=dedup_payload,
            headers={
                "X-Api-Key": pub_raw_key,
                "Origin": allowed_origin,
                "X-Forwarded-For": "203.0.113.50",
            },
        )
        t11_ok = res_dedup.status_code == 202 and "deduplicated" in json.dumps(res_dedup.json()).lower()
        record("T11: 24-Hour Deduplication (HTTP 202, no duplicate call)", t11_ok, f"Status: {res_dedup.status_code}")

        # 12. Voice Webhook Signed Event Delivery
        from app.core.config import settings
        webhook_secret = (
            getattr(settings, "VOICE_WEBHOOK_SECRET", None)
            or getattr(settings, "VOICE_SERVICE_KEY", None)
            or ""
        ).strip().encode("utf-8")
        if not webhook_secret:
            record("T12: Signed Voice Webhook Processing & Lead Status Update", False,
                   "VOICE_WEBHOOK_SECRET or VOICE_SERVICE_KEY is not configured")
        else:
            now_ts = int(time.time())
            event_payload = {
                "type": "call.completed",
                "payload": {
                    "crm_lead_id": created_lead_id,
                    "crm_org_id": org_id,
                    "voice_call_id": f"call_{uuid.uuid4().hex[:8]}",
                    "status": "COMPLETED",
                    "outcome": "INTERESTED",
                    "duration_seconds": 92,
                    "summary": "Customer interested in 3BHK unit, requested brochure.",
                    "booking": None,
                    "transcript": [
                        {"speaker": "AI", "text": "నమస్కారం అండి, వెన్నెల హైట్స్ నుండి మాట్లాడుతున్నాను.", "timestamp": 0.0},
                        {"speaker": "LEAD", "text": "అవును, 3BHK వివరాలు కావాలి.", "timestamp": 4.5},
                    ],
                },
            }
            body_bytes = json.dumps(event_payload).encode("utf-8")
            signature = hmac.new(
                webhook_secret,
                f"{now_ts}.".encode("utf-8") + body_bytes,
                hashlib.sha256,
            ).hexdigest()

            res_webhook = client.post(
                "/api/v1/voice/events",
                content=body_bytes,
                headers={
                    "Content-Type": "application/json",
                    "X-Voice-Event-Id": f"evt_{uuid.uuid4().hex[:12]}",
                    "X-Voice-Timestamp": str(now_ts),
                    "X-Voice-Signature": signature,
                },
            )
            db.expire_all()
            lead_db_refreshed = db.query(Lead).filter(Lead.id == created_lead_id).first()
            t12_ok = res_webhook.status_code == 200 and lead_db_refreshed is not None and lead_db_refreshed.status == "INTERESTED"
            record(
                "T12: Signed Voice Webhook Processing & Lead Status Update",
                t12_ok,
                f"Status: {res_webhook.status_code}, Lead Status: {lead_db_refreshed.status if lead_db_refreshed else 'N/A'}",
            )

    finally:
        if not args.keep_data:
            print("\nCleaning up test artifacts...")
            try:
                db.query(Lead).filter(Lead.organization_id == org_id).delete()
                db.query(ApiKey).filter(ApiKey.organization_id == org_id).delete()
                db.query(User).filter(User.organization_id == org_id).delete()
                db.query(Organization).filter(Organization.id == org_id).delete()
                db.commit()
                print("Cleanup complete.")
            except Exception as e:
                print(f"Cleanup error (ignored): {e}")
        db.close()

    # Summary Table
    print("\n" + "=" * 70)
    print(f"{'TEST CASE':<52} | {'RESULT':<6}")
    print("=" * 70)
    all_passed = True
    for name, passed, detail in results:
        status_str = "PASS" if passed else "FAIL"
        if not passed:
            all_passed = False
        print(f"{name:<52} | {status_str:<6}")
    print("=" * 70)

    if all_passed:
        print("\nALL 12 E2E TESTS PASSED SUCCESSFULLY! (Exit 0)\n")
        sys.exit(0)
    else:
        print("\nSOME TESTS FAILED! (Exit 1)\n")
        sys.exit(1)


if __name__ == "__main__":
    main()

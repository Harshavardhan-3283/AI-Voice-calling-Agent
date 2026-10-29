"""Timed lookup of a business enquiry by id via the app engine. No secrets printed."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

# Prefer backend/.env over inherited shell env (avoids leftover sqlite DATABASE_URL from tests)
env_path = Path(__file__).resolve().parents[1] / ".env"
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k:
            os.environ[k] = v

# Force short connect timeout for libpq / psycopg
os.environ["PGCONNECT_TIMEOUT"] = "5"

TARGET = sys.argv[1] if len(sys.argv) > 1 else "BENQ-1793190137-B1C5"
DEADLINE = time.time() + 15

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

raw = os.environ.get("DATABASE_URL") or "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/voice_crm"
if raw.startswith("postgresql://"):
    raw = raw.replace("postgresql://", "postgresql+psycopg://", 1)

parsed = urlparse(raw.replace("postgresql+psycopg", "postgresql", 1))
safe_dsn = f"{parsed.scheme}://{parsed.hostname}:{parsed.port or 5432}/{parsed.path.lstrip('/')} (user={parsed.username or '?'})"
print(f"engine_target={safe_dsn}")
print(f"dialect_hint={'sqlite' if raw.startswith('sqlite') else 'postgres'}")

connect_args = {}
if raw.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
else:
    # psycopg3: connect_timeout in seconds
    connect_args = {"connect_timeout": 5}

engine = create_engine(
    raw,
    pool_pre_ping=True,
    pool_size=1,
    max_overflow=0,
    connect_args=connect_args,
)

try:
    with engine.connect() as conn:
        if not raw.startswith("sqlite"):
            conn.execute(text("SET statement_timeout = '5000'"))  # 5s
        # Confirm table
        try:
            n = conn.execute(text("SELECT COUNT(*) FROM business_enquiries")).scalar()
            print(f"business_enquiries_count={n}")
        except SQLAlchemyError as e:
            print(f"table_error={type(e).__name__}: {e}")
            sys.exit(2)

        row = conn.execute(
            text(
                "SELECT id, company_name, status, monthly_lead_volume, created_at "
                "FROM business_enquiries WHERE id = :id"
            ),
            {"id": TARGET},
        ).mappings().first()

        if row:
            print(f"found=true id={row['id']} status={row['status']} company={row['company_name']!r} volume={row['monthly_lead_volume']}")
            print(f"created_at={row['created_at']}")
        else:
            print(f"found=false id={TARGET}")
            order_sql = (
                "ORDER BY created_at DESC LIMIT 5"
                if raw.startswith("sqlite")
                else "ORDER BY created_at DESC NULLS LAST LIMIT 5"
            )
            recent = conn.execute(
                text(f"SELECT id, status, company_name FROM business_enquiries {order_sql}")
            ).mappings().all()
            print(f"recent_rows={len(recent)}")
            for r in recent:
                print(f"  {r['id']} | {r['status']} | {r['company_name']}")
except Exception as e:
    print(f"query_failed={type(e).__name__}: {e}")
    sys.exit(1)
finally:
    engine.dispose()

if time.time() > DEADLINE:
    print("warning=exceeded_soft_deadline")
print("done")

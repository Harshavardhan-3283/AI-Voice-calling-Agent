"""Export SQLAlchemy CRM models into database/database.sql (fresh CREATE only).

All columns belong in CREATE TABLE — do not append ALTER ADD COLUMN blocks.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.core.database import Base
import app.models.models  # noqa: F401


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    target = root / "database" / "database.sql"

    lines: list[str] = [
        "-- =============================================================================",
        "-- database.sql  —  CRM Portal (PostgreSQL: voice_crm)",
        "-- Fresh schema only: every column lives in its CREATE TABLE (no ALTER ADD list).",
        "-- No seed / demo data. No duplicate schema files.",
        "--",
        "-- ORM mirror : backend/app/models/models.py",
        "-- Apply      : python backend/scripts/setup_postgres_crm.py [--drop]",
        "-- =============================================================================",
        "",
        'CREATE EXTENSION IF NOT EXISTS "pgcrypto";',
        'CREATE EXTENSION IF NOT EXISTS "uuid-ossp";',
        "",
        "SET client_encoding = 'UTF8';",
        "SET timezone = 'UTC';",
        "",
    ]

    dialect = postgresql.dialect()
    for table in Base.metadata.sorted_tables:
        lines.append("-- ------------------------------------------------------------------------------")
        lines.append(f"-- TABLE: {table.name}")
        lines.append("-- ------------------------------------------------------------------------------")
        ddl = str(CreateTable(table).compile(dialect=dialect)).strip()
        ddl = ddl.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1)
        lines.append(ddl + ";")
        lines.append("")
        for idx in table.indexes:
            try:
                iddl = str(CreateIndex(idx).compile(dialect=dialect)).strip()
                if not iddl:
                    continue
                upper = iddl.upper()
                if "IF NOT EXISTS" not in upper:
                    if upper.startswith("CREATE UNIQUE INDEX"):
                        iddl = iddl.replace(
                            "CREATE UNIQUE INDEX", "CREATE UNIQUE INDEX IF NOT EXISTS", 1
                        )
                    else:
                        iddl = iddl.replace("CREATE INDEX", "CREATE INDEX IF NOT EXISTS", 1)
                lines.append(iddl + ";")
            except Exception as exc:  # pragma: no cover
                lines.append(f"-- skipped index {getattr(idx, 'name', '?')}: {exc}")
        lines.append("")

    lines.extend(
        [
            "-- ------------------------------------------------------------------------------",
            "-- Composite performance indexes",
            "-- ------------------------------------------------------------------------------",
            "CREATE INDEX IF NOT EXISTS ix_leads_org_phone ON leads (organization_id, phone);",
            "CREATE INDEX IF NOT EXISTS ix_call_sessions_org_started ON call_sessions (organization_id, started_at DESC);",
            "CREATE INDEX IF NOT EXISTS ix_appointments_org_scheduled ON appointments (organization_id, scheduled_at);",
            "CREATE INDEX IF NOT EXISTS ix_call_jobs_org_status_next ON call_jobs (organization_id, status, next_attempt_at);",
            "CREATE INDEX IF NOT EXISTS ix_subscription_enquiries_status ON subscription_enquiries (status, created_at DESC);",
            "",
        ]
    )

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {target} ({len(Base.metadata.tables)} tables, {target.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

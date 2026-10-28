# Database

One SQL file for the CRM portal. Fresh CREATE TABLE only (columns in-table, no ALTER ADD list).

```text
database/
├── database.sql        # CRM Portal (voice_crm) — ALL tables + migrations
├── voice_agent.sql     # Voice Agent engine DB only (separate product)
├── setup_crm.sh
├── setup_all.sh
├── README.md
└── voice_agent/
    └── recreate.sh     # applies ../voice_agent.sql
```

Firebase / Firestore is not used for portal data.

---

## CRM Portal (`voice_crm`)

| Item | Value |
|------|--------|
| SQL | **[`database.sql`](./database.sql)** — single source of truth |
| ORM | `backend/app/models/models.py` |
| Connection | `DATABASE_URL` in `backend/.env` |
| Apply | `python backend/scripts/setup_postgres_crm.py` |

```bash
# Fresh rebuild (wipe + create)
python backend/scripts/setup_postgres_crm.py --drop
# or incremental create-if-not-exists
python backend/scripts/setup_postgres_crm.py
# or
psql -h 127.0.0.1 -U postgres -d voice_crm -f database/database.sql
```

**Do not hardcode DDL in backend Python.** Put new columns in the table’s `CREATE TABLE` in `database/database.sql`, then run setup (`--drop` if you need a clean slate).

### What Master Creations writes on `organizations`

| Written | Left NULL / unused |
|---------|---------------------|
| `name`, `address`, `contact_*`, `platform_permissions` | `monthly_budget_inr`, `daily_call_quota`, `concurrency_limit`, `industry` |
| `status`, `billing_mode`, `plan_tier` | Fake business-hours defaults |

Removed columns: `business_type`, `selected_rate_id`.

---

## Voice Agent engine (`voice_agent`)

Separate DB. Schema: [`voice_agent.sql`](./voice_agent.sql).

```bash
./database/voice_agent/recreate.sh
```

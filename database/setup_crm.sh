#!/usr/bin/env bash
# Apply database/database.sql to PostgreSQL voice_crm.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

echo "=== CRM Portal schema (voice_crm) ==="
echo "SQL: $SCRIPT_DIR/database.sql"
cd "$ROOT_DIR/backend"
# Pass through flags (e.g. --drop for fresh wipe)
python scripts/setup_postgres_crm.py "$@"

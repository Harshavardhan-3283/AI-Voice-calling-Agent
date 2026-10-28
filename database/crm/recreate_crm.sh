#!/usr/bin/env bash
# ==============================================================================
# recreate_crm.sh
# Recreates and verifies the CRM & Super Admin Portal database.
#
# Usage:
#   ./recreate_crm.sh          # Applies schema & indexes to voice_crm.db
#   ./recreate_crm.sh --seed   # Applies schema, indexes and initial seed data
#   ./recreate_crm.sh --drop   # Backs up and drops existing voice_crm.db
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
# The CRM is the repo root (backend/, frontend/); override with $CRM_DIR.
CRM_DIR="${CRM_DIR:-$ROOT_DIR}"
CRM_DB="$CRM_DIR/backend/voice_crm.db"

DROP_DB=0
APPLY_SEED=0

# Parse arguments
for arg in "$@"; do
  case "$arg" in
    --drop)
      DROP_DB=1
      ;;
    --seed)
      APPLY_SEED=1
      ;;
    --help|-h)
      echo "Usage: $0 [--drop] [--seed]"
      exit 0
      ;;
  esac
done

echo "===================================================="
echo " CRM & Super Admin Database Recreator (SQLite/SQL)  "
echo "===================================================="

if [[ "$DROP_DB" -eq 1 && -f "$CRM_DB" ]]; then
  BACKUP_FILE="${CRM_DB}.bak_$(date +%Y%m%d_%H%M%S)"
  echo "⚠ Backing up existing database to: $BACKUP_FILE"
  cp "$CRM_DB" "$BACKUP_FILE"
  rm -f "$CRM_DB"
  echo "✔ Existing database reset."
fi

mkdir -p "$(dirname "$CRM_DB")"

echo "  ▶ Applying: CRM Schema DDL ($SCRIPT_DIR/01_crm_schema.sql)..."
sqlite3 "$CRM_DB" < "$SCRIPT_DIR/01_crm_schema.sql"
echo "    ✔ Applied CRM Schema."

echo "  ▶ Applying: CRM Performance Indexes ($SCRIPT_DIR/02_crm_indexes.sql)..."
sqlite3 "$CRM_DB" < "$SCRIPT_DIR/02_crm_indexes.sql"
echo "    ✔ Applied CRM Indexes."

if [[ "$APPLY_SEED" -eq 1 ]]; then
  echo "  ▶ Applying: CRM Seed Data ($SCRIPT_DIR/03_crm_seed.sql)..."
  sqlite3 "$CRM_DB" < "$SCRIPT_DIR/03_crm_seed.sql"
  echo "    ✔ Applied CRM Seed Data."
fi

echo ""
echo "=== CRM Database Verification ==="
sqlite3 "$CRM_DB" "
  SELECT 
    'Tables: ' || (SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%') ||
    ' | Indexes: ' || (SELECT COUNT(*) FROM sqlite_master WHERE type = 'index' AND name NOT LIKE 'sqlite_%') AS summary;
"
echo "✔ CRM database recreation completed successfully!"

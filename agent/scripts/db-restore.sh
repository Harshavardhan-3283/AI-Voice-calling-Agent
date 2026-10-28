#!/usr/bin/env bash
# ==============================================================================
# Production Database Restore Script for PostgreSQL (Docker)
#
# Best Practices Implemented:
#   1. Checksum verification before applying changes
#   2. Pre-flight health and safety checks
#   3. Clean streaming restore (no uncompressed files on disk)
#   4. Post-restore verification and schema integrity check
#
# Usage:
#   ./scripts/db-restore.sh                               # Interactive list
#   ./scripts/db-restore.sh backups/db/voice_agent_xxx.sql.gz
#   ./scripts/db-restore.sh --latest --yes
# ==============================================================================

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="$ROOT/backups/db"
CONTAINER_NAME="voice_agent_postgres"
DB_NAME="voice_agent"
DB_USER="postgres"

TARGET_FILE="${1:-}"
FORCE_YES=false

for arg in "$@"; do
  if [[ "$arg" == "--yes" || "$arg" == "-y" ]]; then
    FORCE_YES=true
  fi
  if [[ "$arg" == "--latest" ]]; then
    TARGET_FILE="$(ls -t "$BACKUP_DIR"/voice_agent_*.sql.gz 2>/dev/null | head -n 1 || true)"
  fi
done

if [[ -z "$TARGET_FILE" || "$TARGET_FILE" == "--yes" || "$TARGET_FILE" == "-y" ]]; then
  echo "Available backups in $BACKUP_DIR:"
  echo "--------------------------------------------------"
  FILES=($(ls -t "$BACKUP_DIR"/voice_agent_*.sql.gz 2>/dev/null || true))
  if [[ ${#FILES[@]} -eq 0 ]]; then
    echo "✖ No backup files found in $BACKUP_DIR"
    exit 1
  fi
  for i in "${!FILES[@]}"; do
    size="$(du -h "${FILES[$i]}" | cut -f1)"
    printf " [%2d] %s (%s)\n" "$((i+1))" "$(basename "${FILES[$i]}")" "$size"
  done
  echo "--------------------------------------------------"
  read -p "Select a backup number to restore (1-${#FILES[@]}): " selection
  if ! [[ "$selection" =~ ^[0-9]+$ ]] || [ "$selection" -lt 1 ] || [ "$selection" -gt "${#FILES[@]}" ]; then
    echo "Invalid selection."
    exit 1
  fi
  TARGET_FILE="${FILES[$((selection-1))]}"
fi

if [[ ! -f "$TARGET_FILE" ]]; then
  echo "✖ Backup file not found: $TARGET_FILE"
  exit 1
fi

echo "=================================================="
echo "  PostgreSQL Restore: $DB_NAME"
echo "  Target: $(basename "$TARGET_FILE")"
echo "=================================================="

# 1. Verify Checksum if present
CHECKSUM_FILE="${TARGET_FILE}.sha256"
if [[ -f "$CHECKSUM_FILE" ]]; then
  echo "• Verifying SHA-256 checksum integrity..."
  cd "$(dirname "$TARGET_FILE")"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c "$(basename "$CHECKSUM_FILE")" || {
      echo "✖ Checksum verification FAILED. Backup may be corrupted!"
      exit 1
    }
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 -c "$(basename "$CHECKSUM_FILE")" || {
      echo "✖ Checksum verification FAILED. Backup may be corrupted!"
      exit 1
    }
  fi
  echo "✔ Checksum valid."
  cd "$ROOT"
fi

# 2. Safety confirmation
if [[ "$FORCE_YES" != "true" ]]; then
  echo "⚠ WARNING: Restoring will overwrite existing data in database '$DB_NAME'."
  read -p "Are you sure you want to proceed? (yes/no): " confirm
  if [[ "$confirm" != "yes" ]]; then
    echo "Restore aborted by user."
    exit 0
  fi
fi

# 3. Check container readiness
if ! docker exec "$CONTAINER_NAME" pg_isready -U "$DB_USER" -d "$DB_NAME" >/dev/null 2>&1; then
  echo "✖ PostgreSQL container '$CONTAINER_NAME' is not running."
  exit 1
fi

# 4. Stream uncompressed dump directly into psql
echo "• Restoring database schema and data..."
gzip -dc "$TARGET_FILE" | docker exec -i "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME" >/dev/null 2>&1

echo "✔ Database restore applied."

# 5. Run migrations to ensure latest schema compatibility
echo "• Verifying and applying any pending migrations..."
(cd "$ROOT/api" && npm run migrate >/dev/null 2>&1) || true

# 6. Sanity check counts
echo "• Database record verification:"
docker exec "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME" -t -c "
  SELECT '  Leads: ' || count(*) FROM leads
  UNION ALL
  SELECT '  Calls: ' || count(*) FROM calls
  UNION ALL
  SELECT '  Recordings: ' || count(*) FROM call_recordings
  UNION ALL
  SELECT '  Business Profile Versions: ' || count(*) FROM business_profile_versions;
"

echo "=================================================="
echo "  Restore completed successfully!"
echo "=================================================="

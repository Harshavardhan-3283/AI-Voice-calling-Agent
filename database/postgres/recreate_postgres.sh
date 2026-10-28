#!/usr/bin/env bash
# ==============================================================================
# recreate_postgres.sh
# Recreates and verifies the Voice Agent Platform PostgreSQL database schema.
#
# Usage:
#   ./recreate_postgres.sh          # Applies schema & indexes to running docker container
#   ./recreate_postgres.sh --seed   # Applies schema, indexes and initial seed data
#   ./recreate_postgres.sh --drop   # Drops all existing tables and recreates from scratch
#   ./recreate_postgres.sh --local  # Uses local psql and DATABASE_URL from agent/.env
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

USE_DOCKER=1
DROP_TABLES=0
APPLY_SEED=0
CONTAINER_NAME="voice_agent_postgres"
DB_NAME="voice_agent"
DB_USER="postgres"

# Parse arguments
for arg in "$@"; do
  case "$arg" in
    --drop)
      DROP_TABLES=1
      ;;
    --seed)
      APPLY_SEED=1
      ;;
    --local)
      USE_DOCKER=0
      ;;
    --docker)
      USE_DOCKER=1
      ;;
    --help|-h)
      echo "Usage: $0 [--drop] [--seed] [--docker|--local]"
      exit 0
      ;;
  esac
done

execute_sql() {
  local sql_file="$1"
  local label="$2"

  echo "  ▶ Applying: $label ($sql_file)..."
  if [[ "$USE_DOCKER" -eq 1 ]]; then
    docker exec -i "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME" < "$sql_file" > /dev/null
  else
    if [[ -f "$ROOT_DIR/agent/.env" ]]; then
      export $(grep -v '^#' "$ROOT_DIR/agent/.env" | grep 'DATABASE_URL' | xargs)
    fi
    local url="${DATABASE_URL:-postgresql://postgres:postgres@localhost:5434/voice_agent}"
    psql "$url" -f "$sql_file" > /dev/null
  fi
  echo "    ✔ Applied $label."
}

execute_inline() {
  local sql="$1"
  if [[ "$USE_DOCKER" -eq 1 ]]; then
    docker exec -i "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME" -c "$sql"
  else
    local url="${DATABASE_URL:-postgresql://postgres:postgres@localhost:5434/voice_agent}"
    psql "$url" -c "$sql"
  fi
}

echo "===================================================="
echo " Voice Agent Platform PostgreSQL Schema Recreator   "
echo "===================================================="

if [[ "$USE_DOCKER" -eq 1 ]]; then
  if ! docker ps --format '{{.Names}}' | grep -q "^${CONTAINER_NAME}$"; then
    echo "✖ Error: Docker container '$CONTAINER_NAME' is not running."
    echo "  Start it with: docker compose -f agent/infra/docker-compose.yml up -d postgres"
    exit 1
  fi
  echo "✔ Using Docker container: $CONTAINER_NAME (db: $DB_NAME)"
else
  echo "✔ Using direct psql connection"
fi

if [[ "$DROP_TABLES" -eq 1 ]]; then
  echo "⚠ Warning: Dropping all existing tables in '$DB_NAME'..."
  execute_inline "
    DROP SCHEMA public CASCADE;
    CREATE SCHEMA public;
    GRANT ALL ON SCHEMA public TO postgres;
    GRANT ALL ON SCHEMA public TO public;
  "
  echo "✔ Schema public reset."
fi

# 1. Extensions & Settings
execute_sql "$SCRIPT_DIR/00_init.sql" "Extensions & Session Settings"

# 2. Schema DDL
execute_sql "$SCRIPT_DIR/01_schema.sql" "Core Tables & Foreign Keys"

# 3. Performance Indexes
execute_sql "$SCRIPT_DIR/02_indexes.sql" "Indexes & Constraints"

# 4. Optional Seed Data
if [[ "$APPLY_SEED" -eq 1 ]]; then
  execute_sql "$SCRIPT_DIR/03_seed_data.sql" "Baseline & Demo Seed Data"
fi

echo ""
echo "=== PostgreSQL Schema Verification ==="
execute_inline "
  SELECT 
    COUNT(*) AS total_tables,
    (SELECT COUNT(*) FROM information_schema.table_constraints WHERE constraint_type = 'FOREIGN KEY') AS total_foreign_keys,
    (SELECT COUNT(*) FROM pg_indexes WHERE schemaname = 'public') AS total_indexes
  FROM information_schema.tables 
  WHERE table_schema = 'public' AND table_type = 'BASE TABLE';
"
echo "✔ PostgreSQL schema recreation completed successfully!"

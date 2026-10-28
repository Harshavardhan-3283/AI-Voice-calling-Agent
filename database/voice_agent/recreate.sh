#!/usr/bin/env bash
# Apply database/voice_agent.sql to PostgreSQL voice_agent.
# CRM portal uses database/database.sql → voice_crm.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
SQL_FILE="$(cd "$SCRIPT_DIR/.." && pwd)/voice_agent.sql"

USE_DOCKER=1
DROP_TABLES=0
CONTAINER_NAME="voice_agent_postgres"
DB_NAME="voice_agent"
DB_USER="postgres"

for arg in "$@"; do
  case "$arg" in
    --drop) DROP_TABLES=1 ;;
    --local) USE_DOCKER=0 ;;
    --docker) USE_DOCKER=1 ;;
    --help|-h)
      echo "Usage: $0 [--drop] [--docker|--local]"
      exit 0
      ;;
  esac
done

execute_sql() {
  local sql_file="$1"
  local label="$2"
  echo "  ▶ Applying: $label ($sql_file)..."
  if [[ "$USE_DOCKER" -eq 1 ]]; then
    docker exec -i "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME" < "$sql_file"
  else
    if [[ -f "$ROOT_DIR/agent/.env" ]]; then
      set -a
      # shellcheck disable=SC1091
      source "$ROOT_DIR/agent/.env"
      set +a
    fi
    psql "${DATABASE_URL:-postgresql://postgres:postgres@localhost:5434/voice_agent}" -f "$sql_file"
  fi
  echo "    ✔ $label"
}

execute_inline() {
  local sql="$1"
  if [[ "$USE_DOCKER" -eq 1 ]]; then
    docker exec -i "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME" -c "$sql"
  else
    if [[ -f "$ROOT_DIR/agent/.env" ]]; then
      set -a
      # shellcheck disable=SC1091
      source "$ROOT_DIR/agent/.env"
      set +a
    fi
    psql "${DATABASE_URL:-postgresql://postgres:postgres@localhost:5434/voice_agent}" -c "$sql"
  fi
}

echo "===================================================="
echo " Voice Agent Database (PostgreSQL)                  "
echo "===================================================="

if [[ ! -f "$SQL_FILE" ]]; then
  echo "Missing $SQL_FILE"
  exit 1
fi

if [[ "$DROP_TABLES" -eq 1 ]]; then
  echo "⚠ Dropping public schema objects..."
  execute_inline "DROP SCHEMA public CASCADE; CREATE SCHEMA public; GRANT ALL ON SCHEMA public TO public;"
fi

execute_sql "$SQL_FILE" "voice_agent.sql (init + schema + indexes)"
echo "✔ Done."

#!/usr/bin/env bash
# Apply CRM (database.sql → voice_crm) + Voice Agent (voice_agent.sql).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

DROP_FLAG=""
for arg in "$@"; do
  case "$arg" in
    --drop) DROP_FLAG="--drop" ;;
    --help|-h)
      echo "Usage: $0 [--drop]"
      exit 0
      ;;
  esac
done

echo "================================================================================"
echo "  Database setup — CRM (voice_crm) + Voice Agent (voice_agent)"
echo "================================================================================"
echo ""

echo "▶ [1/2] CRM Portal → database/database.sql"
bash "$SCRIPT_DIR/setup_crm.sh"
echo ""

echo "▶ [2/2] Voice Agent engine → database/voice_agent.sql"
bash "$SCRIPT_DIR/voice_agent/recreate.sh" $DROP_FLAG
echo ""

echo "✔ Done. Schema only — no demo clients or seed rows."

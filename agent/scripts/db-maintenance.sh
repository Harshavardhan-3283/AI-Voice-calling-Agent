#!/usr/bin/env bash
# ==============================================================================
# Production Database Maintenance & Health Optimization Script
#
# Best Practices Implemented:
#   1. VACUUM ANALYZE to reclaim space and update query planner statistics
#   2. Cache hit ratio calculation (target: > 99%)
#   3. Index and table size breakdown (identifies bloat)
#   4. Active connection and idle-in-transaction audit
#
# Usage:
#   ./scripts/db-maintenance.sh
# ==============================================================================

set -euo pipefail

CONTAINER_NAME="voice_agent_postgres"
DB_NAME="voice_agent"
DB_USER="postgres"

echo "=================================================="
echo "  PostgreSQL Maintenance & Health Diagnostic"
echo "  Database: $DB_NAME"
echo "=================================================="

# 1. Health check
if ! docker exec "$CONTAINER_NAME" pg_isready -U "$DB_USER" -d "$DB_NAME" >/dev/null 2>&1; then
  echo "✖ PostgreSQL container '$CONTAINER_NAME' is not running."
  exit 1
fi

# 2. Database Size
echo -e "\n📊 [1/5] Database Size & Storage:"
docker exec "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME" -x -c "
  SELECT pg_size_pretty(pg_database_size('$DB_NAME')) as total_database_size;
"

# 3. Top 10 Largest Tables
echo -e "\n📋 [2/5] Largest Tables & Index Usage:"
docker exec "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME" -c "
  SELECT
    relname AS table_name,
    pg_size_pretty(pg_total_relation_size(relid)) AS total_size,
    pg_size_pretty(pg_relation_size(relid)) AS data_size,
    pg_size_pretty(pg_total_relation_size(relid) - pg_relation_size(relid)) AS index_size
  FROM pg_catalog.pg_statio_user_tables
  ORDER BY pg_total_relation_size(relid) DESC
  LIMIT 10;
"

# 4. Cache Hit Ratio (Target: > 99%)
echo -e "\n⚡ [3/5] Cache Hit Ratio (Memory Efficiency):"
docker exec "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME" -c "
  SELECT
    'Buffer Cache Hit' AS metric,
    round((sum(heap_blks_hit) * 100.0 / nullif(sum(heap_blks_hit + heap_blks_read), 0)), 2) || '%' AS ratio
  FROM pg_statio_user_tables
  UNION ALL
  SELECT
    'Index Hit Ratio' AS metric,
    round((sum(idx_blks_hit) * 100.0 / nullif(sum(idx_blks_hit + idx_blks_read), 0)), 2) || '%' AS ratio
  FROM pg_statio_user_indexes;
"

# 5. Connection Activity
echo -e "\n🔌 [4/5] Active Database Connections:"
docker exec "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME" -c "
  SELECT
    state,
    count(*) AS connections
  FROM pg_stat_activity
  WHERE datname = '$DB_NAME'
  GROUP BY state;
"

# 6. Run VACUUM ANALYZE to reclaim space & optimize statistics
echo -e "\n🧹 [5/5] Running VACUUM ANALYZE..."
docker exec "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME" -c "VACUUM ANALYZE;"

echo -e "\n✔ Maintenance completed! Database is optimized."
echo "=================================================="

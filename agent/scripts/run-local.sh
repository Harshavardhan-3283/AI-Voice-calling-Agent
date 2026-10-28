#!/usr/bin/env bash
# Local stack for the Exotel stream path (Prompt 21 R10.1).
#
#   scripts/run-local.sh            start Postgres + Redis, migrate, seed, start API, dialer worker,
#                                   stream server; print one health line per service
#   scripts/run-local.sh --fake     stream server with fake STT/LLM/TTS (no Sarvam cost)
#   scripts/run-local.sh stop       stop the processes started by this script
#   scripts/run-local.sh status     print the health lines only
#
# Logs: logs/api.log, logs/worker.log, logs/stream.log. PIDs: logs/*.pid.
# Secrets stay in .env; this script never prints variable values.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOGS="$ROOT/logs"
PY="$ROOT/agent/.venv/bin/python"
API_PORT="${PORT:-3000}"
STREAM_PORT="${EXOTEL_STREAM_PORT:-8765}"
STREAM_HOST="${EXOTEL_STREAM_HOST:-127.0.0.1}"
mkdir -p "$LOGS"

line() { printf '%-14s %-5s %s\n' "$1" "$2" "$3"; }

stop_all() {
  for name in stream worker api; do
    if [[ -f "$LOGS/$name.pid" ]]; then
      pid="$(cat "$LOGS/$name.pid")"
      if kill -0 "$pid" 2>/dev/null; then
        pkill -TERM -P "$pid" 2>/dev/null
        kill -TERM "$pid" 2>/dev/null
      fi
      rm -f "$LOGS/$name.pid"
    fi
  done
}

alive() { [[ -f "$LOGS/$1.pid" ]] && kill -0 "$(cat "$LOGS/$1.pid")" 2>/dev/null; }

wait_http() { # url seconds
  local url="$1" secs="$2"
  for _ in $(seq 1 "$((secs * 2))"); do
    curl -fsS -m 2 "$url" >/dev/null 2>&1 && return 0
    sleep 0.5
  done
  return 1
}

health() {
  if docker exec voice_agent_postgres pg_isready -U postgres -d voice_agent >/dev/null 2>&1; then
    line postgres OK "localhost:5434"
  else
    line postgres FAIL "docker container voice_agent_postgres not ready"
  fi
  if [[ "$(docker exec voice_agent_redis redis-cli ping 2>/dev/null)" == "PONG" ]]; then
    line redis OK "localhost:6379"
  else
    line redis FAIL "docker container voice_agent_redis not answering"
  fi
  if curl -fsS -m 3 "http://127.0.0.1:$API_PORT/health" >/dev/null 2>&1; then
    line api OK "http://127.0.0.1:$API_PORT/health"
  else
    line api FAIL "see logs/api.log"
  fi
  if alive worker; then
    line worker OK "pid $(cat "$LOGS/worker.pid")"
  else
    line worker FAIL "not running; see logs/worker.log (refuses to start if EXOTEL_CALLER_ID/EXOTEL_FLOW_URL are missing)"
  fi
  if body="$(curl -fsS -m 3 "http://127.0.0.1:$STREAM_PORT/healthz" 2>/dev/null)"; then
    line stream OK "http://127.0.0.1:$STREAM_PORT/healthz $(echo "$body" | tr -d '\n' | cut -c1-80)"
  else
    line stream FAIL "see logs/stream.log"
  fi
}

case "${1:-start}" in
  stop)
    stop_all
    echo "stopped"
    exit 0
    ;;
  status)
    health
    exit 0
    ;;
esac

FAKE=0
[[ "${1:-}" == "--fake" ]] && FAKE=1

stop_all

echo "== docker services"
docker compose -f "$ROOT/infra/docker-compose.yml" up -d >/dev/null 2>&1 || {
  echo "docker compose failed (is Docker running?)"
  exit 1
}
for _ in $(seq 1 60); do
  docker exec voice_agent_postgres pg_isready -U postgres -d voice_agent >/dev/null 2>&1 && break
  sleep 1
done

echo "== migrations and seed"
(cd "$ROOT/api" && npm run --silent migrate >"$LOGS/migrate.log" 2>&1) || echo "migrate failed: see logs/migrate.log"
(cd "$ROOT/api" && npm run --silent seed >>"$LOGS/migrate.log" 2>&1) || echo "seed failed: see logs/migrate.log"
(cd "$ROOT/api" && npm run --silent seed:phone-numbers >>"$LOGS/migrate.log" 2>&1) || echo "phone number seed failed: see logs/migrate.log"

echo "== processes"
( cd "$ROOT/api" && npm run build >/dev/null 2>&1 )
( cd "$ROOT/api" && exec nohup node dist/index.js ) >"$LOGS/api.log" 2>&1 </dev/null &
echo $! >"$LOGS/api.pid"
( cd "$ROOT/api" && exec nohup node dist/dialer/worker.js ) >"$LOGS/worker.log" 2>&1 </dev/null &
echo $! >"$LOGS/worker.pid"
STREAM_ARGS=(-m agent.exotel_stream --host "$STREAM_HOST" --port "$STREAM_PORT")
if [[ "$FAKE" == "1" ]]; then
  STREAM_ARGS+=(--fake-providers)
  export EXOTEL_STREAM_FAKE_DB=1
fi
( cd "$ROOT" && API_BASE_URL="http://127.0.0.1:$API_PORT" exec nohup "$PY" "${STREAM_ARGS[@]}" ) >"$LOGS/stream.log" 2>&1 </dev/null &
echo $! >"$LOGS/stream.pid"

wait_http "http://127.0.0.1:$API_PORT/health" 40 || true
wait_http "http://127.0.0.1:$STREAM_PORT/healthz" 40 || true
sleep 2

echo "== health"
health

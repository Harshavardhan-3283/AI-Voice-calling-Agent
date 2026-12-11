#!/usr/bin/env bash
# ==============================================================================
# Unified Stack Launcher for Telugu AI Voice Agent & CRM Platform
#
# Launches:
#   1. PostgreSQL & Redis (Docker)
#   2. Voice API Server (Port 3000)
#   3. Python Audio Stream Server (Port 8765)
#   4. Dialer & Call Queue Worker
#   5. CRM FastAPI Backend (Port 8000)
#   6. CRM Super Admin & Training Room Frontend (Port 3001)
#   7. CRM Client Portal Frontend (Port 3002; any port but 3001 opens the client app)
#
# Usage:
#   ./start-all.sh          # Start all services and stream status
#   ./start-all.sh stop     # Gracefully stop all services
#   ./start-all.sh status   # Show live health status of all services
#   ./start-all.sh restart  # Stop and restart all services
#   ./start-all.sh logs     # Tail all service logs
# ==============================================================================

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# CRM checkout: $CRM_DIR, else agent-repo/ inside this project, else the parent folder
# (when this project is the agent/ folder of the CRM repo).
if [[ -z "${CRM_DIR:-}" ]]; then
  if [[ -d "$ROOT/agent-repo/backend" ]]; then CRM_DIR="$ROOT/agent-repo"
  elif [[ -f "$ROOT/../backend/app/main.py" ]]; then CRM_DIR="$(cd "$ROOT/.." && pwd)"
  else CRM_DIR=""; fi
fi
LOGS="$ROOT/logs"
mkdir -p "$LOGS"

# Colors for terminal output
BOLD="\033[1m"
GREEN="\033[32m"
RED="\033[31m"
YELLOW="\033[33m"
CYAN="\033[36m"
DIM="\033[2m"
RESET="\033[0m"

SERVICES=("api" "stream" "worker" "crm-backend" "crm-admin" "crm-client")

line() {
  local service="$1"
  local status="$2"
  local detail="$3"
  if [[ "$status" == "OK" || "$status" == "RUNNING" ]]; then
    printf "  ${GREEN}●${RESET} ${BOLD}%-16s${RESET} [${GREEN}%-7s${RESET}] %s\n" "$service" "$status" "$detail"
  else
    printf "  ${RED}●${RESET} ${BOLD}%-16s${RESET} [${RED}%-7s${RESET}] %s\n" "$service" "$status" "$detail"
  fi
}

alive() {
  local name="$1"
  [[ -f "$LOGS/$name.pid" ]] && kill -0 "$(<"$LOGS/$name.pid")" 2>/dev/null
}

wait_http() {
  local url="$1"
  local max_attempts="${2:-25}"
  for _ in $(seq 1 "$max_attempts"); do
    if curl -fsS -m 1 "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.2
  done
  return 1
}

stop_all() {
  echo -e "\n${YELLOW}Stopping all services...${RESET}"
  for name in "${SERVICES[@]}"; do
    if [[ -f "$LOGS/$name.pid" ]]; then
      pid="$(<"$LOGS/$name.pid")"
      if kill -0 "$pid" 2>/dev/null; then
        pkill -P "$pid" 2>/dev/null || true
        kill "$pid" 2>/dev/null || true
        printf "  Stopped %-14s (PID %s)\n" "$name" "$pid"
      fi
      rm -f "$LOGS/$name.pid"
    fi
  done

  # Ensure no orphan processes remain on key ports
  lsof -ti:3000,3001,3002,8000,8765 2>/dev/null | xargs kill -9 2>/dev/null || true

  echo -e "${GREEN}All services stopped cleanly.${RESET}"
}

check_status() {
  echo -e "\n${BOLD}=== Platform Services Health Status ===${RESET}"

  # 1. Docker Postgres
  if docker exec voice_agent_postgres pg_isready -U postgres -d voice_agent >/dev/null 2>&1; then
    line "PostgreSQL" "OK" "Port 5434 (docker container: voice_agent_postgres)"
  else
    line "PostgreSQL" "FAIL" "Container voice_agent_postgres is not ready"
  fi

  # 2. Docker Redis
  if [[ "$(docker exec voice_agent_redis redis-cli ping 2>/dev/null)" == "PONG" ]]; then
    line "Redis" "OK" "Port 6379 (docker container: voice_agent_redis)"
  else
    line "Redis" "FAIL" "Container voice_agent_redis is not responding"
  fi

  # 3. Voice API
  if curl -fsS -m 2 "http://127.0.0.1:3000/health" >/dev/null 2>&1; then
    line "Voice API" "OK" "http://localhost:3000 (Health: OK)"
  elif alive "api"; then
    line "Voice API" "STARTING" "PID $(<"$LOGS/api.pid") (Starting up...)"
  else
    line "Voice API" "DOWN" "Not running (see $LOGS/api.log)"
  fi

  # 4. Stream Server
  if curl -fsS -m 2 "http://127.0.0.1:8765/healthz" >/dev/null 2>&1; then
    line "Stream Server" "OK" "ws://localhost:8765 (Health: OK)"
  elif alive "stream"; then
    line "Stream Server" "STARTING" "PID $(<"$LOGS/stream.pid")"
  else
    line "Stream Server" "DOWN" "Not running (see $LOGS/stream.log)"
  fi

  # 5. Dialer Worker
  if alive "worker"; then
    line "Dialer Worker" "RUNNING" "PID $(<"$LOGS/worker.pid")"
  else
    line "Dialer Worker" "DOWN" "Not running (see $LOGS/worker.log)"
  fi

  # 6. CRM Backend
  if curl -fsS -m 2 "http://127.0.0.1:8000/docs" >/dev/null 2>&1; then
    line "CRM Backend" "OK" "http://localhost:8000 (Docs: /docs)"
  elif alive "crm-backend"; then
    line "CRM Backend" "STARTING" "PID $(<"$LOGS/crm-backend.pid")"
  else
    line "CRM Backend" "DOWN" "Not running (see $LOGS/crm-backend.log)"
  fi

  # 7. CRM Admin Frontend
  if curl -fsS -m 2 "http://127.0.0.1:3001" >/dev/null 2>&1; then
    line "CRM Admin UI" "OK" "http://localhost:3001 (Training Room & Dashboard)"
  elif alive "crm-admin"; then
    line "CRM Admin UI" "STARTING" "PID $(<"$LOGS/crm-admin.pid")"
  else
    line "CRM Admin UI" "DOWN" "Not running (see $LOGS/crm-admin.log)"
  fi

  # 8. CRM Client Portal Frontend
  if curl -fsS -m 2 "http://127.0.0.1:3002/login" >/dev/null 2>&1; then
    line "CRM Client UI" "OK" "http://localhost:3002/login (Client portal)"
  elif alive "crm-client"; then
    line "CRM Client UI" "STARTING" "PID $(<"$LOGS/crm-client.pid")"
  else
    line "CRM Client UI" "DOWN" "Not running (see $LOGS/crm-client.log)"
  fi
  echo ""
}

start_all() {
  echo -e "${BOLD}${CYAN}====================================================${RESET}"
  echo -e "${BOLD}${CYAN}   Starting Voice Agent & CRM Platform Services    ${RESET}"
  echo -e "${BOLD}${CYAN}====================================================${RESET}"

  # 1. Start Docker prerequisites if needed
  echo -e "\n${BOLD}[1/6] Checking Databases (PostgreSQL & Redis)...${RESET}"
  if ! docker exec voice_agent_postgres pg_isready -U postgres -d voice_agent >/dev/null 2>&1; then
    docker start voice_agent_postgres voice_agent_redis 2>/dev/null || {
      if [[ -f "$ROOT/infra/docker-compose.yml" ]]; then
        docker compose -f "$ROOT/infra/docker-compose.yml" up -d
      fi
    }
    sleep 2
  fi
  echo -e "  ${GREEN}✔${RESET} Database containers are running."

  # 2. Build TypeScript API
  echo -e "\n${BOLD}[2/6] Building Voice API...${RESET}"
  (cd "$ROOT/api" && npm run build >/dev/null 2>&1) || {
    echo -e "  ${RED}✖ Failed to build Voice API. Check typescript errors.${RESET}"
    exit 1
  }
  echo -e "  ${GREEN}✔${RESET} Voice API build completed."

  # Stop any stale processes before spawning
  stop_all >/dev/null 2>&1

  if [[ "${WITH_TUNNELS:-0}" == "1" ]]; then
    echo -e "\n${BOLD}Starting Cloudflare tunnels before services...${RESET}"
    bash "$ROOT/scripts/start-tunnels.sh" || {
      echo -e "  ${YELLOW}! Tunnels did not start cleanly; check $LOGS/tunnel-*.log.${RESET}"
    }
  fi

  # 3. Start Voice API Server (Port 3000)
  echo -e "\n${BOLD}[3/6] Starting Voice API Server on port 3000...${RESET}"
  cd "$ROOT/api"
  PORT=3000 nohup node dist/index.js </dev/null >"$LOGS/api.log" 2>&1 &
  echo $! >"$LOGS/api.pid"

  # 4. Start Dialer Worker
  echo -e "${BOLD}[4/6] Starting Dialer Worker...${RESET}"
  nohup node dist/dialer/worker.js </dev/null >"$LOGS/worker.log" 2>&1 &
  echo $! >"$LOGS/worker.pid"

  # 5. Start Python Stream Server (Port 8765)
  echo -e "${BOLD}[5/6] Starting Stream Server on port 8765...${RESET}"
  cd "$ROOT"
  RECORD_CALLS=true API_BASE_URL="http://127.0.0.1:3000" PYTHONUNBUFFERED=1 nohup "$ROOT/agent/.venv/bin/python" -u -m agent.call_stream --host 127.0.0.1 --port 8765 </dev/null >"$LOGS/stream.log" 2>&1 &
  echo $! >"$LOGS/stream.pid"

  # 6-7. CRM (only if a CRM checkout was found, see CRM_DIR)
  if [[ -n "$CRM_DIR" ]]; then
    # 6. Start CRM Backend (Port 8000)
    echo -e "${BOLD}[6/6] Starting CRM Backend (FastAPI port 8000)...${RESET}"
    cd "$CRM_DIR/backend"
    USE_FIREBASE_DB=false nohup "$CRM_DIR/backend/.venv/bin/python" run.py </dev/null >"$LOGS/crm-backend.log" 2>&1 &
    echo $! >"$LOGS/crm-backend.pid"

    # 7. Start CRM Admin Frontend (Port 3001)
    echo -e "${BOLD}      Starting CRM Admin Frontend (Vite port 3001)...${RESET}"
    cd "$CRM_DIR/frontend"
    env CI=true nohup node --import "data:text/javascript,process.on('SIGHUP',()=>{});" ./node_modules/vite/bin/vite.js --port 3001 </dev/null >"$LOGS/crm-admin.log" 2>&1 &
    echo $! >"$LOGS/crm-admin.pid"

    # 8. Start CRM Client Portal Frontend (Port 3002)
    echo -e "${BOLD}      Starting CRM Client Portal (Vite port 3002)...${RESET}"
    env CI=true nohup node --import "data:text/javascript,process.on('SIGHUP',()=>{});" ./node_modules/vite/bin/vite.js --port 3002 </dev/null >"$LOGS/crm-client.log" 2>&1 &
    echo $! >"$LOGS/crm-client.pid"
  else
    echo -e "${DIM}[6/6] No CRM checkout found (set CRM_DIR), skipping CRM backend and frontend.${RESET}"
  fi

  cd "$ROOT"

  # Wait for critical services to answer HTTP health checks
  echo -e "\n${DIM}Waiting for endpoints to be ready...${RESET}"
  wait_http "http://127.0.0.1:3000/health" 15 || true
  wait_http "http://127.0.0.1:8765/healthz" 15 || true
  if [[ -n "$CRM_DIR" ]]; then
    wait_http "http://127.0.0.1:8000/docs" 15 || true
    wait_http "http://127.0.0.1:3001" 15 || true
    wait_http "http://127.0.0.1:3002/login" 15 || true
  fi

  # Show live health dashboard
  check_status

  echo -e "${BOLD}${GREEN}====================================================${RESET}"
  echo -e "${BOLD}${GREEN}   All Voice & CRM Platform Services Are Running!  ${RESET}"
  echo -e "${BOLD}${GREEN}====================================================${RESET}"
  echo -e "  ${BOLD}CRM Super Admin & Training Room:${RESET} ${CYAN}http://localhost:3001${RESET}"
  echo -e "  ${BOLD}CRM Client Portal:${RESET}              ${CYAN}http://localhost:3002/login${RESET}"
  echo -e "  ${BOLD}CRM Backend Swagger Docs:${RESET}       ${CYAN}http://localhost:8000/docs${RESET}"
  echo -e "  ${BOLD}Voice Agent API Health:${RESET}         ${CYAN}http://localhost:3000/health${RESET}"
  echo -e "  ${BOLD}Stream Server WebSocket:${RESET}        ${CYAN}ws://localhost:8765${RESET}"
  echo -e "\n  ${DIM}Logs directory:${RESET} $LOGS/"
  echo -e "  ${DIM}To stop all services:${RESET} ./start-all.sh stop"
  echo -e "  ${DIM}To check status:${RESET}     ./start-all.sh status"
  echo -e "  ${DIM}Press Ctrl+C to stop all services.${RESET}\n"

  DAEMON_MODE="${DAEMON:-0}"
  if [[ "$DAEMON_MODE" == "1" ]]; then
    echo -e "  ${DIM}Services running in background.${RESET}"
    echo -e "  ${DIM}Run './start-all.sh stop' to shut down anytime.${RESET}\n"
    return 0
  fi

  # Trap Ctrl+C (SIGINT/SIGTERM) to gracefully stop all services
  trap 'stop_all; exit 0' INT TERM

  # Keep running and monitor processes
  while true; do
    sleep 3
    for name in "${SERVICES[@]}"; do
      if ! alive "$name"; then
        echo -e "${RED}[WARNING] Service '$name' stopped unexpectedly! Check $LOGS/$name.log${RESET}"
      fi
    done
  done
}

WITH_TUNNELS=0
DAEMON=0
CMD="start"
for arg in "$@"; do
  case "$arg" in
    -d|--daemon|daemon) DAEMON=1 ;;
    --with-tunnels) WITH_TUNNELS=1 ;;
    start|stop|restart|status|logs) CMD="$arg" ;;
    *)
      echo "Usage: $0 {start|stop|restart|status|logs} [-d|--daemon] [--with-tunnels]"
      exit 1
      ;;
  esac
done

case "$CMD" in
  start)
    start_all
    ;;
  stop)
    stop_all
    ;;
  status)
    check_status
    ;;
  restart)
    stop_all
    sleep 1
    start_all
    ;;
  logs)
    tail -f "$LOGS"/*.log
    ;;
esac

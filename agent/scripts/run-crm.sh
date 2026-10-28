#!/usr/bin/env bash
# Local CRM launcher.  It deliberately keeps Firebase off for this integration.
set -euo pipefail

root_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# CRM checkout: $CRM_DIR, else agent-repo/ inside this project, else the parent folder
# (when this project is the agent/ folder of the CRM repo).
if [[ -n "${CRM_DIR:-}" ]]; then crm_dir="$CRM_DIR"
elif [[ -d "$root_dir/agent-repo/backend" ]]; then crm_dir="$root_dir/agent-repo"
else crm_dir="$(cd "$root_dir/.." && pwd)"; fi
logs_dir="$crm_dir/logs"
backend_pid="$logs_dir/backend.pid"
frontend_pid="$logs_dir/frontend.pid"

is_running() {
  [[ -f "$1" ]] && kill -0 "$(<"$1")" 2>/dev/null
}

start() {
  mkdir -p "$logs_dir"
  if ! is_running "$backend_pid"; then
    (cd "$crm_dir/backend" && USE_FIREBASE_DB=false exec .venv/bin/python run.py) >"$logs_dir/backend.log" 2>&1 &
    echo $! >"$backend_pid"
  fi
  if ! is_running "$frontend_pid"; then
    (cd "$crm_dir/frontend" && exec node -e '
      const cp = require("child_process");
      const p = cp.spawn("./node_modules/.bin/vite", ["--port", "3000"], { stdio: ["pipe", "pipe", "pipe"] });
      p.stdout.pipe(process.stdout);
      p.stderr.pipe(process.stderr);
      p.on("exit", (code) => process.exit(code || 0));
    ') >"$logs_dir/frontend.log" 2>&1 &
    echo $! >"$frontend_pid"
  fi
  # A process that exits immediately (for example because a developer already
  # has that port open) must not leave a misleading PID file behind.
  sleep 1
  if ! is_running "$backend_pid" || ! is_running "$frontend_pid"; then
    rm -f "$backend_pid" "$frontend_pid"
    echo "CRM did not start. Check $logs_dir/backend.log and $logs_dir/frontend.log." >&2
    return 1
  fi
  echo "CRM backend:  http://127.0.0.1:8000"
  echo "CRM frontend: http://127.0.0.1:3000"
}

stop() {
  for pid_file in "$backend_pid" "$frontend_pid"; do
    if is_running "$pid_file"; then
      pid="$(<"$pid_file")"
      pkill -P "$pid" 2>/dev/null || true
      kill "$pid" 2>/dev/null || true
    fi
    rm -f "$pid_file"
  done
}

status() {
  for name in backend frontend; do
    pid_file="$logs_dir/$name.pid"
    if is_running "$pid_file"; then echo "$name: running"; else echo "$name: stopped"; fi
  done
}

case "${1:-status}" in
  start) start ;;
  stop) stop ;;
  status) status ;;
  *) echo "Usage: $0 {start|stop|status}" >&2; exit 2 ;;
esac

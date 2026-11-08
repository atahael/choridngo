#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
test -x .venv/bin/python || { echo 'Create .venv and install backend dependencies first; see README.md.'; exit 1; }
test -f frontend/node_modules/next/dist/bin/next || { echo 'Run npm ci inside frontend first.'; exit 1; }
# Import only the upstream URL as plain data; never source an .env as code.
if [[ -z "${BACKEND_URL:-}" && -f .env ]]; then
  while IFS= read -r config_line || [[ -n "$config_line" ]]; do
    if [[ "$config_line" == BACKEND_URL=* ]]; then
      upstream_value="${config_line#BACKEND_URL=}"
      upstream_value="${upstream_value%$'\r'}"
      upstream_value="${upstream_value#\"}"; upstream_value="${upstream_value%\"}"
      upstream_value="${upstream_value#\'}"; upstream_value="${upstream_value%\'}"
      export BACKEND_URL="$upstream_value"
    fi
  done <.env
fi
mkdir -p .logs
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 >.logs/api.log 2>&1 &
api_pid=$!
(cd frontend && exec node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port 3000) >.logs/frontend.log 2>&1 &
frontend_pid=$!
cleanup() {
  kill "$api_pid" "$frontend_pid" 2>/dev/null || true
  wait "$api_pid" "$frontend_pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
echo 'Choridngo: http://localhost:3000 | API docs: http://127.0.0.1:8000/docs'
echo 'Logs: .logs/ | Press Ctrl+C to stop both services.'
while kill -0 "$api_pid" 2>/dev/null && kill -0 "$frontend_pid" 2>/dev/null; do sleep 1; done
echo 'A service exited. Inspect .logs/api.log and .logs/frontend.log.' >&2
exit 1

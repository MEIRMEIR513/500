#!/usr/bin/env bash
set -Eeuo pipefail
PORT="${DESKTOP_PORT:-6080}"
STATE_DIR="$HOME/.cloud-desktop"
if curl -fsS "http://127.0.0.1:$PORT/health"; then
  echo
  if [[ -f "$STATE_DIR/pids" ]]; then
    echo "Processes:"
    cat "$STATE_DIR/pids"
  fi
else
  echo "Cloud Desktop is not responding on local port $PORT."
  if [[ -f "$STATE_DIR/logs/server.log" ]]; then
    echo "Recent server log:"
    tail -n 30 "$STATE_DIR/logs/server.log" || true
  fi
  exit 1
fi

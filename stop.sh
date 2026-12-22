#!/usr/bin/env bash
set -Eeuo pipefail
STATE_DIR="$HOME/.cloud-desktop"
PID_FILE="$STATE_DIR/pids"
if [[ ! -f "$PID_FILE" ]]; then
  echo "Cloud Desktop is not running (no PID file)."
  exit 0
fi
START_PID="$(awk -F= '$1=="START_PID"{print $2}' "$PID_FILE" 2>/dev/null || true)"
SERVER_PID="$(awk -F= '$1=="SERVER_PID"{print $2}' "$PID_FILE" 2>/dev/null || true)"
CHROME_PID="$(awk -F= '$1=="CHROME_PID"{print $2}' "$PID_FILE" 2>/dev/null || true)"
XVFB_PID="$(awk -F= '$1=="XVFB_PID"{print $2}' "$PID_FILE" 2>/dev/null || true)"

if [[ -n "$START_PID" ]] && kill -0 "$START_PID" 2>/dev/null; then
  kill -TERM "$START_PID" 2>/dev/null || true
  for _ in $(seq 1 30); do
    kill -0 "$START_PID" 2>/dev/null || break
    sleep 0.2
  done
fi
for pid in "$SERVER_PID" "$CHROME_PID" "$XVFB_PID"; do
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then kill -TERM "$pid" 2>/dev/null || true; fi
done
rm -f "$PID_FILE" "$STATE_DIR/access-code"
echo "Stop signal sent to the Desktop processes."

#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MAMBA_ROOT_PREFIX="$HOME/mamba"
ENV_PREFIX="$MAMBA_ROOT_PREFIX/envs/cloud-desktop"
STATE_DIR="$HOME/.cloud-desktop"
PID_FILE="$STATE_DIR/pids"
TOKEN_FILE="$STATE_DIR/access-code"
LOG_DIR="$STATE_DIR/logs"
PORT="${DESKTOP_PORT:-6080}"
WIDTH="${DESKTOP_WIDTH:-1280}"
HEIGHT="${DESKTOP_HEIGHT:-800}"

if [[ ! -x "$ENV_PREFIX/bin/Xvfb" || ! -x "$ENV_PREFIX/bin/python" ]]; then
  bash "$ROOT_DIR/setup.sh"
fi

mkdir -p "$STATE_DIR" "$LOG_DIR" "$STATE_DIR/profile"
chmod 700 "$STATE_DIR" "$STATE_DIR/profile"

if [[ -f "$PID_FILE" ]]; then
  OLD_START_PID="$(awk -F= '$1=="START_PID"{print $2}' "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "$OLD_START_PID" ]] && kill -0 "$OLD_START_PID" 2>/dev/null; then
    echo "Cloud Desktop is already running (PID $OLD_START_PID). Run ./stop.sh first." >&2
    exit 1
  fi
  rm -f "$PID_FILE"
fi

export MAMBA_ROOT_PREFIX
export PATH="$ENV_PREFIX/bin:$HOME/bin:$HOME/.local/bin:$PATH"
export LD_LIBRARY_PATH="$ENV_PREFIX/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export XAUTHORITY=/dev/null

XVFB_PID=""
CHROME_PID=""
SERVER_PID=""
DISPLAY_FILE=""
cleanup() {
  trap - EXIT INT TERM
  set +e
  [[ -n "$SERVER_PID" ]] && kill -TERM "$SERVER_PID" 2>/dev/null
  [[ -n "$CHROME_PID" ]] && kill -TERM "$CHROME_PID" 2>/dev/null
  [[ -n "$XVFB_PID" ]] && kill -TERM "$XVFB_PID" 2>/dev/null
  [[ -n "$SERVER_PID" ]] && wait "$SERVER_PID" 2>/dev/null
  [[ -n "$CHROME_PID" ]] && wait "$CHROME_PID" 2>/dev/null
  [[ -n "$XVFB_PID" ]] && wait "$XVFB_PID" 2>/dev/null
  rm -f "$PID_FILE" "$TOKEN_FILE"
  [[ -n "$DISPLAY_FILE" ]] && rm -f "$DISPLAY_FILE" || true
  echo "Cloud Desktop stopped."
}
trap cleanup EXIT INT TERM

DISPLAY_FILE="$(mktemp "$STATE_DIR/display.XXXXXX")"
echo "== Starting virtual display ${WIDTH}x${HEIGHT} =="
"$ENV_PREFIX/bin/Xvfb" -displayfd 3 -screen 0 "${WIDTH}x${HEIGHT}x24" -ac -nolisten tcp 3>"$DISPLAY_FILE" >"$LOG_DIR/xvfb.log" 2>&1 &
XVFB_PID=$!
DISPLAY_NUM=""
for _ in $(seq 1 100); do
  if [[ -s "$DISPLAY_FILE" ]]; then
    DISPLAY_NUM="$(head -n 1 "$DISPLAY_FILE" | tr -d '[:space:]')"
    break
  fi
  if ! kill -0 "$XVFB_PID" 2>/dev/null; then break; fi
  sleep 0.1
done
if [[ -z "$DISPLAY_NUM" ]]; then
  echo "Xvfb failed to start. Log follows:" >&2
  cat "$LOG_DIR/xvfb.log" >&2 || true
  exit 1
fi
export DISPLAY=":$DISPLAY_NUM"
echo "Using DISPLAY=$DISPLAY"

CHROME_BIN="$(find "$HOME/browser/chrome" -type f -path '*/chrome-linux64/chrome' -perm -u+x 2>/dev/null | sort -V | tail -n 1)"
[[ -n "$CHROME_BIN" ]] || { echo "Chrome is missing. Run ./setup.sh." >&2; exit 1; }

TOKEN="$("$ENV_PREFIX/bin/python" -c 'import secrets; print(secrets.token_urlsafe(24))')"
printf '%s\n' "$TOKEN" > "$TOKEN_FILE"
chmod 600 "$TOKEN_FILE"

CHROME_ARGS=(
  "--user-data-dir=$STATE_DIR/profile"
  "--no-sandbox"
  "--disable-dev-shm-usage"
  "--window-size=${WIDTH},${HEIGHT}"
  "--window-position=0,0"
  "--no-first-run"
  "--no-default-browser-check"
  "--disable-session-crashed-bubble"
)
START_URL="${START_URL:-about:blank}"
echo "== Starting Chrome =="
"$CHROME_BIN" "${CHROME_ARGS[@]}" "$START_URL" >"$LOG_DIR/chrome.log" 2>&1 &
CHROME_PID=$!

export DESKTOP_TOKEN="$TOKEN"
export DESKTOP_PORT="$PORT"
export DESKTOP_WIDTH="$WIDTH"
export DESKTOP_HEIGHT="$HEIGHT"

echo "== Starting Cloud Shell desktop service on port $PORT for Azure Web Preview =="
"$ENV_PREFIX/bin/python" "$ROOT_DIR/desktop_server.py" >"$LOG_DIR/server.log" 2>&1 &
SERVER_PID=$!
printf 'START_PID=%s\nXVFB_PID=%s\nCHROME_PID=%s\nSERVER_PID=%s\nDISPLAY=%s\nPORT=%s\n' \
  "$$" "$XVFB_PID" "$CHROME_PID" "$SERVER_PID" "$DISPLAY" "$PORT" > "$PID_FILE"
chmod 600 "$PID_FILE"

READY=0
for _ in $(seq 1 50); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then READY=1; break; fi
  if ! kill -0 "$SERVER_PID" 2>/dev/null; then break; fi
  sleep 0.2
done
if [[ "$READY" -ne 1 ]]; then
  echo "Desktop gateway failed to start. Server log follows:" >&2
  cat "$LOG_DIR/server.log" >&2 || true
  exit 1
fi

echo
echo "=============================================================="
echo " Azure Cloud Desktop is ready"
echo " Local port: $PORT"
echo " Resolution: ${WIDTH}x${HEIGHT}"
echo " Access code: $TOKEN"
echo "=============================================================="
echo "In Azure Cloud Shell choose Web Preview -> Open port -> $PORT."
echo "Enter the access code above in the Desktop page."
echo "Keep this terminal session active; Ctrl+C stops the desktop."
echo

wait "$SERVER_PID"

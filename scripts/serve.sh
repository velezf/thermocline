#!/usr/bin/env bash
# Start the dev server in the background and wait until it answers.
#   scripts/serve.sh [port]     (default DEFAULT_PORT in src/thermocline/__init__.py)
# Its output goes to instance/server.log (gitignored). Stop it with scripts/stop.sh.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
. "$ROOT/scripts/server-lib.sh"

case "${1:-}" in
  -h | --help)
    echo "usage: scripts/serve.sh [port]   (default: port $(default_port), DEFAULT_PORT)"
    exit 0
    ;;
esac
PORT="${1:-$(default_port)}"
# localhost, not 127.0.0.1: passkeys are tied to a name (ADR 0056); the health check below
# talks to the address Flask binds.
URL="http://localhost:$PORT/"

pid="$(listener "$PORT")"
if [ -n "$pid" ]; then
  if is_server "$pid"; then
    echo "thermocline is already running at $URL (pid $pid)"
    exit 0
  fi
  echo "port $PORT is held by another program (pid $pid): $(command_of "$pid")" >&2
  exit 1
fi

mkdir -p instance
LOG="$ROOT/instance/server.log"
nohup uv run flask --app thermocline run --port "$PORT" >"$LOG" 2>&1 &
started=$!

for _ in $(seq 1 100); do # up to about 30 s: a first run may set up the environment
  if curl -fs -o /dev/null "http://127.0.0.1:$PORT/healthz"; then
    echo "thermocline is running at $URL"
    echo "  log: instance/server.log   stop: scripts/stop.sh${1:+ $PORT}"
    exit 0
  fi
  kill -0 "$started" 2>/dev/null || break
  sleep 0.3
done

if kill -0 "$started" 2>/dev/null; then
  echo "thermocline (pid $started) has not answered on $URL yet; see instance/server.log" >&2
else
  echo "thermocline did not start; the end of instance/server.log:" >&2
  tail -20 "$LOG" >&2
fi
exit 1

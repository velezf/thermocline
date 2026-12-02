#!/usr/bin/env bash
# Stop the dev server started by scripts/serve.sh.
#   scripts/stop.sh [port]      (default DEFAULT_PORT in src/thermocline/__init__.py)
# Only a process whose command line is the dev server's is stopped; anything else on the port
# is left alone.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
. "$ROOT/scripts/server-lib.sh"

case "${1:-}" in
  -h | --help)
    echo "usage: scripts/stop.sh [port]   (default: port $(default_port), DEFAULT_PORT)"
    exit 0
    ;;
esac
PORT="${1:-$(default_port)}"

pid="$(listener "$PORT")"
if [ -z "$pid" ]; then
  echo "thermocline is not running on port $PORT"
  exit 0
fi
if ! is_server "$pid"; then
  echo "port $PORT is held by another program (pid $pid), not thermocline; leaving it alone:" >&2
  echo "  $(command_of "$pid")" >&2
  exit 1
fi

kill "$pid"
for _ in $(seq 1 50); do # up to about 5 s for the port to close
  if [ -z "$(listener "$PORT")" ]; then
    echo "stopped thermocline (pid $pid) on port $PORT"
    exit 0
  fi
  sleep 0.1
done
echo "pid $pid still holds port $PORT after 5 s; sending SIGKILL" >&2
kill -9 "$pid" 2>/dev/null || true
echo "stopped thermocline (pid $pid) on port $PORT"

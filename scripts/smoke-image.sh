#!/usr/bin/env bash
# Check a built image for real; CI runs this after building it (.github/workflows/ci.yml).
#   scripts/smoke-image.sh [image]     (default: thermocline)
# 1. Nothing personal inside: no .env, no database, no tests or git history, an empty instance.
# 2. It runs as an unprivileged user.
# 3. libdivecomputer loads, so imports work.
# 4. gunicorn starts with one threaded worker, creates the database and answers /healthz.
set -euo pipefail

IMAGE="${1:-thermocline}"
fail() {
  echo "smoke-image: FAIL: $*" >&2
  exit 1
}
in_image() { docker run --rm "$IMAGE" "$@"; }

# 1. The allowlist (.dockerignore) held. The virtualenv's own packages are not searched.
leaked="$(in_image sh -c 'find /app -path /app/.venv -prune -o \( -name ".env*" -o -name "*.sqlite3*" \
  -o -name "*.db" -o -name tests -o -name .git -o -name vendor \) -print; find /app/instance -mindepth 1')" ||
  fail "could not search /app and /app/instance: is $IMAGE a thermocline image?"
[ -z "$leaked" ] || fail "the image holds files that must stay out of it:
$leaked"

# 2.
[ "$(in_image id -u)" != 0 ] || fail "the image runs as root"

# 3.
in_image python -c 'import os; from thermocline import libdc
libdc.load(os.environ["THERMOCLINE_LIBDC"], None)' || fail "libdivecomputer does not load"

# 4. DEFAULT_PORT, read from the app in the image.
port="$(in_image python -c 'from thermocline import DEFAULT_PORT; print(DEFAULT_PORT)')"
cid="$(docker run -d -p "127.0.0.1::$port" "$IMAGE")"
trap 'docker rm -f "$cid" >/dev/null 2>&1 || true' EXIT
addr="$(docker port "$cid" "$port/tcp" | head -1)"

body=""
for _ in $(seq 1 60); do # up to about 30 s
  body="$(curl -fsS "http://$addr/healthz" 2>/dev/null)" && break
  [ "$(docker inspect -f '{{.State.Running}}' "$cid")" = true ] || break
  sleep 0.5
done
logs="$(docker logs "$cid" 2>&1)"
echo "$body" | grep -q '"ok": *true' || fail "no answer on /healthz; the container log:
$logs"
grep -q 'Using worker: gthread' <<<"$logs" || fail "gunicorn is not using threads:
$logs"
[ "$(grep -c 'Booting worker' <<<"$logs")" = 1 ] || fail "gunicorn did not start exactly one worker:
$logs"
docker exec "$cid" test -s /app/instance/thermocline.sqlite3 || fail "no database in /app/instance"

echo "smoke-image: ok ($IMAGE)"

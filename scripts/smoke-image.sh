#!/usr/bin/env bash
# Check a built image for real; CI runs this after building it (.github/workflows/ci.yml).
#   scripts/smoke-image.sh [image]     (default: thermocline)
# 1. Nothing personal inside: no .env, no database, no tests or git history, an empty instance.
# 2. It runs as an unprivileged user.
# 3. libdivecomputer loads, so imports work.
# 4. gunicorn starts with one threaded worker, creates the database and answers /healthz.
# 5. The import worker locks itself down under Docker's own seccomp profile, and an import
#    through it works (ADR 0059).
# 6. The deploy document can unpack deploy/ from it, as it does on the instance (ADR 0054).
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

# 5. After lock_down, opening a file is refused; then a real import, run by the worker.
locked="$(in_image python -I -c 'from thermocline.importers.sandbox import lock_down
lock_down(256)
try:
    open("/etc/hostname")
except PermissionError:
    print("refused")' 2>&1)" || true
[ "$locked" = refused ] || fail "the import worker's lock-down does not hold in the image: $locked"
fixtures="$(cd "$(dirname "$0")/.." && pwd)/tests/fixtures/shearwater-import"
imported="$(docker run --rm -v "$fixtures:/fixtures:ro" "$IMAGE" sh -c \
  'flask --app thermocline users create Smoke >/dev/null &&
   flask --app thermocline import-shearwater /fixtures/two_dives.db --user 1' 2>&1)" ||
  fail "an import in the image failed:
$imported"
grep -q 'added 2, already had 0' <<<"$imported" || fail "the import in the image added the wrong dives:
$imported"

# 6. As the deploy document does it (infra/thermocline_infra/server.py DEPLOY_COMMANDS).
unpacked="$(docker run --rm --entrypoint tar "$IMAGE" -C /app/deploy -cf - . | tar -tvf -)" ||
  fail "could not unpack /app/deploy from the image"
grep -Eq '^-rwx.* \./install\.sh$' <<<"$unpacked" || fail "no executable install.sh in /app/deploy:
$unpacked"

echo "smoke-image: ok ($IMAGE)"

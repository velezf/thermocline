#!/bin/bash
# Replaces the server's database with a whole-database backup from the backup bucket
# (ADR 0060). Run as root on the instance, in a Session Manager shell:
#
#   restore.sh <key>             downloads and checks the file; changes nothing
#   restore.sh <key> --replace   and puts it in place of the server's database
#
# <key> is an object in the backup bucket: restore/<file>.sqlite3 (uploaded by the operator,
# docs/aws-setup.md) or one of the server's own, backups/<label>/<year>/<month>/<file>.sqlite3.gz
# (deploy/backup.sh).
#
# 1. Downloads the file and asks the installed image whether the app could start on it
#    (check_restorable, src/thermocline/backup/core.py), in a container with no network.
# 2. With --replace: backs up the server's database (backup.sh pre-restore; a failed backup
#    stops here, with the app still running), stops the app, swaps the file in, starts the app.
# 3. Waits for /healthz. If it never answers, puts the pre-restore copy back. Exit 1 then.
#
# THERMOCLINE_HOST_ROOT prefixes every host path; tests set it, the server never does.
set -euo pipefail

APP_PORT=8787 # DEFAULT_PORT, src/thermocline/__init__.py
APP_UID=10001 # the image's user (Dockerfile; infra/thermocline_infra/names.py APP_UID)
HEALTH_WAIT_S="${THERMOCLINE_HEALTH_WAIT_S:-120}"

usage() {
  echo "usage: restore.sh restore/<file>.sqlite3[.gz] [--replace]" >&2
  echo "       restore.sh backups/<label>/<year>/<month>/<file>.sqlite3.gz [--replace]" >&2
  exit 2
}

key="${1:-}"
replace="${2:-}"
[ "$#" -le 2 ] || usage
[[ "$key" =~ ^(restore|backups)/[A-Za-z0-9._/-]+\.sqlite3(\.gz)?$ ]] || usage
[[ "$key" != *..* ]] || usage
[ -z "$replace" ] || [ "$replace" = "--replace" ] || usage

root="${THERMOCLINE_HOST_ROOT:-}"
etc="$root/etc/thermocline"
lib="$root/usr/local/lib/thermocline"
data="$root/var/lib/thermocline"
db="$data/thermocline.sqlite3"
incoming="$data/incoming"

if [ ! -f "$etc/image" ]; then
  echo "restore: no image is installed to check the file with; deploy first" >&2
  exit 1
fi
image="$(sed -n 's/^IMAGE=//p' "$etc/image")"
# shellcheck source=/dev/null
. "$etc/infra.env" # BACKUP_BUCKET, AWS_REGION (written at first boot)

log() { echo "restore: $*"; }

healthy() {
  local waited=0
  while [ "$waited" -lt "$HEALTH_WAIT_S" ]; do
    if curl -fsS --max-time 3 "http://127.0.0.1:$APP_PORT/healthz" >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
    waited=$((waited + 2))
  done
  return 1
}

# What a database file holds, said by the installed image; fails if the app could not start
# on it.
holds() { # <path relative to /app/instance>
  docker run --rm --network none -v "$data:/app/instance" "$image" python -c '
import sys
from thermocline.backup.core import BackupError, check_restorable
try:
    found = check_restorable(sys.argv[1])
except BackupError as exc:
    sys.exit(f"restore: {exc}")
print("schema version {version}, {dives} dives, {accounts} accounts".format(**found))
' "/app/instance/$1"
}

# --- 1. Download and check -----------------------------------------------------------------

rm -rf "$incoming"
install -d -m 755 "$incoming"
trap 'rm -rf "$incoming"' EXIT

name="$(basename "$key")"
aws s3 cp --region "$AWS_REGION" --only-show-errors "s3://$BACKUP_BUCKET/$key" "$incoming/$name"
if [[ "$name" == *.gz ]]; then
  gunzip "$incoming/$name"
  name="${name%.gz}"
fi
chmod 644 "$incoming/$name" # read by the image's user

found="$(holds "incoming/$name")"
log "$key: $found"
if [ -z "$replace" ]; then
  log "nothing changed; to put it in place of the server's database:"
  log "  restore.sh $key --replace"
  exit 0
fi

# --- 2. Back up, then swap -----------------------------------------------------------------

previous=""
if [ -f "$db" ]; then
  previous="$("$lib/backup.sh" pre-restore)"
  before="$(holds "offsite/$(basename "$previous")" 2>/dev/null || echo "contents not read")"
  log "the server's database ($before) is backed up to $previous"
else
  log "the server has no database yet: nothing to back up"
fi

put() { # <file>: in place of the database, owned by the image's user
  rm -f "$db-wal" "$db-shm"
  cp "$1" "$db.new"
  chown "$APP_UID:$APP_UID" "$db.new"
  chmod 600 "$db.new"
  mv "$db.new" "$db"
}

systemctl stop thermocline.service
put "$incoming/$name"
systemctl start thermocline.service

# --- 3. Healthy, or back to the previous database ------------------------------------------

if healthy; then
  log "restored $key"
  exit 0
fi

echo "restore: the app did not answer /healthz within ${HEALTH_WAIT_S}s on $key" >&2
journalctl -u thermocline.service -n 60 --no-pager >&2 || true
systemctl stop thermocline.service
if [ -n "$previous" ]; then
  put "$previous"
else
  rm -f "$db" "$db-wal" "$db-shm"
fi
systemctl start thermocline.service
if healthy; then
  echo "restore: the previous database is back and the app answers" >&2
else
  echo "restore: the previous database is back, but the app does not answer /healthz" >&2
fi
exit 1

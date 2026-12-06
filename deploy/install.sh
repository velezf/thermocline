#!/bin/bash
# Installs and starts the thermocline image this file came in (ADR 0054). The deploy document
# (infra/thermocline_infra/server.py) runs it as root on the instance, after pulling the image
# by digest and unpacking this folder from it:
#
#   install.sh sha256:<64 hex digits>
#
# 1. Installs the files around the containers: systemd units (the nightly backup's and the
#    weekly host update's timers among them), the Caddyfile, scripts.
# 2. Backs up the database (deploy/backup.sh); a failed backup stops the deploy here.
# 3. Points thermocline.service at the new image and restarts it (Caddy only if its files
#    changed).
# 4. Waits for /healthz. If it never answers, goes back to the previous image, and to the
#    pre-deploy copy of the database if the new image migrated it (an older image refuses a
#    newer database). Exit 1 either way, so the deploy shows as failed.
#
# THERMOCLINE_HOST_ROOT prefixes every host path; tests set it, the server never does.
set -euo pipefail

IMAGE_REPO="ghcr.io/velezf/thermocline" # infra/thermocline_infra/names.py IMAGE
APP_PORT=8787                           # DEFAULT_PORT, src/thermocline/__init__.py
HEALTH_WAIT_S="${THERMOCLINE_HEALTH_WAIT_S:-120}"

digest="${1:-}"
if [[ ! "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
  echo "install.sh: not an image digest: '$digest' (sha256:<64 hex digits>)" >&2
  exit 2
fi

root="${THERMOCLINE_HOST_ROOT:-}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
etc="$root/etc/thermocline"
lib="$root/usr/local/lib/thermocline"
units="$root/etc/systemd/system"
data="$root/var/lib/thermocline"
releases="$root/opt/thermocline/releases"
image="$IMAGE_REPO@$digest"

log() { echo "install: $*"; }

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

# The schema version (PRAGMA user_version) of a database file, read by an image's Python.
user_version() { # <image> <path relative to /app/instance>
  docker run --rm --network none -v "$data:/app/instance" "$1" python -c \
    'import sqlite3, sys; print(sqlite3.connect(f"file:/app/instance/{sys.argv[1]}?mode=ro", uri=True).execute("PRAGMA user_version").fetchone()[0])' \
    "$2"
}

# --- 1. The files around the containers ----------------------------------------------------

install -d -m 755 "$etc" "$lib" "$units"
# Not there before the first deploy; under pipefail a failing cat would end the script here.
caddy_before="$({ cat "$etc/Caddyfile" "$units/caddy.service" 2>/dev/null || true; } | cksum)"
install -m 755 "$here/backup.sh" "$here/load-secrets.sh" "$here/restore.sh" "$here/os-update.sh" \
  "$lib/"
install -m 644 "$here/Caddyfile" "$etc/Caddyfile"
install -m 644 "$here"/systemd/*.service "$here"/systemd/*.timer "$units/"
caddy_after="$(cat "$etc/Caddyfile" "$units/caddy.service" | cksum)"
systemctl daemon-reload

previous=""
if [ -f "$etc/image" ]; then
  previous="$(sed -n 's/^IMAGE=//p' "$etc/image")"
fi
if [ "$previous" = "$image" ]; then
  log "$image is already the installed image; restarting it"
fi

# --- 2. Back up first (there is a database from the first deploy on) ------------------------

pre_deploy=""
if [ -f "$data/thermocline.sqlite3" ]; then
  # The previous image reads it: the new one might expect a newer schema.
  pre_deploy="$(THERMOCLINE_BACKUP_IMAGE="${previous:-$image}" "$lib/backup.sh" pre-deploy)"
  log "backed up to $pre_deploy"
else
  log "no database yet: nothing to back up (first deploy)"
fi

# --- 3. Switch ------------------------------------------------------------------------------

echo "IMAGE=$image" >"$etc/image.new"
mv "$etc/image.new" "$etc/image"
timers="thermocline-backup.timer thermocline-os-update.timer"
# shellcheck disable=SC2086  # two unit names
systemctl enable thermocline.service caddy.service $timers
systemctl restart thermocline.service
if [ "$caddy_before" != "$caddy_after" ] || ! systemctl is-active --quiet caddy.service; then
  systemctl restart caddy.service
fi
# shellcheck disable=SC2086
systemctl start $timers

# --- 4. Healthy, or back to the previous image ----------------------------------------------

if healthy; then
  log "deployed $image"
  # Keep the newest three unpacked releases; images not in use are pulled again by digest if
  # ever needed.
  { ls -1dt "$releases"/*/ 2>/dev/null || true; } | tail -n +4 | while read -r old; do
    rm -rf "$old"
  done
  docker image prune -af >/dev/null || true
  exit 0
fi

echo "install: $image did not answer /healthz within ${HEALTH_WAIT_S}s" >&2
journalctl -u thermocline.service -n 60 --no-pager >&2 || true
if [ -z "$previous" ] || [ "$previous" = "$image" ]; then
  echo "install: no previous image to go back to; thermocline is down" >&2
  exit 1
fi

systemctl stop thermocline.service
if [ -n "$pre_deploy" ]; then
  copy="offsite/$(basename "$pre_deploy")"
  if [ "$(user_version "$previous" thermocline.sqlite3)" != "$(user_version "$previous" "$copy")" ]; then
    # The new image migrated the database; the previous one would refuse it.
    echo "install: the database was migrated; restoring the pre-deploy copy" >&2
    rm -f "$data/thermocline.sqlite3-wal" "$data/thermocline.sqlite3-shm"
    cp -p "$data/$copy" "$data/thermocline.sqlite3"
  fi
fi
echo "IMAGE=$previous" >"$etc/image.new"
mv "$etc/image.new" "$etc/image"
systemctl start thermocline.service
if healthy; then
  echo "install: rolled back to $previous" >&2
else
  echo "install: rolled back to $previous, which does not answer /healthz either" >&2
fi
exit 1

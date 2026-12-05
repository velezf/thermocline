#!/bin/bash
# A verified copy of the database, compressed, to the backup bucket (ADR 0054):
#
#   backup.sh nightly|pre-deploy|pre-restore|manual
#
# Nightly from thermocline-backup.timer, before every deploy (install.sh) and before a restore
# (restore.sh). Prints the local copy's path, which those two keep to go back to.
#
# The copy is made by the app's own make_backup (src/thermocline/backup/core.py: SQLite's online
# backup, an integrity check, row counts) in a throwaway container of the installed image, with
# no network, as the image's own user, so it is consistent while the app writes. The newest
# three of each label stay in /var/lib/thermocline/offsite; the bucket keeps 35 days.
#
# THERMOCLINE_HOST_ROOT prefixes every host path (tests only); THERMOCLINE_BACKUP_IMAGE picks
# the image that makes the copy (install.sh passes the one being replaced).
set -euo pipefail

label="${1:-}"
case "$label" in
  nightly | pre-deploy | pre-restore | manual) ;;
  *)
    echo "usage: backup.sh nightly|pre-deploy|pre-restore|manual" >&2
    exit 2
    ;;
esac

root="${THERMOCLINE_HOST_ROOT:-}"
etc="$root/etc/thermocline"
data="$root/var/lib/thermocline"
# shellcheck source=/dev/null
. "$etc/infra.env" # BACKUP_BUCKET, AWS_REGION (written at first boot)
image="${THERMOCLINE_BACKUP_IMAGE:-$(sed -n 's/^IMAGE=//p' "$etc/image")}"

inside="$(docker run --rm --network none -v "$data:/app/instance" "$image" python -c '
import sys
from thermocline.backup.core import make_backup
print(make_backup("/app/instance/thermocline.sqlite3", "/app/instance/offsite", label=sys.argv[1], keep=3))
' "$label")"
case "$inside" in
  /app/instance/offsite/thermocline-*.sqlite3) ;;
  *)
    echo "backup.sh: unexpected answer from make_backup: $inside" >&2
    exit 1
    ;;
esac
copy="$data/${inside#/app/instance/}"
name="$(basename "$copy")"

gzip -c "$copy" >"$copy.gz"
trap 'rm -f "$copy.gz"' EXIT
# backups/<label>/<year>/<month>/<file>.gz: the time is in the file name, in UTC.
key="backups/$label/${name:12:4}/${name:16:2}/$name.gz"
aws s3 cp --region "$AWS_REGION" --only-show-errors "$copy.gz" "s3://$BACKUP_BUCKET/$key" >&2
echo "backup.sh: s3://$BACKUP_BUCKET/$key" >&2
echo "$copy"

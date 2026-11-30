# 0022: Backups are verified SQLite copies, made daily while the app is used, before imports and on demand

Status: accepted, 2026-11-30

## Decision

- `thermocline.backup` copies the app database with SQLite's online backup API
  (`sqlite3.Connection.backup`), which gives a consistent copy even while the app writes.
- A copy only counts once it is verified: `PRAGMA integrity_check` returns `ok` and every
  table holds as many rows as in the source. Otherwise the file is deleted and the
  command fails (`make_backup` in `src/thermocline/backup/core.py`).
- Three triggers: `flask backup` (manual, optional `--dest`); automatically once a day
  while the app serves requests (a request checks at most hourly, off under testing); and
  before every import (`app.extensions["backup"]`, called by `thermocline.importers`).
- Files are named by time and label and live in `BACKUP_DIR`: a `backups` folder next to
  the database by default, or `THERMOCLINE_BACKUP_DIR`. The newest `BACKUP_KEEP` (14) are
  kept. Contract: `docs/api.md`, "Backups".

## Alternatives

- A launchd job or cron entry: OS-specific setup outside the repo, and it runs while the
  app is closed, when nothing can have changed. The app is the only writer, so backing up
  while it is in use covers every change. `flask backup` can still be scheduled.
- Copying the file with `cp`: can capture a half-written database mid-transaction.
- Litestream or another replication service: a separate always-on process for a
  one-person app.
- Backups inside the database folder only: kept as the default (it protects against bad
  edits and importer bugs), with `THERMOCLINE_BACKUP_DIR` for another disk; a backup on
  the same disk does not survive that disk.

## Evidence

- Planning (2026-11-29): "Automatic nightly backups of the SQLite database", so this app
  does not become another MacDive trap.
- Tests in `tests/test_backup.py`: `test_make_backup_copies_every_row_and_verifies`,
  `test_failed_verification_leaves_no_file`, `test_rotation_keeps_the_newest`,
  `test_automatic_backup_on_first_request_then_not_again`, `test_import_backs_up_first`.

## Consequences

- A failed pre-import backup is logged and the import still runs: the import is one
  transaction and never changes a stored dive (ADR 0005).
- Restoring is manual: stop the app and copy a backup over the database file.
- Backups hold everything the database holds, including raw computer logs (ADR 0005), so
  a backup folder is as personal as `instance/` and must stay out of git (ADR 0011).

# 0034: A Data tab downloads a verified backup; the top bar stays as it is

Status: accepted, 2026-12-01

## Decision

- `GET /data/thermocline.sqlite3` (`src/thermocline/backup/routes.py`) downloads the whole
  database. It is a backup made like any other: `make_backup` (ADR 0022), so it is an online
  copy that has passed `PRAGMA integrity_check` and per-table row counts. The copy is made in a
  temporary folder that is removed before the response goes out, so it never takes a slot in
  `BACKUP_DIR`'s rotation. It is named like a backup, `thermocline-<YYYYmmdd-HHMMSS>-export.sqlite3`,
  so `list_backups` recognises a download put back in a backups folder. A copy that fails its
  check gives a 500 and no file.
- `/data` ("Your data") shows that download, the Subsurface export (ADR 0023) and the backups in
  `BACKUP_DIR`, newest first, along with the database path a backup is restored over.
  Contract: `docs/api.md`, "Backups".
- Courses, Sites and Data live in the logbook's tab row (`subnav` in
  `templates/logbook/_macros.html`): Logbook | Trips | Courses | Sites | Data. The top bar keeps
  its five links.

## Alternatives

- Top-bar links for Courses and Sites: Frank, 2026-12-01: "I like the simple top bar can we add
  courses and the like to another place?"
- A ⋯ menu at the end of the top bar, or the export on the Import page: offered, and Frank chose
  the logbook tabs plus a Data tab.
- Copying the database file as it is (`send_file` on `DATABASE`): it can catch a write half
  done, and it isn't checked.
- Making the download in `BACKUP_DIR`: each download would push an older daily backup out of
  the newest `BACKUP_KEEP`.
- A JSON or CSV dump: it can't be restored by copying a file back, and every schema change
  would mean another format to keep up. The SQLite file opens in any SQLite tool.

## Evidence

- Frank, 2026-12-01: "I want to ensure theres a back up of the thermocline data some where. So
  we mind as well build an export themocline data feature. So i can store the db somewhere
  seperate manually".
- Tests: `tests/test_data_page.py` (the download is a checked copy of every table; it carries an
  edit made just before; it leaves no file behind in the temp folder or `BACKUP_DIR`; a copy
  that fails verification sends no file; the page lists backups newest first);
  `test_subnav_links_data` in `tests/test_logbook_pages.py`.
- Headless Chrome on a copy of Frank's log: every logbook tab showed Data; `/data` read
  "78 dives · 10 sites · 2 trips · 1 course · 2.1 MB"; clicking Download saved
  `thermocline-20261201-081451-export.sqlite3` (2,068,480 bytes, integrity `ok`, 78 dives,
  10 sites), served as `application/vnd.sqlite3` with `Cache-Control: no-store`.

## Consequences

- The download is held in memory while it is sent: about 2 MB for 78 dives today.
- Restoring stays manual (ADR 0022): stop the app and copy the file over the database.
- A download holds everything a backup does, raw computer logs included, so it is as personal as
  `instance/`. Keep it in a private place.

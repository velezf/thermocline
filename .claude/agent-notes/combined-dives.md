# Stream: combined-dives

## Preflight report (2026-12-02, before any change)

- Objective: combine dives in the log without merging them. Two or more logs of one dive (a
  dive split by a brief surfacing, or the same dive on two computers) show as one logbook row
  and one per-session view; every part keeps its own dive row, samples, raw log and conditions
  snapshot; splitting loses nothing. Spec: the orchestrator's assignment (points 1–10).
- Repository: `<repo>`
- Worktree: `<repo>/.claude/worktrees/combined-dives` (verified with
  `pwd` and `git rev-parse --show-toplevel`)
- Branch: `feat/combined-dives` (verified with `git branch --show-current`)
- Base commit: `6fa83c9c2e948af3da7b7aa626c1b2ef02f57583` (`git rev-parse HEAD` at start; it is
  `main` at "merge: docs/resume-evening"). Working tree clean at start.
- ADR number reserved: 0051.
- May modify: `src/thermocline/logbook/` (new module mirroring `courses.py`, plus `pages.py`,
  `sheet.py`, `__init__.py`), `src/thermocline/templates/logbook/`,
  `src/thermocline/static/js/logbook/`, `src/thermocline/static/css/logbook.css`,
  `src/thermocline/schema.sql` (new tables right after the `course_dive` block), new tests
  (`tests/test_logbook_combined*.py`, `tests/js/logbook/…`), `docs/api.md` (rows in the
  "Logbook, journal, trips, courses, sites" section only), `docs/adr/0051-*.md` and its index
  row, this notes file.
- Must not modify: the api, ocean, importers, export and web packages, `static/js/map/`,
  `docs/RESUME.md`. Shared with other streams (keep edits small): `templates/logbook/logbook.html`,
  `templates/logbook/dive.html`, `logbook/pages.py`, `schema.sql`, `docs/api.md`,
  `docs/adr/README.md`.
- Relevant commits and files I can see: everything on `main` at the base commit, in particular
  ADR 0030 (courses group without merging) and ADR 0037 (trip headers), `logbook/courses.py`,
  `logbook/trips.py` (`ApiError`, `json_object`, `clean_dive_ids`), `logbook/pages.py`,
  `logbook/sheet.py` (`group_runs`), `templates/logbook/*.html`, `static/js/logbook/*.js`,
  `tests/test_logbook_*.py`, `tests/js/logbook/*.test.js`, `export/` (read only).
- Relevant changes I cannot see: `feat/manual-dive-entry` (api package `POST/DELETE
  /api/dives`, a `/dives/new` page in the logbook package, an "Add dive" button in the logbook
  header, an "Entered by hand" line and edit controls on the sheet) and `feat/dive-outlook` (a
  new outlook package, a table appended at the end of `schema.sql`, the map popup). A deleted
  dive (manual entry's `DELETE /api/dives/<id>`) must not leave a broken combination.
- Baseline on the base commit (run before any change):
  - `THERMOCLINE_LIBDC=…/libdivecomputer.dylib uv run pytest -q` → 770 passed, rc 0
  - `uv run ruff check` → All checks passed
  - `uv run ruff format --check` → 45 files would be reformatted, 107 already formatted
  - `node --test tests/js/map-ui/*.test.mjs` → 154 pass, 0 fail
  - `node --test tests/js/logbook/*.test.js` → 56 pass, 0 fail
- Validation commands I will use (from the worktree root):
  - `THERMOCLINE_LIBDC=<repo>/vendor/libdc-install/lib/libdivecomputer.dylib uv run pytest -q`
  - `uv run ruff check`
  - `uv run ruff format --check` (must stay at the 45 pre-existing files)
  - `node --test tests/js/map-ui/*.test.mjs`
  - `node --test tests/js/logbook/*.test.js`
  - manual check on a read-only copy of Frank's log in this worktree's `instance/`, app on
    port 8792 only (`scripts/serve.sh 8792` / `scripts/stop.sh 8792`).
- Frank's log, read only (`sqlite3 -readonly`): 78 dives, one computer (a Peregrine), so no
  two-computer overlaps; seven consecutive same-site pairs are under 10 minutes apart
  (gaps 69–452 s), the rest are 16 minutes or more.

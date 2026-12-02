# Stream: manual-dive-entry

## Preflight report

- **Objective:** add a dive by hand (Frank: "there should be a function to manually add a
  dive", then "move on it"): `POST /api/dives`, core fields editable and `DELETE` only on
  manual dives, a `/dives/new` page, an "Add dive" button on the logbook, "Entered by hand"
  plus edit/delete on a manual dive's sheet. Re-import, Subsurface export and conditions
  capture checked against a manual dive. ADR 0052.
- **Repository:** `<repo>`
- **Worktree:** `<repo>/.claude/worktrees/manual-dive-entry`
- **Branch:** `feat/manual-dive-entry` (verified with `git branch --show-current`)
- **Base commit:** `6fa83c9c2e948af3da7b7aa626c1b2ef02f57583` (main; verified with
  `git rev-parse HEAD` before any change; worktree clean)
- **May modify:** `src/thermocline/api/dives.py` (`api/__init__.py`, `api/blueprint.py` only if
  needed); `logbook/pages.py` (one `/dives/new` route); new `templates/logbook/dive_new.html`
  (or similar); a new JS module under `static/js/logbook/`; `templates/logbook/logbook.html`
  (one button); `templates/logbook/dive.html` ("Entered by hand" plus edit/delete controls);
  `static/js/logbook/dive.js` (minimal); `static/css/logbook.css`; new tests
  (`tests/test_api_dives_manual*.py`, `tests/js/logbook/...`); `docs/api.md` (rows in the
  thermocline.api section, one row in the logbook section); `docs/adr/0052-*.md` and one index
  row at the end of `docs/adr/README.md`; this notes file; the export package only if the
  Subsurface export breaks on a manual dive.
- **Must not modify:** `src/thermocline/schema.sql`, ocean, importers, web, `static/js/map/`,
  `docs/RESUME.md`.
- **Relevant commits and files I can see:** everything on main at 6fa83c9: `schema.sql`
  (`dive.fingerprint NOT NULL UNIQUE`; `sample`, `raw_log`, `conditions_snapshot`,
  `course_dive`, `photo` all `ON DELETE CASCADE` on `dive(id)`), `api/dives.py` (PATCH with
  `PATCHABLE`), `api/sites.py` (site moves drop snapshots, ADR 0021), `importers/service.py`
  (identity by fingerprint, ADR 0005), `export/subsurface.py` (ADR 0023), `ocean/store.py`
  and `ocean/routes.py` (capture needs the site's lat/lon and `start_local` only), the logbook
  pages, templates and JS, `docs/api.md`, ADRs 0001–0049.
- **Relevant changes I cannot see:** `feat/combined-dives` (logbook: grouping dives into one
  log row, new tables, logbook list rows, batch bar, a combined-dive panel on the sheet) and
  `feat/dive-outlook` (a new outlook package, the map popup). Both branch from the same base.
  Integration points: (1) if combined-dives adds a table referencing `dive(id)` without
  `ON DELETE CASCADE`, deleting a manual dive in a combined group would hit the foreign key;
  (2) both of us edit `logbook.html`, `dive.html`, `pages.py`, `docs/api.md`,
  `docs/adr/README.md`; my edits there are kept small and self-contained.
- **Validation commands:**
  - `cd <worktree> && THERMOCLINE_LIBDC=<repo>/vendor/libdc-install/lib/libdivecomputer.dylib uv run pytest -q`
  - `cd <worktree> && uv run ruff check`
  - `cd <worktree> && uv run ruff format --check` (the 45 pre-existing files only)
  - `cd <worktree> && node --test tests/js/map-ui/*.test.mjs`
  - `cd <worktree> && node --test tests/js/logbook/*.test.js`
  - manual check on a read-only copy of Frank's log, app on port 8793.
- **Baseline at 6fa83c9 (run in this worktree before any change):** pytest 770 passed,
  0 skipped (rc 0); ruff check rc 0; ruff format --check "45 files would be reformatted,
  107 files already formatted"; map-ui 154 pass; logbook JS 56 pass.

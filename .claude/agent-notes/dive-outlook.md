# dive-outlook agent notes

## Preflight report

- Stream name: dive-outlook
- Objective: a "dive outlook" per dive site: a one-word call per day (levels 1–4, Frank's
  labels) for the next days from forecast wind, waves and current, judged against the site's
  exposure worked out from OpenStreetMap water polygons; an API route and a 6-day strip in the
  map's site panel.
- Repository: <repo>
- Worktree: <repo>/.claude/worktrees/dive-outlook
- Branch: feat/dive-outlook (verified with `git branch --show-current`)
- Base commit: 6fa83c9c2e948af3da7b7aa626c1b2ef02f57583 (verified: HEAD == base, clean tree)
- May modify: new package `src/thermocline/outlook/`; its table at the END of
  `src/thermocline/schema.sql`; one line in `FEATURES` (`src/thermocline/__init__.py`); new
  `static/js/map/outlook.js` + a few lines in `static/js/map/home.js`; strip CSS in
  `static/css/map.css`; one colour variable in `static/css/base.css` `:root` if needed;
  `tests/test_outlook_*.py`, `tests/js/map-ui/outlook.test.mjs`, `tests/fixtures/outlook/`;
  a new section at the end of `docs/api.md`; `docs/adr/0050-*.md` + one row at the end of
  `docs/adr/README.md`; this notes file.
- Must not modify: logbook, api, importers, export packages; `docs/RESUME.md`; other streams'
  areas.
- Relevant commits/files I can see: everything up to 6fa83c9 (ocean/conditions.py,
  ocean/erddap.py, ocean/particles.py, ocean/store.py, static/js/map/home.js,
  watermask.js, ADRs 0044–0049).
- Relevant changes I cannot see: feat/combined-dives (logbook grouping dives) and
  feat/manual-dive-entry (api package + a logbook page), both from the same base. Expected
  overlap only in shared files: schema.sql (they add after `course_dive`, I append at the
  end), docs/api.md (other sections), docs/adr/README.md (one row each at the end).
- Baseline on the base commit (2026-12-02):
  - `THERMOCLINE_LIBDC=… uv run pytest -q`: 770 passed
  - `uv run ruff check`: All checks passed
  - `uv run ruff format --check`: 45 files would be reformatted, 107 already formatted
  - `node --test tests/js/map-ui/*.test.mjs`: 154 pass, 0 fail
  - `node --test tests/js/logbook/*.test.js`: 56 pass, 0 fail
- Validation commands (all from the worktree root):
  - `THERMOCLINE_LIBDC=<repo>/vendor/libdc-install/lib/libdivecomputer.dylib uv run pytest -q`
  - `uv run ruff check`
  - `uv run ruff format --check` (must stay at the 45 pre-existing files)
  - `node --test tests/js/map-ui/*.test.mjs`
  - `node --test tests/js/logbook/*.test.js`
  - live check against the real sources (Bonaire lee and windward shore, one of Frank's sites)

## RED checkpoint

- Tests: `tests/test_outlook_{levels,mvt,exposure,forecast,routes}.py`,
  `tests/js/map-ui/outlook.test.mjs`; fixtures `tests/fixtures/outlook/` (recorded
  2026-12-02 at Bonaire: water-only OpenFreeMap tiles, WW3 and GFS series; see its README).
- `uv run pytest -q tests/test_outlook_*.py`: 5 collection errors, each
  `ModuleNotFoundError: No module named 'thermocline.outlook'` (the package under test does
  not exist yet). `node --test tests/js/map-ui/outlook.test.mjs`: 8 tests, 8 fail (the
  module `static/js/map/outlook.js` does not exist). The test files compile
  (`python -m py_compile`).

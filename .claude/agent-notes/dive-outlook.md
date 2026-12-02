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

## Stream report

- Stream name: dive-outlook
- Branch: feat/dive-outlook
- Worktree: <repo>/.claude/worktrees/dive-outlook
- Base commit: 6fa83c9c2e948af3da7b7aa626c1b2ef02f57583
- Commits (oldest first):
  - 963486e test(outlook): RED checkpoint for the dive outlook, with the ADR 0050 draft
  - 9f73df9 feat(outlook): GREEN dive outlook per site with exposure from OSM water
  - 7abe612 fix(outlook): keep a literal "null" out of the outlook strip
  - e84a8ae refactor(outlook): split the exposure text and the source reading into helpers
  - (this commit) docs(outlook): ADR 0050 evidence and follow-ups, stream notes
- Objective: see the preflight above.

### Files changed

- New package `src/thermocline/outlook/`: `__init__.py` (init_app, config keys),
  `levels.py` (`LEVELS`, `THRESHOLDS`: the one authority for the numbers), `mvt.py`
  (vector-tile reader), `exposure.py` (grids, rays, relation, text, tile glue),
  `forecast.py` (WW3/GFS series over ERDDAP, Copernicus range reader, day windows, daily
  calls), `service.py` (stored exposure, yardstick, cache, assembly), `routes.py`.
- Shared files, small and self-contained:
  - `src/thermocline/schema.sql`: `site_exposure` appended at the end.
  - `src/thermocline/__init__.py`: `"thermocline.outlook"` appended to `FEATURES`.
  - `docs/api.md`: new last section "Dive outlook — owner `thermocline.outlook`".
  - `docs/adr/README.md`: row 0050 at the end (status `proposed`).
  - `src/thermocline/static/css/base.css`: one variable, `--extreme` (level 4 colour).
  - `src/thermocline/static/css/map.css`: strip rules appended at the end.
  - `src/thermocline/static/js/map/home.js`: one import, one element in the site panel.
- New `src/thermocline/static/js/map/outlook.js`; `docs/adr/0050-dive-outlook-per-site.md`.
- Tests: `tests/test_outlook_{levels,mvt,exposure,forecast,routes}.py`,
  `tests/js/map-ui/outlook.test.mjs`, fixtures `tests/fixtures/outlook/` (92 kB).

### Tests and checks run (final, on the last commit)

See "Final validation" below for the exact commands and results.

### Live check (2026-12-02, about 15:00 UTC)

Copy of Frank's log in the worktree's `instance/` (read-only `.backup`), Copernicus login
exported only into the server process, `scripts/serve.sh 8791`; stopped with
`scripts/stop.sh 8791`. Detail in ADR 0050 Evidence. Summary:

| Site | Exposure (live text, shortened) | Days (levels) |
|---|---|---|
| Karpata, Bonaire (Frank's, lee) | faces S–SW, land N/NE/E, trades offshore | 1 2 1 1 1 1 (2 = 0.51 kn current) |
| East-coast point, 12.22 N 68.195 W (temporary site in the copy) | faces N–SE, trades onshore | 3 3 3 3 3 3 |
| Sunset House, Grand Cayman | faces SW–NW, trades offshore | 1 1 1 1 1 1 |
| West End Wall, Roatán | faces S–NW, 30+ km | 2 1 2 2 1 2 |
| Molasses Reef, Key Largo | open 20+ km N to WSW | 1 2 3 2 2 2 |
| Lake Allure (quarry), Devil's Den (spring) | inland text, no days | none |

Same wind at both Bonaire points: 16–17 kn E, 1.3–1.6 m at 6–7 s from ENE/NE. Inland by
geometry (kind set to `other`): Lake Allure, Homestead Crater, Devil's Den all inland.
First answers 7.5–10.4 s; cached repeat < 0.01 s; unknown site 404. Headless Chrome on
`/?site=18` showed the strip; it caught the "null" bug fixed in 7abe612.

### Design decisions (Frank should see these)

- Levels 1–4 with Frank's labels verbatim; the worst factor sets the day.
- Starting thresholds (authority `THRESHOLDS` in `outlook/levels.py`; rationale in the ADR):
  wind onshore 12/18/25 kn, partly sheltered 15/22/30, offshore 20/28/35; waves onshore
  0.6/1.2/2.0 m, partial 1.0/2.0/3.0, from land 2.0/3.5/5.0, plus one level for a peak
  period of 11 s or more (from Sporty up); current 0.5/1.0/2.0 kn.
- Exposure from OpenFreeMap `ocean` polygons, computed server-side and stored per site:
  zoom 12 tiles within 6 km, zoom 8 to the 50 km cap, a ray every 10°, from the nearest sea
  within 2 km when the pin is on land, land narrower than 100 m ignored. How wind/waves meet
  the site: mean fetch within ±20° of their direction: ≥ 20 km onshore, < 3 km offshore.
- No new dependency: a small MVT decoder (`outlook/mvt.py`) instead of `mapbox-vector-tile`.
- Day window 08:00–17:00 nautical time; statistic = worst hour (level, then value).
- Horizon up to 6 days, only days every answering source covers; days 1–3 confident.
- API sends SI values plus unit-free notes; the browser writes the lines with units.js.
- Yardstick (largest logged wave height and current) adds a note only, never a level.
- Cache 3 h per site, 10 min when a source failed.

### Assumptions

- WW3 `Tdir` is the direction waves come from (its standard name says so).
- GFS 10 m wind at the nearest 0.5° cell stands for the site's wind.
- Frank's DB copy is representative; all his inland sites are kind `spring`/`quarry`.

### Known limitations

- The current cell can be across a narrow island (nearest model water cell).
- Great Lakes count as inland (OSM class `lake`).
- Nautical time is an hour off civil time in some places (Bonaire).
- `forecast.open_cmems_range` mirrors `particles.open_cmems` for a time range (the ocean
  package was out of scope); a later cleanup could share one reader.
- Antimeridian sites: tile x is kept unwrapped for geometry and wrapped for fetching, but no
  test covers a site across 180°.
- The DOM part of `outlook.js` (`outlookStrip`) has no unit test (as for the other DOM
  modules); it was checked in headless Chrome.

### Unresolved issues

- None blocking. ADR 0050 is `proposed`, to be finalised at merge.

### Recommended follow-up

- See ADR 0050 "Follow-ups" (trip grid, tides, thunderstorms, visibility, tuning,
  open-side current cell, large lakes, gusts).

### Final validation (run on 726dada, the tree this notes commit only adds text to)

- `THERMOCLINE_LIBDC=<repo>/vendor/libdc-install/lib/libdivecomputer.dylib uv run pytest -q`:
  835 passed (770 on the base + 65 new); `-m libdc`: 21 passed (the library loaded, not skipped)
- `uv run ruff check`: All checks passed!
- `uv run ruff format --check`: 45 files would be reformatted, 122 already formatted (the 45
  are the base commit's; all 13 changed Python files are formatted)
- `node --test tests/js/map-ui/*.test.mjs`: 162 tests, 162 pass, 0 fail (154 + 8 new)
- `node --test tests/js/logbook/*.test.js`: 56 tests, 56 pass, 0 fail
- Live check: see above and ADR 0050 Evidence.
- Every commit's staged diff passed the orchestrator's personal-identifier grep (count 0).

### Cleanup

- Server on 8791 stopped (`scripts/stop.sh 8791`; no listener left). Frank's 8787 untouched.
- The DB copy, the automatic backup the app made of it, and `server.log` deleted from the
  worktree's `instance/` (directory removed). Nothing under
  <repo>/instance was written.
- Worktree clean after the last commit.

## Final stream state: COMPLETED

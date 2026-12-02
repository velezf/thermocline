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

## Stream name
combined-dives

## Branch
`feat/combined-dives`

## Worktree
`<repo>/.claude/worktrees/combined-dives`

## Base commit
`6fa83c9c2e948af3da7b7aa626c1b2ef02f57583` (`main`)

## Final commits
- `29a2b3b` test(logbook): RED: ADR 0051 draft, failing API/page/JS tests, a `combine.js` stub so
  the node tests fail on behaviour rather than a missing module
- `1f267b3` feat(logbook): GREEN: schema, `/api/combinations`, logbook row, counts, hint, view
- `191aa73` refactor(logbook): `dive.js` draws its profile with the shared `profilechart.js`
- `874d0c2` fix(logbook): hint rows inside a course keep the course rule; the combined view's
  conditions note (found in the manual check; tests first, RED confirmed by stashing the fix)
- docs commit: `docs/api.md` rows, ADR 0051 evidence, this notes file (last)

The run was interrupted once by a usage limit after the GREEN files were written but not
committed; on resuming, the worktree, branch, HEAD (`29a2b3b`) and status were re-verified and
matched the orchestrator's description.

## Objective
See the preflight report above.

## Files changed
- `src/thermocline/schema.sql`: `combination`, `combination_dive` (`dive_id` key, `ON DELETE
  CASCADE` to `dive`), index, trigger `combination_needs_two_parts`; placed right after the
  `course_dive` block.
- `src/thermocline/logbook/combinations.py` (new): `COMBINE_GAP_S`, `union_s`, `gaps_s`,
  `summary`, `combine_problem`, `Combined`, `entries`, queries, the `/api/combinations` blueprint.
- `src/thermocline/logbook/__init__.py`: registers it; docstring names the tables it writes.
- `src/thermocline/logbook/pages.py`: the logbook list uses entries (one row per combination)
  and `combine_hints`; trips, trip, courses, course pages count entries; sites page counts a
  combination once; the dive sheet gets `combined`; new `/combinations/<id>` page.
- Templates: new `_combined.html` (logbook row, hint row, card macros) and `combination.html`
  (the view); small edits to `logbook.html` (import, Combine button and status, deepest link,
  an if/else around the existing row, the hint), `trip.html` and `course.html` (card loop),
  `dive.html` (one "Part of a combined dive" line in the header).
- JS: `combine.js` (pure helpers, tested), `combination.js` (view: charts and Split),
  `profilechart.js` (chart moved out of `dive.js`), `logbook.js` (rows carry dive ids and an
  href, selection expands to parts, Combine, hints, row counts in the trip/course choices).
- `static/css/logbook.css`: a "combined dives" block at the end.
- Docs: `docs/adr/0051-combined-dives-group-the-logs-of-one-dive.md` (proposed) + index row;
  two rows at the end of the logbook section of `docs/api.md`.
- Tests: `tests/test_logbook_combined_api.py` (32), `tests/test_logbook_combined_pages.py`
  (26), `tests/js/logbook/combine.test.js` (6).

## Tests and checks run (final, from the worktree root)
- `THERMOCLINE_LIBDC=<repo>/vendor/libdc-install/lib/libdivecomputer.dylib uv run pytest -q`
  → 828 passed, 0 skipped, rc 0 (base: 770)
- `uv run ruff check` → All checks passed, rc 0
- `uv run ruff format --check` → 45 files would be reformatted (the same pre-existing count as
  the base; of the changed Python files only `logbook/pages.py` is flagged, and it was flagged
  at the base too; new files are formatted)
- `node --test tests/js/map-ui/*.test.mjs` → 154 pass, 0 fail
- `node --test tests/js/logbook/*.test.js` → 62 pass, 0 fail (base: 56)
- RED evidence: 50 of 56 new Python tests failed with 404 on the missing routes or a missing
  hint/button; the 6 that passed before GREEN are guards that cannot fail without the feature
  (unknown-id 404s, which a missing route also gives; "no hint" negatives; single rows
  unchanged). All 6 JS tests failed on assertions against the stub.

## Manual check (headless Chrome over CDP, copy of Frank's log, port 8792)
Copy made with `sqlite3 -readonly … ".backup …/combined-dives/instance/thermocline.sqlite3"`;
script in the session scratchpad (not committed). Run twice, the second time after the fixes:
- `/logbook`: 78 rows, seven "Combine?" hints (No. 3–4, 4–5, 29–30, 30–31, 31–32, 51–52,
  63–64; 1–8 min apart). Filtering "La Mesa" hid all seven, clearing showed them again.
- Hint No. 51 + No. 52 clicked (confirm stubbed to yes): reload showed 77 rows and one row
  "51 + 52 · Sat 18 Apr 2026 18:32 · Sunset House - House Reef · 29 ft · 43 min · 79 °F".
- Batch bar: picked No. 63 and No. 64 ("2 dives selected", Combine enabled), Combine: 76 rows,
  a "63 + 64" row (41 ft, 42 min). Trip header "Blue Planet - Grand Cayman" went from 21 to 19
  dives; the DSMB course run read "2 of 3 dives".
- Batch Combine of No. 29 and No. 32 was refused in the bar's status: "Not combined: No. 32
  starts 53 min after the dive before it ends; the logs of one dive are less than 10 min
  apart. (409)".
- `/combinations/2`: header "No. 63 + 64", "One dive · 2 logs", trip and course links;
  boxes 41 ft, 42 min, 80–81 °F, 2 logs; two sessions, each "Shearwater Peregrine" with its
  serial, start (15:18, 15:54), duration (31, 11 min), depth (41, 24 ft) and its own SVG
  profile; "6 min at the surface" between them.
- `/dives/62` (No. 63): "Part of a combined dive: No. 63 + 64" linking `/combinations/2`, and
  its profile still drawn (the refactored `dive.js`).
- Split on both views returned to `/logbook`: 78 rows, the seven hints back; the copy held 0
  combinations and 78 dives. Console: only the existing `favicon.ico` 404 and the expected 409.
- Frank's real database was never opened for writing; it has no `combination` tables. The
  server was stopped (`scripts/stop.sh 8792`), the worktree's `instance/` (copy, backups, log)
  deleted.

## Design decisions (all in ADR 0051)
- Tables `combination` (id, created_at) and `combination_dive` (dive_id key → a dive is in at
  most one; `ON DELETE CASCADE` like `course_dive`, so manual entry's `DELETE /api/dives/<id>`
  is not refused by this table).
- A combination left with fewer than two parts dissolves (trigger in `schema.sql`), whichever
  package deleted the dive; tested with a plain `DELETE FROM dive` (two parts → gone; three →
  two remain).
- Validity rule (`combine_problem`): at least two distinct existing dives (400); none already
  combined (409 `combined`); in start order each log starts less than `COMBINE_GAP_S` = 600 s
  after the latest end of the logs before it, overlap allowed (409 `gap`); no same-day rule,
  so a night dive may cross midnight. Gap is checked before site/trip/course so two unrelated
  dives are told they are not one dive rather than told to fix their site.
- Mixed site, trip or course: refused with 409 (`site`, `trip`, `course`), "none" counts as a
  value (two unplaced logs combine; a placed and an unplaced one do not). Following the first
  part was rejected: it would show a log under a group it is not in, and fixing that would
  mean writing the parts.
- One threshold for the API and the hint, so a hint never offers what the API refuses. The
  alternative (a looser API rule) is recorded in the ADR.
- Counts: once on the logbook totals (dives; bottom time = union; deepest links the
  combination), trip and course headers, `/trips`, `/trips/<id>` (count, time underwater, one
  card), `/courses`, `/courses/<id>`, `/sites` (site, area, country), and the Add to trip /
  Add to course choices (rows on the page). Membership JSON (`trip-data`, `course-data`) stays
  per dive, since PATCH writes membership dive by dive.
- Row values: first start; union time; deepest; coldest; every part's tags; the first part's
  rating that has one; filter text from every part. Selecting a combined row selects every
  part, so batch Change site / Edit details / Add to trip / Add to course keep parts together.
- Conditions stay per part; the view links to the first log's sheet (`#conditions`) instead
  of copying the conditions markup out of `dive.html` (a shared file).
- Subsurface export unchanged; a test shows both parts export.

## Assumptions
- "At the same site" in the hint includes two unplaced logs (the same rule as the API).
- A kind ("split" vs "two computers") is derived, not stored: "N logs", plus "from K
  computers" when K > 1 distinct vendor/model/serial.

## Known limitations
- Parts can still be moved apart by pages outside the logbook list (trip/course pickers,
  Change site on one part's sheet). The combined view then shows a note naming the rule they
  fail; the list places the combination by its first part.
- Counts owned by other packages still count stored dives: the Data page totals
  (`thermocline.backup`, describes the database file) and the map's `dive_count`
  (`GET /api/sites.geojson`, `thermocline.api`).
- Trip and course membership pickers list each part on its own line.
- To add a log to a combination: split, then combine again (no PATCH).

## Merge notes for the orchestrator
- Shared files touched, each in small hunks: `logbook.html` (import line under the macros
  import; Combine button + status after "Add to course" in the batch bar; deepest link; an
  `{% if d.parts %}…{% else %}` / `{% endif %}` pair around the existing row plus a hint
  line), `dive.html` (one line after the course span in `.sheet-when`), `pages.py` (import,
  `combined` in `dive_sheet`, the logbook/trips/courses/sites functions, a new section before
  "sites by area"), `schema.sql` (after `course_dive`), `docs/api.md` (two rows appended to the
  logbook section), `docs/adr/README.md` (row 0051 appended after 0049).
- `static/js/logbook/dive.js`: commit `191aa73` replaces its chart code with an import of
  `profilechart.js`. If manual entry also edited the chart part of `dive.js`, that commit is
  the one to resolve (or drop: `profilechart.js` stands alone and the view does not need it).
- ADR 0051 is `proposed`; finalise at merge.

## Unresolved issues
None blocking.

## Recommended follow-up
- Move the sheet's conditions block into a shared partial after integration, then show the
  first log's conditions on the combined view.
- Decide whether the map's `dive_count` and the Data page's totals should count a combination
  once (other packages).
- Optionally mark combined parts in the trip/course membership pickers.

## Final stream state
COMPLETED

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

## Stream name
manual-dive-entry

## Branch
`feat/manual-dive-entry`

## Worktree
`<repo>/.claude/worktrees/manual-dive-entry`

## Base commit
`6fa83c9c2e948af3da7b7aa626c1b2ef02f57583`

## Final commit(s)
- `b81f5a3` test(api): RED for dives entered by hand, with the ADR 0052 draft
- `d4519fe` feat(api): add a dive by hand; core fields edit and delete only on manual dives
- `b0f140d` refactor(api): one validator for patch and batch edit; tool row clears the title
- docs commit (ADR 0052 accepted, its index row, `docs/api.md`, these notes): last on the
  branch; its SHA is in the final report.

The run paused once on a usage limit after `d4519fe`. On resuming, the worktree was
re-verified: right branch, HEAD `d4519fe`, clean, server pid 82092 still on 8793 from this
worktree.

## Objective
See the preflight. Contract: `docs/api.md` ("Dives, sites, settings": `POST /api/dives`,
`PATCH` and `DELETE /api/dives/<id>`, `Dive.manual`; "Logbook ...": `GET /dives/new`).
Decision: `docs/adr/0052-dives-entered-by-hand.md`.

## Files changed
- `src/thermocline/api/dives.py`:
  - `POST /api/dives` and `DELETE /api/dives/<id>`.
  - `PATCH` takes the core fields on manual dives only.
  - Helpers: `MANUAL_PREFIX`, `is_manual`, `CORE_FIELDS`, `DIVE_MODES` (taken from
    `libdc.DIVEMODES`), `_columns` (one validator for POST, PATCH and batch edit),
    `_core_value`, `_check_ranges`.
  - `Dive` JSON gains `manual`.
- `src/thermocline/logbook/pages.py`:
  - One import line.
  - At the end of the file: `GET /dives/new`, the template test `manual`
    (`{% if dive is manual %}`) and the template global `dive_modes()`.
  - `dive_sheet` and `logbook()` are untouched.
- `src/thermocline/templates/logbook/dive.html`, two lines: the Computer row says "Entered by
  hand" for a manual dive, and one `{% include "logbook/_manual_dive.html" %}` under the title.
- `src/thermocline/templates/logbook/logbook.html`: one line, the "Add dive" link in the header.
- New templates:
  - `logbook/dive_new.html`: the page.
  - `logbook/_dive_fields.html`: the core-fields macro, shared by the page and the sheet's
    edit form.
  - `logbook/_manual_dive.html`: Edit dive, Delete dive, an in-page confirmation, the edit form
    and its script tag.
- New JS:
  - `static/js/logbook/divefields.js` (pure): form strings in display units to SI and back;
    `changes()` so a PATCH sends only what changed.
  - `static/js/logbook/diveform.js` (page glue): the new-dive form, and edit and delete on the
    sheet.
  - `dive.js` is unchanged.
- `src/thermocline/static/css/logbook.css`: one appended block (the form grid, the tool row,
  the header button).
- Tests (all new files): `tests/test_api_dives_manual.py` (87),
  `tests/test_logbook_manual_dives.py` (6), `tests/js/logbook/divefields.test.js` (10).
- Docs:
  - `docs/api.md`: the `GET /api/dives/<id>` row (`manual`), new `POST /api/dives` and
    `DELETE` rows, the `PATCH` row, and one logbook row for `/dives/new`.
  - `docs/adr/0052-dives-entered-by-hand.md`, plus its index row at the end of
    `docs/adr/README.md`.
- Not touched: `schema.sql`, ocean, importers, web, `static/js/map/`, export, `docs/RESUME.md`.

## Tests and checks run
Final run, on the code as committed in `b0f140d` (the docs commit changes only Markdown):
- `cd <repo>/.claude/worktrees/manual-dive-entry && THERMOCLINE_LIBDC=<repo>/vendor/libdc-install/lib/libdivecomputer.dylib uv run pytest -q`
  → rc 0, **863 passed**, 0 skipped (770 base + 93 new).
- `uv run ruff check` → rc 0, "All checks passed!"
- `uv run ruff format --check`:
  - rc 1, "45 files would be reformatted, 111 files already formatted".
  - The 45 are the same files as at base, compared by name against a `git archive 6fa83c9`
    tree.
  - The formatted count went from 107 to 111: the 2 new test files, and 2 new Markdown
    files. Ruff 0.17.6 also checks `.md` files.
  - The new Python files are formatted. `api/dives.py` and `logbook/pages.py` were already
    among the 45 at base.
- `node --test tests/js/map-ui/*.test.mjs` → rc 0, 154 pass.
- `node --test tests/js/logbook/*.test.js` → rc 0, 66 pass (56 base + 10 new).

RED (`b81f5a3`):
- **Python:** 91 of the 92 new tests failed for the missing behaviour:
  - 405 on `POST /api/dives` and `DELETE`.
  - 404 on `/dives/new`.
  - No `manual` key.
  - The "unknown field(s)" wording without "computer".
  - No Add dive link.
- **The one that passed:** `test_a_computer_dive_sheet_keeps_its_computer`. It guards the
  computer dive's sheet, which already behaved that way.
- **Behaviour that already existed:** re-import, the Subsurface export and conditions capture
  already handled a manual dive. Their tests failed at RED only because they create the dive
  through `POST`. They are regression guards.
- **JS:** all 10 failed on the stub's "not implemented"; the stub kept the import from failing.

The delete guard test (`test_delete_is_refused_while_a_row_without_cascade_refers_to_the_dive`)
was added during GREEN. It failed with `sqlite3.IntegrityError: FOREIGN KEY constraint failed`
once the guard was removed from the code, and passed with the guard back.

## Results

**Manual check.** Headless Chrome over CDP, with scripts in the session scratchpad (not
committed). The app ran on port 8793 from this worktree, on a read-only `.backup` copy of
Frank's log: 78 dives, 39 sites, units imperial by default. Frank's 8787 server was not
touched.

1. **Logbook header:** "Add dive" links to `/dives/new`. The form's unit labels read ft, ft,
   °F, °F, psi, psi, lb, ft. The site picker had 40 options: "No site yet: place it from the
   Inbox" and the 39 sites, grouped "Area · Country".
2. **Adding a dive.** I typed: 2019-07-04 09:15, 45 min, 60 ft max, 35 ft avg, 80/82 °F, OC,
   O₂ 32, no site, a title, buddy Sam, 4 stars, AL80, 3000→700 psi, 10 lb, vis 50 ft, two
   tags, Markdown journal.
   - Saving went to `/dives/79`.
   - Stored: `start_local` 2019-07-04T09:15:00, max 18.288 m, avg 10.668 m, 26.667/27.778 °C,
     206.84/48.26 bar, 4.536 kg, vis 15.24 m, gases `[{"o2": 0.32, "he": 0.0}]`.
   - Provenance: fingerprint `manual:<uuid4>`, computer and import source null.
3. **Its sheet:**
   - "Entered by hand" under Computer, "No. —", "Unplaced dive".
   - The boxes: 60 ft, 35 ft, 45 min, 80–82 °F, vis 50 ft.
   - EAN32 OC, 3000 psi → 700 psi (used 2300 psi), 10 lb.
   - The journal rendered, and the "Edit dive" and "Delete dive" buttons showed.
   - "No profile samples for this dive."
4. **Logbook and Inbox:**
   - The row was the last of 79, being the oldest dive.
   - The row read "— | Thu 4 Jul 2019 09:15 | needs a site | tags | 60 ft | 45 min | 80 °F |
     ★★★★☆".
   - `GET /api/dives/inbox` listed it.
5. **Edit dive:**
   - The form was prefilled in imperial (60, 35, 80, 82, 09:15, OC, 32).
   - I changed it to 65 ft, 10:00 and No. 80. It stored 19.812 m, 10:00:00 and 80. The
     untouched avg, temperature and gas were byte-identical to before (only changed fields are
     sent), and the sheet showed 65 ft, 10:00 and No. 80.
   - An average of 90 ft showed "Not saved: avg_depth_m cannot be deeper than max_depth_m (400)"
     and saved nothing.
6. **Delete dive:** it asked in the page first, then returned to `/logbook`. `GET` gave 404
   and the count was back to 78.
7. **A dive placed at a site:** Devils Grotto / Eden Rock, 2026-04-20 13:30. Its sheet named the
   site and offered "Capture ocean conditions" (not clicked: it would have called ERDDAP). It
   sat between No. 57 and No. 58 with a surface interval of 2:16, and was not in the Inbox.
   Deleting it kept the site.
8. **A computer dive:** its sheet named its Shearwater, with no Edit or Delete. Its `DELETE`
   was a 409 with the "next import would bring it back" message.
9. **Errors:** no JS exceptions. The only console log lines were the favicon 404, which every
   page has, and the 400 of the deliberate bad edit.

The first pass found two bugs in the check script, not in the app: CSS upper-cases "needs a
site" in `innerText`, and the oldest row has no older neighbour. It also left test dive 79 on
the copy, which I deleted through the API before rerunning. The screenshots showed the
Edit/Delete row pulled up into the title (a -8px margin). Fixed in `b0f140d` and re-checked by
eye.

**Database and cleanup:**
- The copy's foreign keys: `sample`, `raw_log`, `conditions_snapshot`, `course_dive` and
  `photo` are all `ON DELETE CASCADE` onto `dive`.
- The copy's `instance/` also held an automatic daily backup of the copy, made while the app
  served. The whole worktree `instance/` was deleted at the end.
- `scripts/stop.sh 8793` stopped pid 82092. Port 8787 (pid 68136, Frank's) was untouched.

## Design decisions
(ADR 0052 has the alternatives.)
- **Identity:** `fingerprint` = `manual:<uuid4>`. Being manual is decided only by that prefix
  (`MANUAL_PREFIX`, `is_manual` in `api/dives.py`), not by `import_source_id IS NULL`, which is
  `ON DELETE SET NULL`. There is no schema change.
- **The editable-field rule:**
  - Core fields: `start_local, duration_s, max_depth_m, avg_depth_m, min_temp_c, max_temp_c,
    dive_mode, gases, dive_number`.
  - `PATCH` takes them only on a manual dive, under the same rules as `POST`. Range checks run
    against the stored values (average ≤ max, low ≤ high temperature).
  - On a computer dive they stay a **400**, as before, now reading "<fields>: recorded by the
    dive computer; only a dive entered by hand can change it/them". 400 rather than 409 keeps
    the existing test and status.
  - Changing a manual dive's `start_local` deletes its conditions snapshot (the ADR 0021 rule,
    for time instead of place).
- **Delete:**
  - Manual only (204). A computer dive gets a 409, since the next import would bring it back.
  - What goes with it follows `schema.sql`'s cascades: samples, raw log, conditions snapshot,
    course membership and photo rows.
  - Its site, trip and course stay, even with no dives left.
  - If a later table refers to `dive(id)` without a cascade, the `IntegrityError` becomes a 409
    and nothing is deleted.
- **Numbering:** the number is optional and never auto-filled. The logbook orders by
  `start_local`, as for every dive. A numberless dive shows "—" in the No. column, "No. —" on
  its sheet, and in the sheet's previous/next links. Auto max+1 would be wrong for back-filled
  dives; a number fitted to the date would repeat or renumber computer-owned numbers.
- **Validation:**
  - `start_local` must be `YYYY-MM-DDTHH:MM[:SS]` (a space allowed for the T) with no offset,
    and is stored with seconds, as imported dives are.
  - `duration_s` is whole seconds above 0, and `max_depth_m` is above 0.
  - Temperatures may be negative. `dive_mode` must be one of `libdc.DIVEMODES` or null.
  - `gases` are fractions: o2 in (0, 1], he in [0, 1), o2 + he ≤ 1, no other keys.
  - `dive_number` is above 0 or null.
  - Unknown fields are a 400, including `fingerprint` and `computer_*`.
- **UI:**
  - Editing on the sheet is one "Edit dive" form, the same macro as `/dives/new`, which sends
    only the changed fields and reloads. I chose it over click-to-edit for each core field,
    which would need new edit kinds in `dive.js`, a file another stream also changes.
  - Delete asks in the page, not with `confirm()`.
  - The form takes one gas mix (the API takes a list). Trip is not on the form: use the
    logbook's "Add to trip".
  - Mode defaults to "not recorded" and the gas to blank, so nothing is invented.

## Assumptions
- The `manual:` prefix can never be a Shearwater serial: serials are numeric (ADR 0001), and
  test fixtures use `test:`.
- A manual dive with no site behaves like any unplaced dive (Inbox, `/inbox?dive=`); nothing
  in the picker depends on `source_site`/`source_location` being set.
- Conditions capture needs only the site and `start_local` (`ocean/store.py` `dive_place`,
  `capture`); confirmed by test with recorded fixtures, not live.

## Known limitations
- No duplicate detection: a dive typed in by hand that the computer did record shows twice
  after the next import; delete the manual copy.
- A manual dive has no profile.
- The Subsurface export writes a manual dive with an empty `<divecomputer>` and no model. The
  test shows it parses. Subsurface may call its own manual dives "manually added dive"; I did
  not check that or write it.
- SQLite reuses the highest dive id once that dive is deleted. Seen on the copy: dive 79 was
  deleted, and the next dive added got 79. A saved link to the deleted dive's sheet then opens
  the new one.
- The new-dive form has no tag suggestions; tags are typed, comma-separated.
- The form's temperature boxes use `inputmode="decimal"`, whose iOS keypad has no minus sign.
  That only matters for metric water below 0 °C.

## Unresolved issues
- Integration with `feat/combined-dives`:
  - If it adds a table referring to `dive(id)`, it should say `ON DELETE CASCADE`. Otherwise
    deleting a manual dive in a combined group is refused with a 409 (tested with a stand-in
    table).
  - Its sheet panel and list-row changes will meet my edits in `dive.html` (2 lines),
    `logbook.html` (1 line) and the tail of `pages.py`. These are expected textual conflicts at
    most.
- `docs/api.md` and the `docs/adr/README.md` index: the other streams add rows there too.

## Recommended follow-up
- Decide whether the Subsurface export should mark manual dives (e.g. `model="manually added
  dive"`) after checking what Subsurface writes.
- Optional duplicate warning on `/dives/new` when a dive exists within an hour of the start
  time.
- Optional trip picker on `/dives/new`.

## Final stream state
**COMPLETED.**
- Every required validation passed, as listed above (the format check exits 1 on the same 45
  pre-existing files).
- The manual check was done on a read-only copy.
- Everything is committed on `feat/manual-dive-entry`, and the worktree is clean.
- The server on 8793 is stopped, and the database copy (the worktree's `instance/`) is deleted.
- Nothing merged, pushed or tagged; main and the other branches untouched.

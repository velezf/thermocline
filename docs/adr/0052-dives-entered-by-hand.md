# 0052: A dive entered by hand has its own identity; only such a dive edits its core fields or deletes

Status: accepted, 2026-12-02

## Decision

- **Adding a dive.** `POST /api/dives` creates a dive from a form, for dives the Shearwater
  did not record: an old paper logbook, a rental computer, a computer that died mid-trip.
  `start_local`, `duration_s` and `max_depth_m` are required; the rest is optional (site,
  average depth, temperatures, mode, gases, dive number and every field `PATCH` already
  accepts). The contract is in `docs/api.md`; storage units are those of `schema.sql`.
  - It is validated like `PATCH`: a 400 with a clear error, and nothing is written.
  - `start_local` is a local date and time with no UTC offset, as the column says. It is
    stored as `YYYY-MM-DDTHH:MM:SS`, the form imported dives use.
- **Its identity.** A manual dive's `fingerprint` (`NOT NULL UNIQUE`) is `manual:<uuid4>`;
  `computer_*` and `import_source_id` are null. Whether a dive is manual is decided only by
  that prefix (`MANUAL_PREFIX` in `api/dives.py`). The `Dive` JSON carries `manual`.
- **Core fields.** These are `start_local`, `duration_s`, `max_depth_m`, `avg_depth_m`,
  `min_temp_c`, `max_temp_c`, `dive_mode`, `gases` and `dive_number`.
  - On a manual dive `PATCH` accepts them, under the same rules as the create.
  - On a computer dive `PATCH` keeps refusing them (400), and the error says why: the dive
    computer recorded them.
  - Changing a manual dive's `start_local` deletes its conditions snapshot, which described
    the old day and hour (the rule ADR 0021 applies to a new place).
- **Deleting.** `DELETE /api/dives/<id>` deletes a manual dive (204).
  - A computer dive gets a 409: the next import of the same export would bring it back
    (ADR 0005), so the delete would not last.
  - What goes with it follows `schema.sql`'s `ON DELETE CASCADE`: its samples, raw log,
    conditions snapshot, course membership and photo rows.
  - Its site, trip and course stay, even if left with no dives, as when dives leave a trip or
    a course through their APIs.
  - A row in a table that refers to `dive(id)` without a cascade makes the delete a 409, and
    nothing is deleted (the foreign key holds).
- **Dive numbers.** The number is optional and never filled in for you. The logbook orders
  every dive by `start_local`, as before, so a manual dive without a number sits at its date.
  It shows "—" in the No. column and on its sheet, as any numberless dive already did.
- **The page.** `/dives/new` (owned by `thermocline.logbook`) is the form; the logbook header
  has an "Add dive" button. Quantities are typed in display units and converted to SI through
  `static/js/units.js` (`static/js/logbook/divefields.js`). After saving, the browser goes to
  the new dive's sheet.
  - The form takes one gas (O₂ and He percentages); the API takes a list.
  - Trips stay with the logbook's "Add to trip"; the API takes `trip_id`.
  - The site is picked from existing sites, or left blank. A blank site sends the dive to the
    Inbox for placing, like any dive without a site.
- **The sheet.** A manual dive's sheet says "Entered by hand" where a computer dive names its
  computer.
  - "Edit dive" opens a form with its core fields, the same fields as `/dives/new`. It sends
    only the fields that changed, with `PATCH`, and reloads the sheet. A field left alone keeps
    its stored precision.
  - "Delete dive" asks first, deletes, then returns to the logbook.
- **Elsewhere.**
  - Re-importing never touches a manual dive: the importer matches by fingerprint alone, and
    `manual:` never equals `<serial>:<hex>`.
  - The Subsurface export writes a dive without a computer or samples, and marks it the way
    Subsurface marks its own manual dives: `<divecomputer model="manually added dive">`
    (`manual_dc_name` in Subsurface's `core/divecomputer.cpp`, read 2026-12-02;
    `SUBSURFACE_MANUAL_MODEL` in `export/subsurface.py`). Frank, 2026-12-02: "yes mark them".
  - Conditions capture needs only the site and the time, so it works for a placed manual dive.

## Alternatives

- **Identity:**
  - A `dive.source` column: a `schema.sql` change, for what the fingerprint already says.
  - `import_source_id IS NULL`: that column is `ON DELETE SET NULL`, so an imported dive whose
    import record went away would look manual.
  - A fake "manual" `import_source` row: it would show as an import that added dives.
- **Core fields editable on every dive:** a hand-typed depth would disagree with the dive's
  profile and with the computer's record, which ADR 0005 keeps as the source.
- **Dive numbers:**
  - Next number after the highest: wrong for a back-filled dive. A 2019 paper-log dive would
    get a number higher than the 2025 dives the computer numbered.
  - A number that fits its date: it would repeat a computer dive's number, or renumber dives
    whose numbers the computer owns.
- **Editing on the sheet:**
  - Click-to-edit for each core field, like the logbook fields: new edit kinds in `dive.js`
    (minutes, temperature, date and time, gas, mode) in a file another stream also changes.
  - A separate `/dives/<id>/edit` page: a second route, when the sheet is already the
    dive's page.

## Evidence

- Frank, 2026-12-02: "there should be a function to manually add a dive", then "move on it".
- Tests:
  - `tests/test_api_dives_manual.py`: create (minimal, every field, start normalised, distinct
    fingerprints, Inbox, 44 refused bodies, missing fields named), core `PATCH` on a manual dive
    (set, clear, refused values checked against stored ones), core fields refused on a computer
    dive (each field), snapshot dropped on a new start only, delete and what goes with it, 409s,
    404. Also re-import (`libdc`), the Subsurface export and conditions capture with a manual dive.
  - `tests/test_logbook_manual_dives.py`: the form, the logbook's "Add dive", a manual dive's
    sheet against a computer dive's, and a numberless manual dive at its date.
  - `tests/js/logbook/divefields.test.js`: imperial and metric to SI, blanks, temperatures below
    zero, errors naming the field, the edit form's round trip, and only changed fields.
- Headless Chrome on a copy of Frank's log (78 dives, 39 sites), port 8793, imperial:
  - Added a dive through `/dives/new` (60 ft, 35 ft, 45 min, 80–82 °F, EAN32, 3000→700 psi,
    10 lb, 50 ft). It stored 18.288 m, 26.67–27.78 °C and 206.84→48.26 bar, with a `manual:`
    fingerprint.
  - Its sheet showed "Entered by hand" and "No. —". On the logbook it sat at its date, the
    oldest row, with "—" and "needs a site", and it was in the Inbox.
  - Edit dive changed it to 65 ft, 10:00 and No. 80, and left the untouched values exactly as
    stored. An average deeper than the max showed the API's error and saved nothing.
  - Delete dive asked first, then returned to the logbook with 78 dives.
  - A dive placed at a site sat between Nos. 57 and 58 with its surface interval, and offered
    the conditions capture. Deleting it kept the site.
  - A computer dive's sheet had no controls, and its `DELETE` was a 409.
  - Notes: `.claude/agent-notes/manual-dive-entry.md`.

## Consequences

- Nothing detects a dive added by hand that the computer did record. After the next import it
  shows twice; delete the manual copy.
- A manual dive has no profile ("No profile samples for this dive.").
- SQLite reuses the highest dive id after that dive is deleted. A link to a deleted dive's
  sheet can then open the next dive added.
- A table added later that refers to `dive(id)` should say `ON DELETE CASCADE`, or deleting a
  manual dive it refers to is refused.

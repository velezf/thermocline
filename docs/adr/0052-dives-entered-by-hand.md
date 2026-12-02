# 0052: A dive entered by hand has its own identity; only such a dive edits its core fields or deletes

Status: proposed, 2026-12-02 (draft, written before the code)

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
- **Dive numbers.** The number is optional and never filled in for you. The logbook orders
  every dive by `start_local`, as before, so a manual dive without a number sits at its date.
  It shows "—" in the No. column and on its sheet, as any numberless dive already did.
- **The page.** `/dives/new` (owned by `thermocline.logbook`) is the form; the logbook header
  has an "Add dive" button. Quantities are typed in display units and converted to SI through
  `static/js/units.js`. After saving, the browser goes to the new dive's sheet.
  - The site is picked from existing sites, or left blank. A blank site sends the dive to the
    Inbox for placing, like any dive without a site.
- **The sheet.** A manual dive's sheet says "Entered by hand" where a computer dive names its
  computer.
  - "Edit dive" opens a form with its core fields, the same fields as `/dives/new`. It saves
    with `PATCH` and reloads the sheet.
  - "Delete dive" asks first, deletes, then returns to the logbook.
- **Elsewhere.**
  - Re-importing never touches a manual dive: the importer matches by fingerprint alone, and
    `manual:` never equals `<serial>:<hex>`.
  - The Subsurface export writes a dive without a computer or samples.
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
- Tests: to be listed when the code lands.

## Consequences

- Nothing detects a dive added by hand that the computer did record. After the next import it
  shows twice; delete the manual copy.
- A manual dive has no profile ("No profile samples for this dive.").

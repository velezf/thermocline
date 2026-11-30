# 0029: Batch edit sets only what was filled in, adds tags, and changes all listed dives or none

Status: accepted, 2026-11-30

## Decision

- The logbook list selects dives (checkboxes, shift-click for a range, select-all over the
  rows the filter shows). A bar then offers **Change site**, which opens the picker on
  exactly those dives (`/inbox?dives=`), and **Edit details**.
- Edit details sends `POST /api/dives/edit-bulk` (`bulk_edit_dives` in
  `src/thermocline/api/dives.py`; contract in `docs/api.md`):
  - only fields that repeat across a day or trip: buddy, divemaster, suit, tank, entry,
    weight (`BULK_FIELDS`), validated like a single-dive `PATCH`;
  - a blank field is not sent, so each dive keeps its own value (`batchChanges` in
    `static/js/logbook/list.js`);
  - tags are added to each dive's tags (`add_tags`, merged case-insensitively, first
    spelling kept), never replaced;
  - one transaction: an unknown dive id rejects the whole request with its id in `missing`.
- Rows hidden by the filter are dropped from the selection, so nothing unseen is edited.

## Alternatives

- Fields pre-filled with a shared value, or "mixed": shows what differs, but blank-means-keep
  is simpler to read and cannot wipe a field by accident.
- Replacing tags: one batch edit would erase per-dive tags such as "night" or "macro".
- Batch editing the journal, rating, visibility, pressures or trip: per-dive by nature;
  trips already set membership as a whole (ADR 0020).
- One `PATCH` per dive from the browser: a failure part-way leaves some dives changed.

## Evidence

- Frank, 2026-11-30: after moving one of the 18 May 2024 dives, there was no way to update
  the rest together, and "no batch edit capability".
- Tests: `test_bulk_edit_*` in `tests/test_api_dives.py`; `batchChanges`, `rangeSelect`,
  `batchSiteHref` in `tests/js/logbook/list.test.js`; the page in
  `tests/test_logbook_pages.py`. Headless Chrome on a database copy: shift-click selected
  the five Molasses dives, Edit details saved buddy, suit, 20 lb (9.07 kg) and two tags to
  those five; dive #6 kept its existing "boat" tag; dive #1 was untouched.

## Consequences

- To clear a field on several dives, edit each dive (blank means keep).

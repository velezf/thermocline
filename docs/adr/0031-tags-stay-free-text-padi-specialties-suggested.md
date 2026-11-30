# 0031: Tags stay free text; your tags and PADI's specialty dives are offered as chips

Status: accepted, 2026-11-30

## Decision

- `dive.tags` stays comma-separated free text, so tags like "issue" or "quarry" need no setup.
- Where tags are entered (the sheet's tag picker and the batch form's "Add tags"), chips offer
  your own tags, most used first (`tag_counts` in `src/thermocline/logbook/sheet.py`, embedded as
  `#tag-data`), then PADI's specialty dives (`SPECIALTIES` in `static/js/logbook/padi.js`: short
  tags such as Deep, Navigation, Night, Drift, Wreck, each with its PADI course). Your spelling
  wins over a specialty's; tags already on the dive are not offered (`tagSuggestions` in
  `static/js/logbook/tags.js`).
- The logbook list shows each dive's tags; clicking one filters to dives with exactly that tag.

## Alternatives

- A fixed tag vocabulary: would refuse "issue" and every personal tag.
- A tag table with per-tag colours or kinds: more schema for no current need; a specialty is
  recognised by name.
- Matching the tag filter as a word in the search text: "Night" would match a buddy named
  Knight; the tag filter matches whole tags.

## Evidence

- Frank, 2026-11-30: tag dives "with the PADI specialities, and maybe custom others like Night,
  or Drift, of issue". PADI's specialty catalogue and Advanced Open Water requirements (Deep and
  Navigation required, three electives), checked on padi.com 2026-11-30.
- Tests: `tests/js/logbook/tags.test.js`; `test_tag_counts_*` in `tests/test_logbook_sheet.py`;
  `test_logbook_rows_show_tags_as_filter_chips`, `test_logbook_and_sheet_embed_your_tags_by_use`
  in `tests/test_logbook_pages.py`. Headless Chrome on a copy: Navigation and a new "issue" tag
  added from the picker and saved; the "boat" chip filtered the list to 1 of 78.

## Consequences

- The PADI list is a snapshot; PADI renames or adds specialties now and then. It only feeds
  suggestions, so a stale entry costs nothing stored.

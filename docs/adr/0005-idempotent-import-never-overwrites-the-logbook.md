# 0005: Re-import is idempotent and never touches what Frank wrote

Status: accepted, 2026-11-29

## Decision

Building on the identity in ADR 0001 (`dive.fingerprint` = `<serial>:<fingerprint>`):

- A dive whose identity is already stored is never re-parsed or updated. The only change
  a newer export can make to it is filling `source_location` / `source_site` when they
  are empty (suggestion text for site placement, never logbook fields). Shearwater's
  buddy and notes go into `buddy` / `journal` on first insert only.
- One import is one transaction plus one `import_source` row per run (re-runs too).
- The uncompressed computer log of every new dive is kept in `raw_log`, so a better
  parser can re-derive samples later without the original export.
- Dives listed in the export's `DeletedLogs` are not imported (counted as deleted).
  A dive whose blob is not `sw-pnf`, whose gzip stream is corrupt or truncated, whose
  log has no `0xFF` final record, or that libdivecomputer cannot parse is skipped with a
  reason (CLI prints it; the web route logs it). Other dives still import.
- libdivecomputer is loaded lazily, only when a new dive needs parsing; if it is missing
  then, the whole import rolls back (CLI exit 1, route 503).
- Imported dives never carry a site (the Peregrine has no GPS): the upload route sends
  Frank to the site inbox when any new dive lacks one (ADR 0007).

## Alternatives

- Update existing dives from the newer export: would clobber edits made here, and the
  app is meant to replace Subsurface as the primary log.
- Accept a log with no final record using an empty serial, as Subsurface does: its
  identity would then collide across computers; never seen in the real export.
- Abort the whole file on one corrupt dive: one bad log would block 77 good ones.

## Evidence

- `src/thermocline/importers/service.py` (module docstring, `_fill_missing_source_text`)
  and `shearwater.py` (`log_identity`, `final_record_offset`).
- Tests in `tests/test_import_service.py`: `test_reimport_adds_nothing`,
  `test_reimport_needs_no_libdc_for_known_dives`,
  `test_newer_export_never_overwrites_logbook_fields`,
  `test_newer_export_fills_missing_source_text`, `test_raw_log_is_uncompressed`,
  `test_missing_libdc_raises_and_rolls_back`; `test_identity_rejects_unusable_logs` in
  `tests/test_import_shearwater_format.py`.
- End-to-end on Frank's real export: run 1 `added 78, already had 0`, run 2
  `added 0, already had 78`; 78 distinct fingerprints; `raw_log` 78 rows
  (`.claude/agent-notes/shearwater-import.md`).
- Subsurface's empty-serial behaviour for a missing final record: same notes, design
  decisions.

## Consequences

- Web uploads don't show skipped dives yet (no flash messages; notes, known limitations).
- Older exports with only `dive_logs` rows remain unsupported (ADR 0001).

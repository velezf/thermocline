# Agent notes: shearwater-import

## Preflight report

- Objective: import a Shearwater Cloud "export whole database" SQLite file into
  thermocline's database, parsing profiles with Subsurface's libdivecomputer via ctypes
  (contract: docs/api.md "Import"; design: docs/adr/0001).
- Worktree: /home/claude/thermocline/.claude/worktrees/shearwater-import
- Branch: feat/shearwater-import
- Base commit: b4905473d2f0c935f08b1a9642277e0cb4430890 (verified at start)
- Files I may modify: src/thermocline/libdc.py, src/thermocline/importers/,
  src/thermocline/templates/importers/, tests/test_import_*.py,
  tests/fixtures/shearwater-import/, .claude/agent-notes/shearwater-import.md
- Validation: `THERMOCLINE_LIBDC=/home/claude/vendor/libdc-install/lib/libdivecomputer.so uv run pytest -q`,
  `uv run ruff check .`, plus an end-to-end run against the real export into a temp DB.

## Stream name
shearwater-import

## Branch
feat/shearwater-import

## Worktree
/home/claude/thermocline/.claude/worktrees/shearwater-import

## Base commit
b4905473d2f0c935f08b1a9642277e0cb4430890

## Final commit(s)
- faba9c0 test(importers): Shearwater Cloud import format, service, CLI and /import route
- ac52b4f feat(libdc): ctypes binding to libdivecomputer's parser API
- b8ab729 feat(importers): import Shearwater Cloud database exports
- d42a639 test(importers): unknown Shearwater model falls back to the Petrel parser
- (this notes commit)

## Objective
See preflight. Done: CLI `flask import-shearwater PATH`, `GET/POST /import`, shared
service returning a result object, idempotent re-import, corrupt dives skipped.

## Files changed
- src/thermocline/libdc.py: ctypes binding (structs checked against parser.h/datetime.h)
- src/thermocline/importers/__init__.py
- src/thermocline/importers/shearwater.py: export reading, gzip log, final record, identity
- src/thermocline/importers/service.py: `import_shearwater_cloud(conn, path, *, filename, load_libdc) -> ImportResult`
- src/thermocline/importers/cli.py: `init_app(app)`, CLI command, `/import` blueprint, `run_import()`
- src/thermocline/templates/importers/import.html: upload page (extends base.html)
- tests/test_import_shearwater_format.py, tests/test_import_service.py,
  tests/test_import_cli_routes.py, tests/test_import_libdc.py
- tests/fixtures/shearwater-import/two_dives.db (36 KB)

## Tests and checks run
- RED: `uv run pytest -q tests/test_import_*.py` -> 43 failed (NotImplementedError /
  skeleton signature), 7 passed (binding tests; `libdc.py` was spiked before the tests,
  so those never went red).
- GREEN: `THERMOCLINE_LIBDC=... uv run pytest -q` -> 56 passed (one test fixed: it wrongly
  expected the deepest sample to equal the header max depth; with 10 s sampling it is
  21.70 m vs 21.95 m). After the fallback test: **57 passed**.
- Library absent: `THERMOCLINE_LIBDC=/nonexistent/libdivecomputer.so uv run pytest -q -rs`
  -> 37 passed, 19 skipped ("libdivecomputer not built"). `-m libdc` selects 19.
- Fallback test written after the behaviour; mutation check (fallback replaced by a raise)
  made it fail, then restored.
- `uv run ruff check .` -> All checks passed.
- End-to-end (script outside the repo, temp DB deleted afterwards), real export, read-only:
  - CLI run 1: `added 78, already had 0` (0.13 s); run 2: `added 0, already had 78`
  - 78 dives, 78 distinct fingerprints, all Shearwater Peregrine, dive_mode oc
  - max depth 2.01 to 29.20 m; duration 39 to 3841 s; dive_number 1 to 79
  - samples 20 298 total, 11 to 391 per dive; raw_log 78 rows, 908 416 bytes uncompressed
  - max CNS 0.21 (fraction); temperatures 8.3 to 33.3 C; surface pressure 0.831 to 1.019 bar
  - import_source rows: (78 added, 78 seen), (0 added, 78 seen)
  - POST /import into a fresh DB: 302 -> /inbox, 78 dives
  - Exploration cross-check: libdc start time == dive_details.DiveDate, serial ==
    dive_details.SerialNumber, duration == data_bytes_3.DiveTimeInSeconds and max depth ==
    data_bytes_3.MaxDepth (feet) x 0.3048 for all 78 dives.

## Design decisions
- Identity `<serial>:<4 bytes at offset 12 hex>`; serial = 4 bytes big-endian at final
  record + 2 as `%08x`; model = final + 13. Families tried: PETREL then PREDATOR; an unknown
  model falls back to Petrel model 3 (as Subsurface does) with computer_model
  `unknown model N`.
- A log with no 0xFF final record is treated as corrupt (serial unknown), unlike Subsurface,
  which imports it with an empty serial. Never seen in the real export.
- Existing dives are never re-parsed or updated, except `source_location`/`source_site`
  filled when NULL/empty (suggestion text only, not logbook fields). Buddy -> buddy and
  Notes -> journal only on first insert. Empty Location/Site stored as NULL.
- libdc is loaded lazily, only when a new dive needs parsing, so re-importing a known export
  works without the library. Missing library -> `LibDCUnavailable`, whole import rolled back.
- One transaction per import; one `import_source` row per run (also on re-runs).
  `dives_seen` = rows not in DeletedLogs (includes skipped ones); deleted are counted
  separately in the result.
- Samples: time ms -> whole seconds (duplicates on one second keep the later); pressure from
  the lowest tank index reported in the dive; ppO2 = calculated value (sensor
  DC_SENSOR_NONE) else mean of sensors; NDL from DC_DECO_NDL; deco_stop_m for DECOSTOP and
  DEEPSTOP only; tts_s from this fork's `deco.tts` (or DC_SAMPLE_TTS).
- Shearwater's parser has no AVGDEPTH / TEMPERATURE_MIN/MAX fields: avg depth is the
  time-weighted mean of sample depths, temp range from samples. Surface pressure from
  DC_FIELD_ATMOSPHERIC (bar). gases_json `[{"o2", "he"}]`, plus `"diluent": true` for CCR
  diluents.
- Route errors: no file / not a Shearwater DB -> 400 with the page and message; libdc
  missing -> 503. CLI errors -> exit 1 with message. The upload is saved to a temp dir and
  deleted; the user's filename is only recorded.
- DC_FIELD_STRING is not read: this fork's header says string values are caller-owned and
  must be freed, which would need libc `free` via ctypes.

## Assumptions
- Shearwater Cloud exports keep dive metadata in `dive_details` and logs in `log_data`
  (`sw-pnf`); other formats are skipped with a reason.
- Fixture provenance: built by a throwaway script (not committed) that copied DiveId,
  DiveNumber, DiveDate, SerialNumber, format and data_bytes_1 for one full dive (smallest
  log deeper than 15 m: #26) and the two smallest logs (#51, #30, the latter listed in
  DeletedLogs), replaced all free text with "Test ..." strings, and added a synthetic
  corrupt dive (id 999999999999999999, truncated gzip). An empty `dive_logs` table is
  included for shape but not read.

## Known limitations
- The web import doesn't show skipped dives (contract says redirect; no flash, since there's
  no SECRET_KEY and base.html shows none). They go to the app log; the CLI prints them.
- Older exports that only have `dive_logs`/`dive_log_records` rows are not imported
  (ADR 0001: deferred).
- No upload size limit (MAX_CONTENT_LENGTH is unset app-wide).
- Two real dives report surface pressure 0.831 bar; that is what the log holds (could be
  an altitude dive), not checked further.

## Unresolved issues
None needing a shared-file change.

## Recommended follow-up
- Show the import summary (added / already had / skipped) on the destination page, e.g.
  via a flash once the app has a SECRET_KEY, or a query parameter the web stream reads.
- Support older `dive_logs` exports if a user has one.

## Final stream state
COMPLETED

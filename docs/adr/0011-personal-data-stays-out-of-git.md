# 0011: Frank's dive data and secrets stay out of git; fixtures carry the minimum

Status: accepted, 2026-11-29

## Decision

- The app database and anything else Frank creates live in Flask's `instance/` folder
  (`DATABASE` in `create_app`), which is gitignored. So are `*.db` (a Shearwater export
  is a `.db` file) except under `tests/fixtures/`, `.env` (where `AISSTREAM_API_KEY`
  lives; read by `_load_dotenv` in `src/thermocline/__init__.py`, real environment
  variables win) and `vendor/` (the libdivecomputer build). See `.gitignore`.
- Uploaded exports are written to a temporary directory, imported and deleted; only the
  file name and SHA-256 are kept (`import_source`).
- Test fixtures carry only the dives they need. The import fixture
  `tests/fixtures/shearwater-import/two_dives.db` holds the real computer logs of three
  of Frank's dives (two imported, one listed in `DeletedLogs`) plus one synthetic
  corrupt log; every free-text field (location, site, buddy, notes) was replaced with
  `Test ...` strings. The logs themselves, the computer serial and dive dates are real,
  because the parser must be tested on genuine bytes.

## Alternatives

- Fully synthetic computer logs: the format is undocumented outside libdivecomputer and
  Subsurface, so a handmade log would only test what its author believed.
- Commit the whole export for convenience: 78 dives of personal history (buddies, notes,
  places) in git, for no test benefit.

## Evidence

- `.gitignore` (instance/, `*.db` with the `!tests/fixtures/**/*.db` exception, `.env`,
  `vendor/`); CLAUDE.md "Working here".
- Fixture contents checked 2026-11-29: tables `dive_details`, `log_data`, `DeletedLogs`,
  `dive_logs`; four `sw-pnf` rows (8272, 1744, 1752 and 204 bytes); text fields are
  `Test Location`, `Test Site`, `Test Buddy`, `Test notes` or empty.
- Provenance (built by an uncommitted script from dives #26, #51 and #30):
  `.claude/agent-notes/shearwater-import.md`, assumptions. `test_first_import_counts`
  in `tests/test_import_service.py` relies on the deleted and corrupt rows.
- Temp-file upload handling: `tempfile.TemporaryDirectory` in
  `src/thermocline/importers/cli.py`.

## Consequences

- The fixture's file name says "two dives" but it holds three real logs (one deleted)
  and one synthetic; the name reflects the two that import.

# 0036: The Subsurface export lives on the Data tab, not the logbook header

Status: accepted, 2026-12-01. Supersedes ADR 0023's link placement ("linked from the logbook
page"); the rest of 0023 stands.

## Decision

- The logbook header (`templates/logbook/logbook.html`) no longer carries an "Export for
  Subsurface" button. The export is linked from the Data tab only (ADR 0034), next to the
  backup download. `GET /export/subsurface.ssrf` and `flask export-subsurface` are unchanged.

## Alternatives

- Keeping both links: once the Data tab offered every way out of the app (ADR 0034), the header
  button was a second copy of one of them, and the only button in the logbook's title row.

## Evidence

- Frank, 2026-12-01, asked whether the button should come off now that the Data tab has the
  export: "yes remove the subsurface button from the logbook header".
- Test: `tests/test_export_subsurface.py::test_logbook_leaves_the_export_to_the_data_tab` (the
  logbook has no export link, links the Data tab, and the Data page links the export).

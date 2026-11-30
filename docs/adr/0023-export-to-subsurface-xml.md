# 0023: The log exports as Subsurface XML, the format Subsurface itself writes

Status: accepted, 2026-11-30

## Decision

- The whole log (sites, trips, dives, samples) exports as one Subsurface XML file
  (`divelog` version 3): `GET /export/subsurface.ssrf` (linked from the logbook page) and
  `flask export-subsurface PATH`. Builder: `build_ssrf` in
  `src/thermocline/export/subsurface.py`; contract: `docs/api.md`, "Export".
- Element and attribute shapes copy what Subsurface writes: durations `45:00 min`, depths
  `21.4 m`, temperatures `26.5 C`, pressures `200.0 bar`, percentages `32.0%`, site uuids
  as space-padded hex, `gps="lat lon"`. Site uuids are a CRC-32 of the site id, stable
  across exports.
- Fields Subsurface has no slot for go where Subsurface keeps extras: serial, visibility
  in metres and entry as `<extradata>` on the dive computer; site kind and wishlist in the
  site `description`. Journals go as plain `notes` (the Markdown text as typed).
- Not exported: conditions snapshots (derived, re-capturable, ADR 0014) and raw computer
  logs (kept in the database and its backups, ADR 0022).

## Alternatives

- UDDF first: the format other logs exchange, but Subsurface converts its own files to
  UDDF, CSV and others, so one faithful Subsurface file already reaches every format
  Subsurface writes; UDDF is also reported to drop data on import (ADR 0001).
- A JSON dump of every table: lossless, but no dive log can open it; the SQLite backups
  (ADR 0022) already are a complete, lossless copy.
- MacDive XML: MacDive is no longer supported (planning, 2026-11-29).

## Evidence

- Shapes taken from a Subsurface 2026 export of Frank's log (element and attribute
  structure only).
- Cross-check 2026-11-30 against that file, same 63 Peregrine dives by start time: 17,436
  sample depths identical at the same times (0.0000 m difference), water temperature equal
  on 63/63, max depth and sample count equal on 62/63. The exception is 20 June 2025,
  where Subsurface holds dives #29 to #32 merged into one; thermocline keeps the
  computer's four.
- Duration and mean depth differ slightly (median 16 s and 0.15 m): thermocline stores
  libdivecomputer's dive-time and average-depth fields; Subsurface computes its own from
  the samples. The exported values are the stored ones.
- Tests: `tests/test_export_subsurface.py`.

## Consequences

- Opening the export in Subsurface as a new log is the supported path. Importing it into
  an existing Subsurface log can duplicate dives Subsurface already holds, since the file
  carries no Subsurface device or dive ids.
- Thermocline cannot import this file back yet; the backups are the restore path.

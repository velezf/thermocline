# 0014: Each dive's ocean conditions are captured once and kept fixed, with their sources

Status: accepted, 2026-11-29 (contract and table on `main`; the implementation is in the
ocean stream, in progress)

## Decision

- A dive's conditions (sea temperature, current, chlorophyll and Kd490 clarity proxy,
  wave height, moon, Coral Reef Watch degree heating weeks and alert) are looked up for
  its site and date and stored once in `conditions_snapshot` (one row per dive,
  `src/thermocline/schema.sql`). The logbook sheet shows the stored row; it does not
  query live services.
- `sources_json` records which dataset and which data date answered each value, so a
  number on the sheet can be traced and a gap-filled or nearest-day value is visible.
- Capture is explicit: `POST /api/dives/<id>/conditions` (409 without a site) or
  `flask capture-conditions --missing` for dives that have a site but no snapshot.
  `GET /api/conditions?lat=&lon=&date=` computes the same values for any point without
  storing them (map popups, wishlist sites). Contract: `docs/api.md`, "Ocean layers and
  conditions".

## Alternatives

- Look conditions up live whenever a sheet opens: slow, needs the network on every view,
  and the answer can change as providers reprocess or retire datasets, so the logbook
  page would not be a stable record.
- Store raw grids around each dive: far more data than a logbook needs.
- Record only the values without provenance: no way to tell a same-day satellite
  reading from a gap-filled or several-days-off one.

## Evidence

- Table columns and the comment "captured once for a dive's place and time, then kept
  fixed": `schema.sql`; routes: `docs/api.md`.
- Provider data does lag and has gaps: the ocean stream's recorded ERDDAP fixtures
  include `404` answers for dates before a dataset starts and after its newest day, and a
  transient `503` (`tests/fixtures/ocean/recorded.json` in the ocean worktree).
- The logbook stream (in progress) renders the stored row and its sources on the sheet
  (`sheet.sources_lines`, `templates/logbook/dive.html`).

## Consequences

- Snapshots only exist after a dive has a site; placing dives (ADR 0007) is the step
  that makes capture possible.
- A wrong snapshot (for example after moving a dive to another site) needs a re-capture.
  The contract does not yet say whether a second `POST` replaces the stored row; to be
  settled when the ocean stream merges.

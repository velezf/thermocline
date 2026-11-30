# 0004: Store SI units and the computer's wall-clock time; convert for display only in `units.js`

Status: accepted, 2026-11-29

## Decision

- Storage is SI everywhere (metres, °C, bar, seconds, kg, m/s), as the header of
  `src/thermocline/schema.sql` states. JSON fields carry the same SI names (`depth_m`,
  `temp_c`, ...) per `docs/api.md`; the server never converts stored values.
- The browser converts for display in exactly one module,
  `src/thermocline/static/js/units.js` (`convert`, `unitLabel`, `fmt`); every page and
  module imports it rather than carrying its own factors. Currents are always shown in
  knots, whatever the unit setting.
- The display system is one user setting (`GET/PUT /api/settings`, table `setting`),
  default imperial (`DEFAULT_UNITS` in `src/thermocline/api/view.py`; `getUnits()` in
  `units.js` also falls back to imperial when the setting can't be read).
- Dive start times are stored as the computer's local wall-clock time with no offset
  (`dive.start_local`), because Shearwater logs carry no time zone.
- One deliberate exception: live AIS vessels are never stored and pass through AIS's own
  units, so `GET /api/ais/vessels` reports speed over ground as `sog_kn` (knots), as
  `docs/api.md` documents.

## Alternatives

- Store in whatever units the source reports: every query and comparison would have to
  know the source units (Shearwater's own `dive_details.MaxDepth` is in feet).
- Convert on the server per request: two places to keep consistent.
- Store start times in UTC: impossible without a time zone per dive; a site's position
  could supply one later as a derived value, without changing the stored field.

## Evidence

- libdivecomputer reports SI for fields and samples, and the importer stores its values
  directly (ADR 0001 spike; `src/thermocline/importers/service.py`).
- The import cross-check matched Shearwater's feet `MaxDepth` to libdc's metres times
  0.3048 for all 78 dives (`.claude/agent-notes/shearwater-import.md`).
- The imperial default was fixed in the contract at planning (`docs/api.md`, settings
  row) and is tested by `test_settings_default_imperial` in
  `tests/test_api_suggest_settings.py`.
- AIS speed field: `sog_kn` in `src/thermocline/ais/messages.py` and `store.py`.

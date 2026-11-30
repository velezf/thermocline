# 0018: The logbook sheet is server-rendered with its samples embedded; the profile is in-house SVG; print is one page per dive

Status: accepted, 2026-11-29

Logbook stream merged.

## Decision

- `GET /dives/<id>` renders the classic paper-logbook sheet in Jinja: fields, stored
  conditions snapshot (ADR 0014) with its sources, journal and mini map. The profile
  samples are embedded in the page as JSON (`<script type="application/json"
  id="dive-samples">`, the same objects `GET /api/dives/<id>/samples` returns), with the
  dive row in `#dive-data`, so opening a sheet needs no further API call.
- The depth profile is drawn as SVG by an in-house pure module
  (`src/thermocline/static/js/logbook/profile.js`: inverted depth axis, temperature on its
  own axis, deco and low-NDL bands, decimation that keeps each bucket's deepest sample);
  `dive.js` only mounts it and the hover readout. No chart library.
- Quantities are written in SI as `data-si` attributes and formatted in the browser by
  `units.js`; inline edits convert back using the same factors, so conversion stays in
  one module (ADR 0004). Editable fields are exactly the `PATCH /api/dives/<id>` keys.
- A print stylesheet (`@media print` in `src/thermocline/static/css/logbook.css`) hides
  navigation and controls and breaks after each sheet: one printed page per dive.

## Alternatives

- Fetch samples from the API after load: an extra round trip, and the sheet would have
  depended on the api stream while both were built in parallel.
- A chart library (Chart.js, uPlot, D3): another CDN pin (ADR 0016) for one chart whose
  dive-specific parts (inverted axis, deco bands) would be custom code anyway.
- Server-side SVG: no hover readout, and unit conversion would leave `units.js`.
- Render everything client-side from the API: the sheet would be blank without JS;
  as built, values show (in metric) and journals show as escaped text without JS.

## Evidence

- `src/thermocline/logbook/pages.py`, `templates/logbook/dive.html`;
  `.claude/agent-notes/logbook.md` (design decisions; headless Chrome smoke: profile and
  hover readout, inline edits with imperial weight saved as SI kg, print to PDF one page
  per dive).
- Tests: `test_samples_are_embedded_as_json`, `test_no_samples_embeds_empty_list`,
  `test_sheet_loads_logbook_assets_and_print_styles` (`tests/test_logbook_pages.py`);
  `buildProfile` and `decimate` tests in `tests/js/logbook/profile.test.js`.
- Planning goal (2026-11-29): a traditional profile dive sheet and journal per dive.

## Consequences

- The low-NDL threshold (`LOW_NDL_S` in `profile.js`) and the Kd490 clarity words in
  `src/thermocline/logbook/sheet.py` are heuristics, not standards (logbook notes).
- The sheet links to the map as `/?site=<id>&lat=&lon=`, which the contract does not
  define yet (logbook notes, unresolved issue 1).

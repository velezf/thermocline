# Stream: logbook

## Preflight report
- Objective: the record side of the app: a paper-logbook sheet per dive (`/dives/<id>`),
  the logbook list (`/logbook`), Markdown journals, trips (`/trips`, `/trips/<id>`,
  `/api/trips` CRUD). Contract: `docs/api.md` "Logbook, journal, trips — owner thermocline.logbook".
- Worktree: `/home/claude/thermocline/.claude/worktrees/logbook`
- Branch: `feat/logbook`
- Base SHA: `b4905473d2f0c935f08b1a9642277e0cb4430890` (verified at start)
- May modify: `src/thermocline/logbook/`, `src/thermocline/templates/logbook/`,
  `src/thermocline/static/js/logbook/`, `src/thermocline/static/css/logbook.css`,
  `tests/test_logbook_*.py`, `tests/js/logbook/`, `.claude/agent-notes/logbook.md`.
- Writes to DB: only `trip` and `dive.trip_id` (trips API). Reads anything.
- Validation: `uv run pytest -q`, `uv run ruff check .`, `node --test tests/js/logbook/`.

## Stream name
logbook

## Branch
`feat/logbook`

## Worktree
`/home/claude/thermocline/.claude/worktrees/logbook`

## Base commit
`b4905473d2f0c935f08b1a9642277e0cb4430890`

## Final commit(s)
77e5a39 test trips API · 2bc5763 feat trips API · 533b25b test sheet helpers ·
fe1cf39 feat sheet helpers · a6e0288 test JS modules · 67b3e85 feat JS modules ·
a2c5b5b test pages · 8a06eb0 test display/hm · 087e6cc feat pages · a0078c5 test md parens ·
0f43f32 fix (print, hidden, ranges, parens) · 495babb refactor picker query · (this notes commit last)

## Objective
See preflight. Contract: `docs/api.md` "Logbook, journal, trips — owner thermocline.logbook".

## Files changed (all inside the allowed paths)
- `src/thermocline/logbook/__init__.py` — `init_app(app)` registers two blueprints.
- `src/thermocline/logbook/trips.py` — `/api/trips` CRUD (`Trip` = trip columns + `dive_ids`).
- `src/thermocline/logbook/pages.py` — `/dives/<id>`, `/logbook`, `/trips`, `/trips/<id>`.
- `src/thermocline/logbook/sheet.py` — pure helpers: gas labels, surface interval, dates,
  moon glyph path/name, clarity words, CRW alert level, sources lines, compass, tags.
- `src/thermocline/templates/logbook/{_macros,dive,logbook,trips,trip}.html`
- `src/thermocline/static/css/logbook.css` — paper sheet, ledger, trips, print stylesheet.
- `src/thermocline/static/js/logbook/` — pure: `markdown.js`, `profile.js`, `edit.js`, `list.js`;
  page glue: `common.js`, `dive.js`, `logbook.js`, `trip.js`.
- `tests/test_logbook_trips_api.py`, `tests/test_logbook_pages.py`, `tests/test_logbook_sheet.py`,
  `tests/js/logbook/{markdown,profile,edit,list}.test.js`

## Tests and checks run
- `uv run pytest -q` → 98 passed (6 base + 92 logbook).
- `uv run ruff check .` → All checks passed.
- `node --test 'tests/js/logbook/*.test.js'` → 35 tests, 35 pass. Note: Node 22 does not
  accept a bare directory (`node --test tests/js/logbook/` fails with MODULE_NOT_FOUND); use the glob.
- Headless Chrome smoke (scripts in /tmp, not committed): seeded DB + stand-in
  `/api/settings` and `PATCH /api/dives/<id>` routes, driven over the DevTools protocol:
  profile + hover readout, inline edits (text, imperial weight → SI kg, bad input rejected,
  stars, tags), journal live preview + save, logbook filter + totals, trip create / add dive /
  rename; no JS errors. Print to PDF → one page per dive. Screenshots checked by eye.

## Design decisions
- Samples are embedded server-side as JSON (`<script type="application/json" id="dive-samples">`,
  same objects as `GET /api/dives/<id>/samples`), so the sheet does not depend on the api stream.
  `#dive-data` carries the dive row + site + parsed gases.
- Quantities render as `<span class="q" data-q=kind data-si=SI>` with SI/metric fallback
  text; `applyUnits` formats them via `units.js`. Inverse conversion for editing is derived
  from `units.js` (`value / convert[kind](1, units)`), so the factors stay only there.
- Editable fields use exactly the contract's PATCH keys (test enforces the set); `trip_id`
  is managed from the trip page through `/api/trips` (`dive_ids`), not from the sheet.
- Trips API: unknown keys → 400; `name` required non-empty on create; `dive_ids` must be a
  list of ints (bools rejected), deduped, all must exist else `400 {"error", "missing": [...]}`
  with nothing written; setting `dive_ids` replaces membership and moves dives out of other trips.
  `dive_ids` returned in dive time order. List ordered newest-first by first dive (else created_at).
- Surface interval: previous dive by `(start_local, id)`; shown only if 0 ≤ gap ≤ 24 h.
- Profile: inverted depth axis with one nice step of headroom; temperature on a right axis;
  bands: deco = `deco_stop_m > 0` or `ndl_s == 0`, low NDL = `ndl_s < 300 s`; decimation keeps
  each bucket's deepest sample; temperature line breaks only across >5 min of samples lacking temp.
- Markdown: escape everything, then a fixed tag set (headings, paragraphs with `<br>` for single
  newlines, ul/ol, blockquote, hr, code, bold/italic, links). Links only for http(s), mailto,
  `/`, `./`, `../`, `#`; others render as text. NULs stripped so placeholders cannot be forged.
- Moon glyph is an SVG path computed in Python (no emoji); Kd490 gets rough clarity words
  (<0.05 very clear, <0.1 clear, <0.2 moderate, else turbid). These thresholds are a heuristic.
- Without JS (and before units load) values show in metric; journals show as escaped plain text.

## Assumptions
- `sources_json` is `{column: "text" | {dataset, date, ...}}`; anything else is shown as best effort.
- `bleaching_alert` labels follow CRW wording ("No Stress", "Bleaching Watch/Warning", "Alert Level N").
- Esri World Ocean Base tile URL
  `https://server.arcgisonline.com/ArcGIS/rest/services/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}`,
  source `maxzoom: 12` (overzoom past it). Must match the web stream's main map; I could not see it.

## Known limitations
- Not verified live (no network here): MapLibre 4.7.1 from unpkg, Esri tiles. The headless
  smoke run showed the no-MapLibre fallback link instead of the map.
- Until thermocline.api lands, `/api/settings` 404s (units fall back to imperial) and inline
  saves fail with a toast "not available yet (404)". `POST /api/dives/<id>/conditions` likewise
  until the ocean stream lands.
- The hover readout shows temperature only on samples that carry one.
- Trip membership picker lists every dive (filterable); fine for hundreds, not tuned for thousands.

## Unresolved issues (need shared-file / cross-stream decisions)
1. Map deep link: the sheet links to `/?site=<id>&lat=<lat>&lon=<lon>`. Proposed api.md
   addition under Pages (owner thermocline.web): "`GET /?site=<id>` (optional `lat`, `lon`)
   opens the map centred on that site."
2. Base nav (`templates/base.html`) has no Trips link; the logbook pages carry a Logbook/Trips
   sub-nav instead. Proposed: add `<a href="/trips">Trips</a>` after Logbook in base.html.
3. MapLibre version / Esri tile URL should be one shared constant with the web stream's map
   (ADR 0002 says "pinned" but no version is recorded). Proposed: record the version in ADR 0002.

## Recommended follow-up
- After integration, rerun the smoke flow against the real `PATCH /api/dives/<id>` and
  `/api/settings`; check the mini map tiles load on the Mac.
- Photos (`photo` table) on the sheet and trip pages.

## Final stream state
COMPLETED

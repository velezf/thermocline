# map-ui agent notes

## Preflight report

- Stream name: map-ui
- Branch: feat/map-ui
- Worktree: /home/claude/thermocline/.claude/worktrees/map-ui
- Base commit: b4905473d2f0c935f08b1a9642277e0cb4430890 (verified: HEAD == base, clean tree, branch feat/map-ui)
- Objective: front end for the home map page `/` and the site inbox/picker `/inbox`
  (docs/api.md "Pages — owner thermocline.web"), consuming thermocline.api / ocean / pois / ais
  strictly per docs/api.md and degrading quietly when an endpoint 404s/503s.
- Files I may modify: src/thermocline/web/, src/thermocline/templates/web/,
  src/thermocline/static/js/map/, src/thermocline/static/css/map.css, tests/test_web_*.py,
  tests/js/map-ui/, .claude/agent-notes/map-ui.md
- Validation commands:
  - `uv run pytest -q`
  - `uv run ruff check .`
  - `node --test tests/js/map-ui/`
  - optional headless Chrome smoke test against a stub server (not committed)

## Stream summary

- Stream name: map-ui
- Branch: feat/map-ui
- Worktree: /home/claude/thermocline/.claude/worktrees/map-ui
- Base commit: b4905473d2f0c935f08b1a9642277e0cb4430890
- Final commits (oldest first):
  - b2e76ef test(web): page and pure map-module tests for / and /inbox
  - 04a0ea9 feat(web): pure map modules (bbox, timing, dates, labels, search, placing, vessels, layers, basemaps, api)
  - 1e2dbc3 feat(web): home map and site inbox pages
  - 36f6374 test(web): map deep link from the logbook and shared MapLibre/tile constants
  - f0211bc feat(web): /?site=&lat=&lon= deep link and shared MapLibre/tile constants
  - ff4562d fix(web): follow the AIS relay's clamped watch area
  - (this notes commit)

## Objective

Home map `/` and site inbox `/inbox` (docs/api.md "Pages — owner thermocline.web"), plus two
orchestrator requests: the `/?site=&lat=&lon=` deep link from the logbook sheet, and the
MapLibre pin and basemap tile URLs as importable Python constants.

## Files changed

- `src/thermocline/web/__init__.py`: blueprint (`/`, `/inbox`), `init_app`, constants
  `MAPLIBRE_VERSION` (6.20.0), `MAPLIBRE_BASE`, `MAPLIBRE_JS_SRI`, `MAPLIBRE_CSS_SRI`,
  `ESRI_OCEAN_BASE_TILES`, `ESRI_OCEAN_REFERENCE_TILES`, `ESRI_WORLD_IMAGERY_TILES`,
  `ESRI_OCEAN_MAXZOOM`, `ESRI_OCEAN_ATTRIBUTION`, `GEBCO_WMS_TILES`.
- `src/thermocline/templates/web/`: `_maplibre.html` (CSS + import map), `map.html`, `inbox.html`.
- `src/thermocline/static/css/map.css`.
- `src/thermocline/static/js/map/`: pure modules `geo, util, dates, format, search, placing,
  vessels, layers, basemaps, api, deeplink`; DOM modules `theme, ui, mapcore, overlays, ocean,
  ships, home` (entry for `/`), `inbox` (entry for `/inbox`).
- `tests/test_web_pages.py`; `tests/js/map-ui/*.test.mjs` + `index.js` + `_paths.mjs`.

## Tests and checks run

- `uv run pytest -q`: 24 passed (18 in tests/test_web_pages.py + 6 base).
- `uv run ruff check .`: All checks passed.
- `node --test tests/js/map-ui/`: 68 tests, 68 pass, 0 fail. (Node 22 does not accept a
  directory for `--test`; it resolves the directory to `tests/js/map-ui/index.js`, which imports
  every `*.test.mjs` there. Exit code reflects failures.)
- Headless Chrome (playwright + google-chrome, swiftshader), scripts kept outside the repo in
  /tmp: MapLibre 6.20.0 served from the npm tarball by request interception, fake tiles.
  1. Stub server (fake /api/* per docs/api.md): every layer group, popups, Want to dive, site
     panel, "That dive's day", time bar, SSE vessels, inbox select-day, place on site, drop pin
     + reverse name, 409 prompt (Use existing / Create anyway), site-bulk, next dive selected,
     grouped search with Enter, deep link.
  2. Same app with no feature APIs: every group hidden with a quiet note, time bar and badge
     hidden, inbox says the dive API isn't available, search says place search unavailable,
     pins can still be dropped (Save disabled until a dive exists/selected).
  3. `git archive main` (api, pois, ais, logbook merged) + this branch's web files, seeded
     SQLite: home (ocean group hidden: thermocline.ocean not merged), deep link opens the panel,
     Want to dive on a real POI, inbox suggest-view (trip), drop pin -> real 409 nearby -> Use
     existing -> site-bulk, POI name search -> Use this site. All worked.

## Design decisions

- MapLibre 6.x is ESM-only, so pages map the bare specifier `maplibre-gl` to the unpkg URL with
  an import map (with `integrity`); the CSS link has SRI too. Hashes are of the npm tarball files.
  Update version and both hashes together.
- All basemaps live in one style and switch by visibility, so overlays survive a switch.
  Ocean (Esri World Ocean Base + Ocean Reference labels, maxzoom 13 then overzoom), Satellite
  (Esri World Imagery, useful for spotting reefs when dropping a pin), GEBCO (WMS GetMap,
  EPSG:3857 confirmed in GetCapabilities, `{bbox-epsg-3857}`). Choice persists in localStorage.
- `onReady(map, fn)`: in testing, MapLibre 6.20's `load` never fired when a whole basemap source
  failed (404/offline), which would have left the page inert. Pages start when `load` fires or
  the style reports loaded (checked every 250 ms), whichever comes first.
- Layer order: basemaps, ocean rasters (inserted below `pois`), POIs, vessels, site halo, sites.
- POIs: refetched on debounced moveend from zoom 5 with a 25% padded bbox; reuses the last
  result while the view stays inside it (unless capped at 2000). POIs already linked to one of
  your sites (`site.poi_id`) are hidden; a click on a site pin never also opens the POI under it.
  At low zoom one tiny probe request checks the endpoint exists so the group can hide early.
- Availability rule: 404/501/503 hides a group for the visit with a note; other errors retry.
- Ships: watch posted only at zoom >= 6 and only when the view leaves the server's reported
  (clamped) watch bbox; `/api/ais/vessels` seeds, SSE updates are merged by MMSI (older reports
  dropped), rendered at most once a second, pruned after 20 minutes. Arrow rotated by heading
  when valid (not 511), else course; dot when SOG < 0.5 kn.
- Icons are drawn on a canvas in theme colours (diver-down flag, wreck, shop, obstruction
  diamond, vessel arrow): no sprite sheet and no glyph server, so no text labels on the map;
  names show in popups/panel.
- Inbox: the map opens at suggest-view once (and on "Suggest view"), then stays put after each
  save; the next dive after the placed ones is selected. Multiple dives: the first goes through
  `POST /api/dives/<id>/site` (so the 409 check applies once), the rest through site-bulk.
  Click empty map drops (or moves) a draggable pin; long-press on touch; the map nudges down if
  the pin is under the search box. Name prefilled from /api/reverse until the user types.
- Deep link `/?site=&lat=&lon=`: opens at lat/lon zoom 12 (beats the remembered view), selects
  the site and opens its panel; `?site=` alone jumps to the site. Not added to docs/api.md (the
  orchestrator will add it to Pages at merge).
- Styling uses only base.css variables; glass effects are `color-mix(... transparent)` and a
  test rejects raw hex/rgb/hsl in map.css.

## Assumptions

- `geocode` bbox is `[w, s, e, n]` (now stated on main's docs/api.md).
- POI kind -> site kind: wreck/obstruction -> wreck, everything else -> other.
- The time slider spans the last 365 days, widening when a dive day is older.
- Units come from `getUnits()`; AIS speeds are already knots, so they are formatted directly.

## Known limitations

- External tiles/CDN never loaded here; real rendering of Esri/GEBCO tiles and unpkg delivery is
  unverified live (see below). Screens were checked with fake tiles.
- GEBCO WMS: CORS headers not verified; without them MapLibre cannot use the tiles (basemap
  would be blank, the switcher still works).
- Esri World Ocean Base is sparse beyond ~z10 outside US coasts; past maxzoom 13 it overzooms
  (blurry). Satellite is the better choice for pin dropping at z15+.
- No text labels for sites on the map (no glyph server); no undo after placing a dive (there is
  no API to clear a dive's site).
- thermocline.ocean is not merged yet, so the Ocean group and time bar were only exercised with
  a stub `/api/layers`.

## External calls not verified live

- unpkg.com MapLibre 6.20.0 `.mjs`/`.css` (hashes computed from the npm registry tarball, which
  unpkg serves byte for byte).
- services.arcgisonline.com Ocean Base / Ocean Reference / World Imagery tiles (URLs and
  attribution read from each MapServer's REST page).
- wms.gebco.net GetMap in EPSG:3857 (CRS list read from GetCapabilities via WebFetch).

## Unresolved issues

- None blocking. For the orchestrator at merge: (1) add `GET /?site=<id>&lat=&lon=` to
  docs/api.md Pages; (2) point the logbook mini map at `thermocline.web.MAPLIBRE_VERSION` /
  `MAPLIBRE_BASE` and `ESRI_OCEAN_BASE_TILES` (+ `ESRI_OCEAN_ATTRIBUTION`). Note MapLibre 6 is
  ESM-only: a page moving from 4.7.1 needs the import map from `templates/web/_maplibre.html`
  (or the `maplibre` context dict this blueprint registers app-wide: `maplibre.js`, `.css`,
  `.js_sri`, `.css_sri`) instead of a UMD `<script>` tag.

## Recommended follow-up

- Check on the Mac with real tiles; confirm GEBCO CORS, drop it from the switcher if blank.
- When thermocline.ocean lands, check its Layer `date`/`time` values against the time bar.
- Optional: glyphs for site labels, an "unplace" API for undo, clustering if POIs get dense.

## Final stream state

COMPLETED

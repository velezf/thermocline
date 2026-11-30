# 0016: Plain ES modules, no build step; one pinned MapLibre version and one basemap URL, owned by `thermocline.web`

Status: accepted, 2026-11-30

Map stream merged 2026-11-30; the logbook mini map now loads the same pin and basemap through `thermocline.web` (commit f61d1bd).

## Decision

- Browser code is hand-written ES modules served from `static/js/<pkg>/` and loaded with
  `<script type="module">`; no bundler, transpiler or `node_modules` (ADR 0002 set "no
  JS build step"). Shared helpers are imported by path, e.g. `static/js/units.js`
  (ADR 0004).
- Logic lives in pure modules (no DOM) so it runs under `node --test` without npm
  (`tests/js/<stream>/`); DOM wiring stays in thin page modules.
- Third-party browser libraries come from a CDN at an exact pinned version with
  Subresource Integrity hashes. For MapLibre GL JS there is **one** pin and for the
  ocean basemap **one** tile URL, both owned by `thermocline.web` (the map-ui stream
  declares `MAPLIBRE_VERSION`, `MAPLIBRE_JS_SRI`, `MAPLIBRE_CSS_SRI` in
  `src/thermocline/web/__init__.py`, the import map in `templates/web/_maplibre.html`,
  and the basemap URLs in `static/js/map/basemaps.js`). Any other page with a map (the
  logbook sheet's mini map) uses those, not its own copy.

## Alternatives

- Vite/esbuild bundle: lockfile pinning and tree-shaking, but a Node toolchain and a
  build step for an app Frank is using to learn Flask (ADR 0002).
- Vendoring library files into `static/`: works offline, but large files in git and
  manual updates; revisit if the app must work without internet.
- Each page pinning what it needs: already produced two MapLibre majors (below).
- Unpinned or `@latest` CDN URLs: pages would change underneath the code.

## Evidence

- MapLibre GL JS v6 "ships as ES modules only. The UMD bundle, the separate CSP build,
  and the CommonJS (`require('maplibre-gl')`) entry from v5 are all gone"; the guide
  advises pinning an explicit version
  (https://maplibre.org/maplibre-gl-js/docs/guides/v5-to-v6-migration-guide/, read
  2026-11-29). Hence the import map for the bare specifier `maplibre-gl`.
- Node suites: `tests/js/logbook/*.test.js` (merged) and `tests/js/map-ui/*.test.mjs`
  (in progress). Node 22 needs the glob form (`node --test 'tests/js/logbook/*.test.js'`),
  not a bare directory (`.claude/agent-notes/logbook.md`).

## Consequences

- Known conflict, to be unified by the integrator at map-ui merge: the merged logbook
  pins its own MapLibre (`MAPLIBRE_VERSION` in `src/thermocline/logbook/pages.py`, a v4
  release) as a classic `<script>` from unpkg without SRI (`templates/logbook/dive.html`)
  and its own basemap URL on `server.arcgisonline.com`; map-ui pins a v6 release with SRI
  and uses `services.arcgisonline.com`. The logbook notes ask for exactly this single
  shared constant (unresolved issue 3). Moving the mini map to v6 means switching its
  code to the ES-module API.
- Pages need internet for the CDN library and tiles; the JSON API and logbook data do
  not.

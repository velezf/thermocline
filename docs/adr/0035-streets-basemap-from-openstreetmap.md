# 0035: A Streets basemap from OpenStreetMap for inland sites

Status: accepted, 2026-12-01

## Decision

- The basemap choice gains **Streets**: OpenStreetMap's standard tiles from
  `tile.openstreetmap.org`, z0–19, on their own (`BASEMAPS.streets` in
  `src/thermocline/static/js/map/basemaps.js`). The choice reads Ocean | Streets | Satellite |
  GEBCO on the map and in the site inbox, and is remembered like the others.
- Ocean, Satellite and GEBCO are unchanged. Streets is for finding and placing an inland site
  (a spring, quarry or lake), where the Ocean map has nothing to show.
- OSMF tile policy: the attribution reads "© OpenStreetMap contributors" and links the copyright
  page; tiles load only as the map is viewed, never prefetched; the browser sends its own
  User-Agent and Referer.

## Alternatives

- Esri World Street Map or World Topo, as keyless as the other Esri maps: at Blue Grotto,
  Williston FL, z16, both draw the roads but neither names the spring.
- Making the Ocean map hand off to OpenStreetMap past z13, where Esri's ocean tiles stop and
  are only stretched: it would fix inland zoomed in without a click, but at sea past z13 it
  would swap Esri's depth shading for OSM's flat blue. Left for Frank to decide.
- CARTO Voyager (OSM data, keyless): a free tier with a monthly view limit and a non-commercial
  licence. It is the fallback if the OSMF tile servers ever block this app.
- Vector tiles (e.g. OpenFreeMap) drawing land over the Ocean raster: a whole style to maintain
  for one inland use.

## Evidence

- Frank, 2026-12-01: "all in the inland maps are still kind of useless zoomed in. Im adding Blue
  grotto in Williston, FL and its hard to find, cant we use like open street maps or soemthing?"
- One tile per source at Blue Grotto (Nominatim: 29.3879, -82.4857), fetched 2026-12-01:
  - Esri Ocean z15: 404, so the map stretches its z13 tile, pale and empty.
  - World Topo z16 and World Street Map z16: roads, no names on the spring.
  - OpenStreetMap z16: roads named, and "Blue Grotto Spring" marked.
  This is also the RESUME follow-up "inland US areas draw pale and low-detail" (ADR 0026: Esri
  serves real ocean tiles inland in the US, so World Topo never shows through).
- Tests: `a Streets basemap shows OpenStreetMap on its own, to z19, with OSM's attribution` and
  `the basemap choice reads Ocean, Streets, Satellite, GEBCO` in
  `tests/js/map-ui/basemaps.test.mjs`.
- Headless Chrome on a copy of Frank's log, map centred on Blue Grotto at z16:
  - On Ocean the screen was blank.
  - Clicking Streets showed NE 172 Court, NE 40th Street and "Blue Grotto Spring".
  - All 48 OSM tile requests answered 200 (Referer `http://127.0.0.1:8788/`).
  - The attribution linked OSM's copyright page, the choice survived a reload, and the Inbox
    switcher fit all four buttons.
  - No JS errors.

## Consequences

- One more third-party tile host, for the map and Inbox pages only. The logbook mini map still
  uses the Ocean map, so an inland dive's sheet stays pale.
- OSMF can block heavy or misbehaving users; a one-person log is light use.

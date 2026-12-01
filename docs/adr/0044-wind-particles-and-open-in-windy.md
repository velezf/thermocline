# 0044: Wind particles from NOAA GFS on our own map, and an Open in Windy link

Status: accepted, 2026-12-01

## Decision

- **Wind particles.** `/api/layers` gains entries of `type: "particles"`. The first is
  `wind_particles` ("Wind (GFS, 10 m)", group Wind, off by default). `ocean.js` lists it like
  the other ocean layers, with a checkbox, opacity and legend, and hands it to the particle layer
  (`static/js/map/particlelayer.js`).
  - The particle layer is a 2D canvas above the map, below markers and popups.
  - Its particles move in screen space with the wind: `step`, `sampleField`, `viewTransform`
    and `speedColor` in `static/js/map/particles.js`.
  - Each leaves a fading trail over a thin dark edge, so it shows on light maps and on the
    sea-temperature colours, and is coloured by speed from the layer's legend.
  - Particles pause while the map moves and are reseeded after.
- **The field.** `GET /api/particles/wind` serves NOAA GFS 10 m wind (`ugrd10m`, `vgrd10m`)
  from PacIOOS's ERDDAP (`ncep_global`) (`src/thermocline/ocean/particles.py`).
  - **Time:** the 3-hour model step at or before now: the latest run's forecast for now, as
    Windy shows. `?date=` gives noon UTC on a past day, so the layer follows the date bar; the
    archive starts 1 Dec 2022.
  - **Grid:** fetched at 1° (stride 2 on the 0.5° grid), 360 × 181 cells in one CSV request,
    and cached per step in the app (`FieldCache`, `app.extensions["ocean_particles"]`).
  - **To the browser:** JSON giving the grid's corner and spacing, the u and v ranges, and one
    byte per component, base64.
  - The page asks again every 30 minutes, so "now" rolls onto the next step.
- **Open in Windy.** A "Windy ↗" link at the top right of the map opens windy.com at the same
  place: `https://www.windy.com/?[overlay,]lat,lon,zoom`, with Windy's zoom one more than
  MapLibre's.
  - The overlay follows what is on: wind particles give Windy's wind (its default), else
    current layers give `currents`, else sea temperature gives `sst` (`windyUrl`,
    `windyOverlay` in `static/js/map/deeplink.js`).
  - The link is rebuilt when the map moves and again on click, before the browser follows it.

## Alternatives

- **Windy's Map Forecast API:** a library on Leaflet 1.4 that draws its own map, so its
  particles cannot be layers on our MapLibre map.
  - Its free Testing key is "for development only and is not allowed to be used in
    production", with limited models and layers.
  - Professional is 990 € a year (plus 1,000 € for ECMWF).
  - The Plugins API is for add-ons inside windy.com; the Point Forecast API is numbers for one
    place.
- **A WebGL particle layer** (mapbox/webgl-wind and its MapLibre ports): more particles, but
  shaders and textures to maintain. A few thousand particles on a 2D canvas run smoothly, and
  their maths is testable in node.
- **A finer wind grid (0.5°, 4× the data per step):** the particles show the flow, not
  point values; the dive sheet's conditions keep their own sources.

## Evidence

- Frank, 2026-12-01: "the current conditions and the cool particles animation as layers I can
  toggle in each of those sections. Obviosuly need wind and currents and temp"; "with a focus on
  as much timelyness as possible".
- Windy's pages, read 2026-12-01:
  - Map Forecast pricing: Testing "Development purpose only, not intended for production",
    500 sessions a day, GFS. Professional "990 € / year + (optionally) 1 000 € for ECMWF".
  - Docs: "a simple-to-use library based on Leaflet 1.4.x".
- Live, 2026-12-01:
  - NOAA CoastWatch's `NCEP_Global_Best` redirects to PacIOOS `ncep_global`. Its coverage runs
    to 9 Dec at 3-hour steps on a 0.5° grid.
  - The global 1° request for 21:00 UTC returned 65,160 rows (3.5 MB) in about 11 s.
    `tests/fixtures/ocean/gfs_wind_caribbean.csv` is a 3 × 3 corner of that request.
  - Windy URLs in headless Chrome: `/?lat,lon,zoom` gives "Wind map & weather forecast";
    `/?currents,…` becomes `/-Currents-currents?…`; `/?sst,…` becomes
    `/-Sea-temperature-sst?…`.
  - For currents, NOAA's `nesdisSSH1day` (the dive sheet's current source) ends at 28 Sep 2026,
    and OSCAR on CoastWatch at 2014. Currents need another source (RESUME follow-ups).
- Headless Chrome on a copy of Frank's log:
  - Wind appeared under Ocean → Wind, off by default. Switched on, it loaded in 3 s and its
    stamp read "1 Dec 21:00 UTC".
  - The canvas held about 83,000 painted pixels; particles came back after a pan, and switching
    wind off cleared them.
  - The link at click time read `/?19.400,-81.200,8` (wind), `/?currents,…` (currents on) and
    `/?sst,…` (sea temperature on).
  - No JS errors.
- Tests:
  - `tests/test_ocean_particles.py`: the slot, the ERDDAP query, parsing, encoding, the route
    and its per-slot cache, past dates, 404, 400, 502 and 503, and the catalogue entry.
  - `tests/test_ocean_layers.py`: both entry shapes.
  - `tests/js/map-ui/particles.test.mjs`: decoding, sampling with wrap, the view transform,
    step, colour, count, time label.
  - `tests/js/map-ui/deeplink.test.mjs`: `windyUrl`, `windyOverlay`.
  - `tests/test_web_pages.py`: the link's mount.

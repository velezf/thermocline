# 0045: Current particles from Copernicus Marine through its toolbox

Status: accepted, 2026-12-01

## Decision

- **Current particles.** `/api/layers` lists `current_particles` ("Current particles
  (Copernicus)") under Currents, beside the speed and arrow rasters. It only appears when a
  Copernicus Marine login is set (`COPERNICUSMARINE_SERVICE_USERNAME` and `_PASSWORD` in `.env`,
  read into the config by `create_app`). It animates on the particle canvas (ADR 0044).
- **The data.** `GET /api/particles/currents?bbox=w,s,e,n` reads the Copernicus Marine Service's
  global ocean analysis and forecast (`cmems_mod_glo_phy-cur_anfc_0.083deg_PT6H-i`, `uo` and
  `vo` in the top layer, 0.49 m) through the official `copernicusmarine` toolbox (`open_cmems`
  in `src/thermocline/ocean/particles.py`).
  - **Time:** 6-hour steps, from June 2022 to 10 days ahead. "Now" is the step at or before now;
    a past date is noon UTC.
  - **Login:** passed to the toolbox as arguments. Errors are redacted and the password never
    reaches a response.
  - The toolbox is imported only when currents are requested; tests swap in a stand-in
    (`OCEAN_CMEMS_OPEN`).
- **By area.** The 1/12° grid is too fine for the globe, so the field is regional.
  - The page asks for the view padded by a quarter on each side and rounded out to whole
    degrees (`regionFor` in `static/js/map/particles.js`).
  - The server rounds out again, refuses more than `MAX_SPAN_DEG` (40°) across with a 400
    ("zoom in"), thins to `MAX_CELLS` (360) a side, and caches per step and area.
  - Panning inside the area fetched reuses it; panning out of it fetches the new area.
  - Too wide a view shows "zoom in to see them"; a fetch shows "loading…".
- **No data.** Land under the currents is NaN. On the wire it is byte 0, and values use 1–255
  (`encode`). The page decodes byte 0 as NaN, and a particle next to such a cell is reborn
  elsewhere (`sampleField`). Wind uses the same encoding.
- Open in Windy opens Windy's currents when current particles are on (ADR 0044).

## Alternatives

- **NOAA keyless sources:** `nesdisSSH1day` ends at 28 Sep 2026 and OSCAR on CoastWatch at 2014
  (both checked 2026-12-01). NOAA RTOFS is keyless but comes as large daily files, and was not
  pursued.
- **Running the toolbox outside the app** (`uvx`), to keep the app's dependencies small: more
  moving parts, and reading its output needs most of the same libraries. Frank chose to add it
  (option A).
- **A global current field like wind's:** about 4,320 × 2,041 cells per variable at 1/12°; far
  more than a view needs.
- **Copernicus's old OPeNDAP and MOTU services:** Copernicus says they were retired in 2024, and
  the toolbox is its supported way in.

## Evidence

- Frank, 2026-12-01: "A. seems fine, im good with it using my .env login info."
- Live, 2026-12-01:
  - The toolbox's login check said "Valid credentials from environment variables".
  - The dataset's time axis runs 2022-06-01 to 2026-12-11 at 6 h (`copernicusmarine.describe`).
  - A 20° × 15° area at 18:00 UTC opened in 4.2 s and loaded in 1.3 s: 241 × 181 cells, 14.6%
    land, peak 2.11 m/s.
- `copernicusmarine` 2.5 adds arcosparse, boto3, dask, h5netcdf/h5py, numpy, pydantic, pystac,
  semver, tqdm, xarray and zarr (PyPI metadata, 2026-12-01); `uv.lock` grew by about 1,170
  lines.
- Headless Chrome on a copy of Frank's log, with the login:
  - Current particles appeared under Currents.
  - Switched on over the Straits of Florida, they showed "loading…", then arrived in 7 s with
    the stamp "1 Dec 18:00 UTC". The Florida Current was drawn through the Straits and up the
    coast, with nothing over land.
  - Zoomed out to 2.5: "zoom in to see them", nothing drawn.
  - Over Grand Cayman: a new area was loaded, showing the Caribbean Current running west.
  - No JS errors, and the password absent from the server log.
- Tests:
  - `tests/test_ocean_particles.py`: the 6-hour step, areas rounded out, cache per step and
    area, the 40° limit and missing or bad areas, a missing login (409), failures (502) without
    the password, thinning, byte 0 for no data, all-missing as an error, and the catalogue entry
    with and without a login.
  - `tests/js/map-ui/particles.test.mjs`: no-data decoding and sampling, `regionFor`.
  - `tests/js/map-ui/deeplink.test.mjs`: Windy's currents for current particles.

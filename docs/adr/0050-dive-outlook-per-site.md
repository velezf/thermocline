# 0050: A dive outlook per site: four levels from the forecast, judged against the site's exposure

Status: proposed, 2026-12-02

## Decision

- **What it is.** For each dive site, one call per day for the next days. The call is one of
  four levels, worked out from forecast wind, waves and current and the way the site faces
  open water. It is for judging shore-diving days on trips with no dive operator (Frank's
  example is Bonaire).
- **Levels.** Stored and sent as integers 1–4. The labels are Frank's words, kept verbatim and
  defined once (`LEVELS` in `src/thermocline/outlook/levels.py`):
  1. Sunday afternoons and wide boulevards
  2. Sporty
  3. Expect to self-rescue
  4. Navy SEALs would shit their pants
- **The worst factor sets the day's level.** Each factor gets its own level from one table,
  `THRESHOLDS` in `outlook/levels.py`. That table is the only authority for the numbers; the
  values below are the starting values of 2026-12-02, for Frank to tune.
  - **Wind** (10 m sustained). The thresholds depend on how the wind meets the site (see
    exposure below).

    | Wind comes from | Sporty from | Self-rescue from | SEALs from | Why |
    |---|---|---|---|---|
    | open water (onshore) | 12 kn | 18 kn | 25 kn | Beaufort 4 puts chop and whitecaps on the entry; Beaufort 5 (17–21 kn) makes a surface swim hard work; 25 kn is small-craft-advisory wind. |
    | partly sheltered | 15 kn | 22 kn | 30 kn | Between the two. |
    | land (offshore) | 20 kn | 28 kn | 35 kn | The shore stays flat; the risk is being blown away from the exit on the surface. Bonaire's west coast is dived every day in 15–20 kn trades, so that stays level 1. Near gale (28 kn) makes swimming back upwind a fight. |

  - **Waves** (significant wave height). The same three ways in, by the direction the waves
    come from:

    | Waves come from | Sporty from | Self-rescue from | SEALs from | Why |
    |---|---|---|---|---|
    | open water | 0.6 m | 1.2 m | 2.0 m | Under 0.6 m a shore entry is easy; up to 1.2 m it needs timing; above that the surf can knock you down at the entry and the exit is the dangerous part. |
    | partly sheltered | 1.0 m | 2.0 m | 3.0 m | Between the two. |
    | land | 2.0 m | 3.5 m | 5.0 m | The 0.5° wave model does not resolve an island's lee, so its height is the open sea's. Waves wrap round a little, so only a big sea counts. |

    A long-period swell (peak period of 11 s or more) raises the waves' level by one, when
    the height alone already gives Sporty or worse: long swell surges harder at the entry.
  - **Current** (surface speed): Sporty from 0.5 kn, Self-rescue from 1.0 kn, SEALs from
    2.0 kn. A diver can fin against about half a knot for a while; from one knot you cannot
    get back against it, and a drift dive needs a boat to pick you up, which an operator-less
    trip does not have. Two knots is beyond any diver.
- **Exposure, stated verbosely.** Which way a site faces open water, and how far, worked out
  once per site from OpenStreetMap's water polygons and stored (`site_exposure` in
  `schema.sql`). The text is written from the stored distances when the outlook is asked for,
  e.g. "Faces west to north-west: open water for 50+ km from WSW to NNW. Land within 2 km to
  the north-east and east, so the usual trade winds (from the ENE) blow offshore here."
  - **Source:** OpenFreeMap's keyless vector tiles (`https://tiles.openfreemap.org/planet`,
    the `water` layer, the same tiles the map's water mask uses, ADR 0046). Only `ocean`
    polygons count as sea; lakes, rivers and ponds do not.
  - **Two scales.** Zoom 12 tiles near the site, zoom 8 tiles out to the 50 km cap. Each scale
    is drawn into a grid centred on the site (`outlook/exposure.py` holds the radii and cell
    sizes).
  - **Fetch per bearing.** From the site, or from the nearest sea within 2 km when the site's
    pin is on land (shore sites are often logged at the beach), a ray goes out every 10°.
    The fetch is how far it runs over sea before it meets land, capped at 50 km. Land narrower
    than 100 m (a pier, a rock) does not stop it.
  - **How wind or waves meet the site.** The mean fetch within 20° either side of the
    direction they come from: 20 km or more is open water (onshore); under 3 km is land
    (offshore); between is partly sheltered. These limits live in `outlook/exposure.py`.
    Without an exposure (the tiles failed), wind and waves count as onshore, and the reasons
    say so.
  - **Inland water.** A site whose kind is `spring` or `quarry`, or with no sea within 2 km
    (Lake Allure, Homestead Crater, Blue Grotto, Devil's Den), is inland. It gets "Inland
    water: no sea forecast applies." and no days, and no forecast is fetched for it.
  - **Recomputed** when the site has moved more than 100 m since. Deleting a site deletes its
    row (`ON DELETE CASCADE`).
  - **No new dependency.** Vector tiles are protobuf. `outlook/mvt.py` is a small decoder
    (varints, length-delimited fields, the geometry commands of the Mapbox Vector Tile 2.1
    spec), enough for one layer's polygons.
- **Horizon.** Up to 6 days from the site's local today, and only days that every source that
  answered covers for the whole day window. Days 1–3 are `confident`, days 4–6 `less certain`;
  the strip fades the latter.
- **Day window.** 08:00 to 17:00 at the site, in nautical time (UTC offset = longitude / 15,
  rounded, as for the dive sheet's current, ADR 0048). The statistic is the **worst hour**
  in the window, factor by factor: the hour with the highest level, then the highest value.
  A forecast step on 08:00 or 17:00 counts.
- **Sources** (read live on 2026-12-02; each answers a time range in one request):
  - **Waves:** WaveWatch III, `NWW3_Global_Best` on NOAA CoastWatch's ERDDAP (redirects to
    PacIOOS `ww3_global`), 0.5°, hourly, about 6 days ahead. `Thgt` (significant height),
    `Tper` (peak period) and `Tdir` (peak direction, the direction waves come **from**).
    The nearest grid cell that has values.
  - **Wind:** NOAA GFS, `ncep_global` on PacIOOS's ERDDAP (the map's wind particles), 0.5°,
    3-hourly, about 7 days ahead. `ugrd10m`, `vgrd10m` at the nearest grid cell.
  - **Current:** Copernicus Marine's hourly global model (`particles.CURRENTS`, ADR 0047)
    through the toolbox, the nearest water cell within 0.2°, one request for the whole time
    range. Without a Copernicus login it is left out and the answer says so.
  - When a source fails, the outlook still answers with the others and lists what is missing
    and why (as `ocean/conditions.py` does). A day needs at least one factor.
- **Frank's own yardstick.** Forecast waves and current are compared with the largest values in
  `conditions_snapshot` across his logged dives. When the forecast is higher, the reason says
  "rougher than any dive you've logged" (waves, unless they come from land here) or "stronger
  than any dive you've logged" (current). It does not change the level.
- **API.** `GET /api/outlook/sites/<id>` (docs/api.md, "Dive outlook"). Answers are kept per
  site for 3 hours. 404 for an unknown site, 503 when the network is off.
- **Units.** The API sends SI values and unit-free notes ("onshore here"); the browser writes
  each reason line with `static/js/units.js` (wind in knots for imperial, as the wind legend;
  current in knots; waves as depths).
- **UI.** The map's site panel loads the outlook when it opens and shows a strip of one chip per
  day, coloured by level (`--accent`, `--wish`, `--danger`, and a new `--extreme` in
  `base.css`), with the day's label and reasons on hover or tap, and the exposure text
  (`static/js/map/outlook.js`).

## Alternatives

- **A numeric score (0–100) or a traffic light:** Frank asked for "a categorical result based
  off all the forecast inputs, kind of like it's going to be 'sporty' out there".
- **Averaging the day:** a calm morning would hide an afternoon blow; the worst hour is what a
  diver plans around.
- **Exposure in the browser from the map's water mask:** the outlook would need a browser and
  the map zoomed in on the site. Server-side it is computed once and stored.
- **`mapbox-vector-tile` from PyPI:** pulls in protobuf and shapely for what a page of code
  decodes.
- **A coastline dataset (GSHHG, Natural Earth):** a download to manage, and coarse at a reef's
  scale; OpenFreeMap's tiles are already the app's source of water (ADR 0046).
- **Open-Meteo's marine API:** keyless and point-based, but a third aggregator with
  non-commercial terms; the app already reads NOAA, PacIOOS and Copernicus.
- **One set of thresholds without exposure:** Bonaire's west and east coasts get the same
  trade wind and swell; only exposure tells the calm lee from the windward surf.
- **Changing the level for the yardstick:** a log of calm dives would turn every average day
  into a warning; it stays a reason.

## Evidence

- Frank, 2026-12-02: "maybe the 'forecast' feature should really be like a categorical result
  based off all the forecast inputs, kind of like it's going to be 'sporty' out there", and on
  the proposal: "Love this - maybe include the exposure verbosely as well".
- Live, 2026-12-02:
  - `NWW3_Global_Best` info page: `time_coverage_end` 2026-12-08T18:00:00Z, hourly; `Tdir`'s
    standard name is `sea_surface_wave_from_direction_at_variance_spectral_density_maximum`.
    At Bonaire (11.5–12.5 N, 291.5–292 E) every cell had values: Bonaire is not land at
    0.5°. Height 1.5–1.9 m at 6.7–7 s from 63–72°.
  - `ncep_global` info page: `time_coverage_end` 2026-12-09T15:00:00Z, 3-hourly; at Bonaire
    `ugrd10m` ≈ −8.8 m/s (17 kn from the east). ERDDAP took the descending latitude axis in
    either order.
  - Copernicus hourly model, 0.4° box at Bonaire over 7 days: one `open_dataset` in about
    4 s, values in about 1 s, 169 steps, 3 of 25 cells land.
  - OpenFreeMap TileJSON: `water` layer (fields `class`, `brunnel`, `intermittent`), zoom
    0–14. Classes seen at Bonaire: `ocean`, `lake`, `river`, `swimming_pool`. The water layer
    is 2–6 kB of a tile.
- Live check of the outlook: see the stream notes (`.claude/agent-notes/dive-outlook.md`),
  filled in below once run.

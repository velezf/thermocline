# 0043: World Dive Centres is a fifth POI source, one request per press

Status: accepted, 2026-12-01

## Decision

- The **World Dive Centres API** (from TheDiveAPI's developer, on RapidAPI) is the POI source
  `divecentres` (`src/thermocline/pois/divecentres.py`). It uses the bbox endpoint
  `GET /divecentres/gps` and stores dive operators as `dive_shop` POIs.
  - Each shop's description is the operator's agency type and place ("PADI 5 Star Dive Resort ·
    Georgetown, Grand Cayman, Cayman Islands"), and records upsert by the API's id.
  - The same name at the same spot (rounded to 4 decimals) is kept once: "Sunset House" is
    listed under two PADI numbers.
- It uses the same `RAPIDAPI_KEY` as `thediveapi` and joins the default sources when the key is
  set, so **Find dive spots here** asks it on every press (Frank's choice, 2026-12-01).
  - The free plan is 20 requests a **month**, so a press makes exactly one request.
  - A full answer (200 rows) is reported as capped ("zoom in and press again for the rest")
    instead of being split into quarters.
- The two RapidAPI sources share `src/thermocline/pois/rapidapi.py`: the key, the bbox request,
  "used up" (HTTP 429) and "refused" (401/403) errors, the response check, and quota notes.
  - The notes gain `period`: `day` or `month`, from RapidAPI's `x-ratelimit-requests-reset`
    header.
  - The toast says "today" or "this month" accordingly, falling back to each source's free plan
    (`QUOTA_SOURCES` in `static/js/map/placing.js`).
- On the map page the toast also names the kinds that are switched off under Places
  (`hiddenKindsNote` in `placing.js`), e.g. "Dive spots and Wrecks are switched off under
  Places, so some of these aren't drawn."; the toast is then a warning.
- A dive shop's popup on the map has no **Want to dive** button (`poiCanBeASite` in
  `static/js/map/format.js`): a shop is somewhere to dive with, not a dive site.

## Alternatives

- A separate "Find dive shops" button, or asking only when the Dive shops layer is on: offered;
  Frank chose one press for everything.
- Splitting full answers into quarters as `thediveapi` does: up to 5 of the month's 20 requests
  in one press.
- Merging operators across sources (OpenStreetMap shops too): names and positions differ
  between sources, and a wrong merge would hide a real shop.

## Evidence

- Frank, 2026-12-01: "mind as well also use the World Dive Centers API from the same developer
  on rapidAPI - from what I can tell that can help find shops to dive with which fits that
  explore usecase".
- RapidAPI listing, read 2026-12-01 (prices shown without a currency):
  - BASIC: free, 20 requests a month, hard limit.
  - PRO: $5 a month, 2,000 a day, $0.01 each over.
  - ULTRA: $10 a month, unlimited.
  The docs describe `/divecentres?country=` and `/divecentres/gps`, each at most 200 results.
- Live, one request over Grand Cayman: 32 operators with id, agency number, name, place, type,
  latitude and longitude. The headers gave 19 of 20 left and a reset in 2,678,157 s (a month);
  the dive-sites API's reset was 85,552 s (a day).
  `tests/fixtures/pois/divecentres_cayman.json` holds four records trimmed from that response.
- Headless Chrome on a copy of Frank's log, map page over West Bay, Grand Cayman, zoom 12:
  - **Find dive spots here** said "Found 113 dive spots, wrecks and shops here: TheDiveAPI 93,
    World Dive Centres 20. TheDiveAPI: 13 of 20 free requests left today. World Dive Centres:
    18 of 20 free requests left this month. OpenStreetMap did not answer."
  - The dive shops drawn went from 4 to 24.
  - Divetech's popup read "PADI 5 Star Dive Resort · Grand Cayman, Cayman Islands" with no
    Want to dive.
  - No JS errors, and the key absent from the server log.
- Frank, the same day, after a press over the Keys: "it seemed to work (saw the pop up) but i dont
  see the dive spot locations/flags like i did in the caymans". The press had stored 26
  TheDiveAPI dive spots and 108 NOAA/Wikidata wrecks, but his map asked only for
  `kinds=dive_shop,obstruction` (server log): Dive spots and Wrecks were switched off under
  Places in his browser. Headless Chrome with that setting and a stand-in response (no request
  sent) showed the new note.
- Tests:
  - `tests/test_pois_sources.py`: parsing and merging, one request with the RapidAPI headers,
    capped rather than split, the key and a used-up month, the period from the reset header.
  - `tests/test_pois_fetch.py`: in the defaults with a key; 400 without.
  - `tests/js/map-ui/placing.test.mjs`: the monthly wording; `hiddenKindsNote`.
  - `tests/js/map-ui/format.test.mjs`: `poiCanBeASite`.

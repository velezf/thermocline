# 0041: "Find dive spots here" in the Inbox, with TheDiveAPI as a keyed fourth POI source

Status: accepted, 2026-12-01

## Decision

- The Inbox has a **Find dive spots here** button under the search box. It sends the map's
  view to `POST /api/pois/fetch`, then redraws the POI layer and reruns the search, so a site
  name the Divemaster gave is found by the search box offline from then on.
  - It asks only when the view is at most `FIND_SPOTS_MAX_DEG` (4°) across each way, which is
    Overpass's limit (`OVERPASS_MAX_SPAN_DEG`).
  - A toast says what each source found and which did not answer (`findSpotsRequest` and
    `findSpotsSummary` in `static/js/map/placing.js`).
  - Fetching stays explicit and the POI table stays the only thing searched (ADR 0012).
- **TheDiveAPI** (World Scuba Diving Sites API, sold through RapidAPI) is a fourth source,
  `thediveapi` (`src/thermocline/pois/thediveapi.py`). It uses the bbox endpoint
  `GET /divesites/gps` with the key `RAPIDAPI_KEY` from the gitignored `.env`.
  - Without a key it is left out of the default sources; asked for by name without one, it is
    a 400.
  - The endpoint answers at most `PAGE_CAP` (200) sites, so a full answer is split into
    quarters, breadth first, within `MAX_REQUESTS` (5) requests per fetch.
  - Names are HTML-unescaped. Every site is a `divespot` with no depth, and its description is
    the API's place ("Grand Cayman, Cayman Islands"). Records upsert by the API's site id.
  - The key is sent only as a request header and never appears in an error message.

## Alternatives

- TheScubaDirectory: its terms grant use "solely for your own personal, non-commercial use"
  and ban using "automated agents or scripts ... to generate automated searches, requests, or
  queries to the Website" (read 2026-12-01).
- Dive Number (about 25,000 sites): no data API found, and its terms ban scraping.
- scuba-sites.com: closing; Subsurface exports end 31 Dec 2026.
- Querying TheDiveAPI live on every search keystroke: the free plan allows 20 requests a day,
  and its search takes a country, region or town, not a site name.
- Fetching POIs on every map move: ADR 0012's reasons (slow, unfriendly to shared services,
  useless offline).

## Evidence

- Frank, 2026-12-01: "when im logging them I need to find them on the map if the file doesnt
  have built in GPS which my shearwatat does not"; on TheDiveAPI, "id be open to thediveAPI if
  you get price detials".
- RapidAPI listing (read 2026-12-01; prices shown without a currency):
  - BASIC: free, 20 requests a day, hard limit.
  - PRO: $5 a month, 2,000 requests a day, $0.01 each over.
  - ULTRA: $10 a month, unlimited.
  The docs, last updated Oct 2022, describe `/divesites?query=` (a country, region or town of
  5+ letters) and the bbox endpoint, each at most 200 results.
- Live, 2026-12-01: one bbox request over Grand Cayman (-81.45, 19.25, -81.05, 19.40) returned
  200 sites, the cap, including "Holiday Inn Drop-Off" at 19.335523, -81.391675. Frank's own
  site is at 19.3378, -81.3919, about 250 m away. `tests/fixtures/pois/thediveapi_cayman.json`
  holds four records trimmed from that response.
- First live runs of the Overpass and Wikidata sources (ADR 0012 had them unverified), through
  `flask fetch-pois` on Frank's log after a backup:
  - Overpass was "at capacity" (HTTP 502) on the first try for Bonaire, Key Largo and Grand
    Cayman, then answered on retry.
  - Wikidata timed out once (Williston).
  - Stored: OpenStreetMap 112 (67 named dive spots, 40 shops, 5 wrecks), NOAA 43 (unnamed),
    Wikidata 3.
- Headless Chrome on a copy of Frank's log with the key, `/inbox` over George Town:
  - Zoomed out to 5, the button said to zoom in and sent nothing.
  - At zoom 12 it showed "Looking for dive spots…", then "Found 91 dive spots, wrecks and
    shops here: TheDiveAPI 91. OpenStreetMap did not answer." The POIs drawn went from 5 to 96.
  - Searching "holiday" then showed Frank's site and TheDiveAPI's "Holiday Inn Drop-Off".
  - One TheDiveAPI request, no JS errors, and the key absent from the server log.
- Tests:
  - `tests/test_pois_sources.py`: TheDiveAPI parsing, request headers and params, splitting a
    capped answer within the request budget, no request without a key, errors without the key.
  - `tests/test_pois_fetch.py`: default sources only with a key; 400 without one; the key read
    from the environment.
  - `tests/js/map-ui/placing.test.mjs`: the request and the summary.
  - `tests/test_web_pages.py`: the button's mount.

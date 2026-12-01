# 0042: The map shows whether ship tracking works, and finds dive spots with TheDiveAPI's budget in view

Status: accepted, 2026-12-01

## Decision

- **Ship tracking has one state.** `GET /api/ais/status` adds `state`, `last_message_s`,
  `error` and `retry_in_s` (contract: `docs/api.md`, "Live ships"). `ship_state` in
  `src/thermocline/ais/service.py` gives one of:
  - `off`: no key;
  - `idle`: no area watched yet;
  - `connecting`;
  - `retrying`: an attempt failed and nothing has connected since;
  - `waiting`: connected, but no ship message within `LIVE_WINDOW_S` (120 s);
  - `live`.
  The relay (`relay.py`) records when a ship message was last applied, the last failure
  (redacted of the key, cleared once a connection works) and when it will try again.
- **A pill at the top right of the map** (`#ship-status`, beside the inbox badge) shows that
  state: "Ships live · 23", "Ships connecting…", "Ships retrying", "Ships connected", "Ships:
  zoom in", "Ships off". Its tooltip and a click give the reason, for example "AISStream didn't
  answer (TimeoutError: timed out during opening handshake). Trying again in 23 s."
  - The page asks for the status every 10 s while the Ships layer is on and the tab is visible.
  - Turning Ships off hides the pill.
  - The wording is `shipStatusView` in `static/js/map/vessels.js`.
- **Find dive spots here on the map page:** the button is also in the map's Places group. Both
  pages use `wireFindSpots` (`static/js/map/findspots.js`). Its toast says:
  - what each source found;
  - how many TheDiveAPI requests are left today, from RapidAPI's
    `x-ratelimit-requests-remaining`/`-limit` headers;
  - when an area had more sites than one press brings (zoom in for the rest);
  - when today's free requests are used up (HTTP 429);
  - when the key was refused (401/403);
  - which sources did not answer;
  - "Zoom in" when the view is wider than 4°.
  The toast is a warning when anything went wrong, the area was cut short, or 3 or fewer
  requests are left. A source can attach `notes` to its records (`thediveapi.Records`);
  `POST /api/pois/fetch` passes them on, and `flask fetch-pois` prints them.

## Alternatives

- `retrying` only during the pause between attempts: seen live, AISStream's handshake takes
  about 10 s to time out and the pauses are 1–4 s, so a 10 s poll nearly always landed mid-attempt
  and said "connecting" while every attempt was failing.
- Counting TheDiveAPI requests in the app: RapidAPI already reports the count, including
  requests made from its own console, in each response.
- Live updates of the pill over the ship stream: the stream carries vessels, not relay health,
  and a 10 s poll of a cheap endpoint is enough for a status light.
- Fetching dive spots automatically when zoomed in: it would spend the 20 free requests a day
  on panning around.

## Evidence

- Frank, 2026-12-01: "Id also like some kind of indicator if the ship tracking is working";
  "lets add the fetch button to the maps page as well. Probably need temporary popups about its
  behvaior (no more queries left, arc to big, etc)".
- The live server's log the same day: "ais: connection lost: TimeoutError: timed out during
  opening handshake", repeated.
- Headless Chrome on a copy of Frank's log, with both keys:
  - World view: "Ships: zoom in". At Key Largo zoom 10: "Ships connecting…", then "Ships
    retrying", tooltip "AISStream didn't answer (TimeoutError: timed out during opening
    handshake). Trying again in 1 s." / "Trying again now.", matching the server log.
  - Before the fix it stayed "connecting" for 35 s through three timeouts.
  - Ships off hid the pill.
  - The Places button zoomed out said "Zoom in to look for dive spots: the view can be at most
    4° across."
  - Over Key Largo at zoom 12 it said "Found 23 dive spots, wrecks and shops here: NOAA charts
    15, TheDiveAPI 7, Wikidata 1. TheDiveAPI: 15 of 20 free requests left today. OpenStreetMap
    did not answer." (a warning), and the POIs drawn went from 22 to 29.
  - No JS errors, and neither key in the server log.
- Tests:
  - `tests/test_ais_relay.py`: last ship message, last error and retry time; the key never in
    the error.
  - `tests/test_ais_routes.py`: `ship_state`; the status when live, retrying, and retrying
    mid-attempt.
  - `tests/test_pois_sources.py`: requests left, a capped area, used up, refused.
  - `tests/test_pois_fetch.py`: notes passed on.
  - `tests/js/map-ui/vessels.test.mjs`: `shipStatusView`.
  - `tests/js/map-ui/placing.test.mjs`: the summary and tone.
  - `tests/test_web_pages.py`: the pill and toast mounts.

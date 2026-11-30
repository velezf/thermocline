# 0008: Place search and reverse labels via Nominatim, called only from the server

Status: accepted, 2026-11-29. The auto-complete conflict noted below was resolved 2026-11-30
(commit f42ae90): place search runs only on Enter (`planSearch` in `static/js/map/search.js`).

## Decision

`GET /api/geocode` and `GET /api/reverse` proxy the public OpenStreetMap Nominatim
instance (`BASE_URL` in `src/thermocline/api/nominatim.py`). The client:

- sends an identifying `USER_AGENT` on every request;
- serialises requests and waits so there is at most one per `min_interval` (default one
  second) across threads;
- answers repeated queries from a bounded in-memory LRU cache (failures are not cached;
  reverse keys are rounded);
- takes an injectable session, clock and sleep, stored at
  `app.extensions[EXTENSION_KEY]`, so tests run offline.

Search returns the full `display_name` and a `[w, s, e, n]` bbox; reverse returns a short
label (first present of `LABEL_KEYS`) or `null` over open water. Upstream failure is
`502 {"error": "geocoder unavailable: ..."}`; the network gate is ADR 0010.

## Alternatives

- Call Nominatim from the browser: every tab would need its own throttle and cache, and
  the policy's identification and rate limits could not be enforced in one place.
- A commercial geocoder (Google, Mapbox): needs a key and billing for a one-user app.
- Self-hosted Nominatim: a planet import is far too heavy for a personal laptop app.

## Evidence

- Nominatim usage policy (https://operations.osmfoundation.org/policies/nominatim/,
  read 2026-11-29): "an absolute maximum of 1 request per second"; a valid User-Agent
  identifying the application ("stock User-Agents as set by http libraries will not
  do"); "Results must be cached on your side". It also lists client-side
  "Auto-complete search" as unacceptable use.
- Tests in `tests/test_api_geocode.py`: `test_client_throttles_to_one_request_per_second`,
  `test_geocode_caches_repeated_queries`, `test_geocode_failure_is_not_cached`,
  `test_client_cache_is_bounded`, `test_reverse_open_ocean_is_null`.
- NOT verified live: both endpoints were built and tested on handwritten jsonv2
  fixtures (`tests/fixtures/api/`); the `{"error": "Unable to geocode"}` open-water body
  is from general knowledge (`.claude/agent-notes/api.md`).

## Consequences

- The map-ui stream (in progress) calls `/api/geocode` from the picker's search box on
  `input`, debounced (`runSearch` in `static/js/map/inbox.js`). With the server throttle
  and cache that stays within the rate limit, but it is search-as-you-type, which the
  policy's auto-complete clause forbids. Searching only on Enter / an explicit button
  (keeping local site and POI matches live) would comply; to be settled at map-ui merge.

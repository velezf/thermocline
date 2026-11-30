# 0010: One network switch, injectable clients, offline tests; record what was verified live

Status: accepted, 2026-11-29

## Decision

- `NETWORK_ENABLED` (set in `create_app`, `src/thermocline/__init__.py`) gates every
  server-side outbound call. When false, routes that need the network answer
  `503 {"error": "network disabled"}` (contract: `docs/api.md`) and CLI commands exit
  non-zero.
- `tests/conftest.py` turns the switch off and clears `AISSTREAM_API_KEY`; no test
  touches the network.
- Every outbound client is injectable so tests drive it with recorded or handwritten
  responses: Nominatim through `app.extensions[EXTENSION_KEY]`
  (`src/thermocline/api/nominatim.py`), POI sources through `app.config["POIS_SESSION"]`
  (`src/thermocline/pois/fetch.py`), the AIS relay through its `connect` callable
  (`src/thermocline/ais/relay.py`; the relay also never starts when `app.testing`).
- Each stream records in its notes which external calls were verified live and which
  were built from documentation only; fixtures say whether they were recorded or
  handwritten.

## Alternatives

- Mocking `requests` globally (e.g. `responses`): a new dependency, and it would not
  cover the AIS websocket.
- Live integration tests: this build workspace cannot reach most of the hosts, and the
  public services' policies discourage test traffic.

## Evidence: verified live vs fixture-only (as of 2026-11-29)

| Service | Status | Source |
|---|---|---|
| NOAA ENC Direct (wrecks, obstructions) | live; fixtures recorded live | `.claude/agent-notes/pois.md` |
| Overpass API, Wikidata SPARQL | NOT live; handwritten fixtures | same |
| Nominatim search/reverse | NOT live; handwritten fixtures | `.claude/agent-notes/api.md` |
| aisstream.io websocket | NOT live (proxy 403); handwritten fixtures; smoke run showed backoff | `.claude/agent-notes/ais.md` |
| NASA GIBS capabilities, ERDDAP (coastwatch) | live; ERDDAP fixtures recorded (ocean stream, in progress) | ocean `layers.py` docstring, `tests/fixtures/ocean/recorded.json` |
| Copernicus Marine WMTS; WaveWatch III ERDDAP | NOT live; waves fixture handwritten (ocean, in progress) | same, commit `ec266b5` |

## Consequences

- The three injection mechanisms differ per package; a later refactor could unify them,
  but each is covered by its own tests.
- `api/geocode.py` reads the switch with a default of true, the POI and AIS routes with
  a falsy default. `create_app` always sets it, so behaviour is the same today.
- Check order differs: geocode/reverse and AIS `watch` validate input before the gate
  (a bad request is 400 even offline); `POST /api/pois/fetch` checks the gate first.
  The contract does not fix the order.
- First live runs on Frank's Mac should record real Overpass, Wikidata, Nominatim and
  aisstream responses over the handwritten fixtures (the streams' recommended follow-ups).

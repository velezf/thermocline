# 0013: Live ships through a server-side aisstream.io relay, an in-memory store and SSE

Status: accepted, 2026-11-29

## Decision

- One websocket to aisstream.io (`STREAM_URL`, `src/thermocline/ais/relay.py`) runs in a
  daemon thread on the server. The API key (`AISSTREAM_API_KEY`) never leaves the server
  and is redacted from logs. Without a key AIS is disabled (`watch` and `stream` 409).
- Vessels live only in memory (`VesselStore`, `store.py`), keyed by MMSI, and expire
  after `DEFAULT_TTL_S` (override `AIS_TTL_S`). Nothing is written to the database.
- The browser gets vessels as GeoJSON (`GET /api/ais/vessels`) and live updates over
  server-sent events (`GET /api/ais/stream`), which start with a snapshot of known
  vessels so there is no gap between the two. Each client has a bounded queue that
  drops the oldest update on overflow, plus a heartbeat comment.
- One watch area for the whole server (`POST /api/ais/watch`), clamped to
  `AIS_MAX_AREA_DEG2` around its centre; the status echoes the clamped bbox.
- A changed watch area **closes and reconnects** with the new subscription, debounced;
  failures back off exponentially with jitter, capped. The relay starts lazily on the
  first successful watch.

## Alternatives

- Browser connects to aisstream.io directly: exposes the key in page source.
- Polling instead of SSE: more requests and laggier ships; SSE is one long GET that
  `EventSource` reconnects by itself.
- WebSocket from browser to Flask: needs extra dependencies; SSE works on the
  threaded dev server as is.
- Resubscribe on the same connection: aisstream's documentation allows updating the
  subscription in place (at most once per second). Not done, as assigned to the stream;
  reconnecting is simpler to test and the debounce keeps it rare. Revisit if reconnects
  hit the per-IP connection limit.
- Persist vessel tracks: not a logbook feature; memory keeps it simple.

## Evidence

- Protocol and limits (send subscription within 3 s, binary JSON frames, no SLA; 3
  connections per IP, 1 subscription update/s): `relay.py` docstring and
  `.claude/agent-notes/ais.md` (design decisions, known limitations).
- NOT verified live: the workspace proxy refused aisstream.io (403). Message fixtures are
  handwritten from the documentation and the OpenAPI models
  (`tests/fixtures/ais/README.md`); a manual smoke run showed backoff and that the key
  stayed out of the log.
- Tests: `test_api_key_never_reaches_the_browser`, `test_stream_starts_with_known_vessels`,
  `test_watch_clamps_a_huge_area_around_its_centre` (`tests/test_ais_routes.py`);
  `test_bbox_change_reconnects_with_the_new_subscription`,
  `test_bbox_changes_are_debounced`, `test_api_key_never_logged_on_failures`
  (`tests/test_ais_relay.py`).

## Consequences

- The server must run threaded (each SSE client holds a worker thread), as `docs/api.md`
  notes.
- Two browsers watching different areas overwrite each other's watch (contract).
- Speeds pass through in knots (`sog_kn`), the exception noted in ADR 0004.

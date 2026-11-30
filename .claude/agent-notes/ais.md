# Stream: ais

## Preflight
- Objective: live ships layer backed by aisstream.io, relayed through the server so the
  API key never reaches the browser. Contract: `docs/api.md` "Live ships — owner
  thermocline.ais". In-memory only (no tables).
- Worktree: `/home/claude/thermocline/.claude/worktrees/ais`
- Branch: `feat/ais`
- Base commit: `b4905473d2f0c935f08b1a9642277e0cb4430890` (verified: HEAD matched, tree clean)
- May modify: `src/thermocline/ais/`, `tests/test_ais_*.py`, `tests/fixtures/ais/`,
  `.claude/agent-notes/ais.md`
- Validation: `uv run pytest -q`, `uv run ruff check .`

## Stream name
ais

## Branch / Worktree / Base commit
`feat/ais` / `/home/claude/thermocline/.claude/worktrees/ais` /
`b4905473d2f0c935f08b1a9642277e0cb4430890`

## Final commit(s)
- `9736ef1` test(ais): message parsing and vessel store behaviour
- `8e98fb7` feat(ais): parse aisstream messages into a thread-safe vessel store
- `df72efd` test(ais): relay subscription, resubscribe and backoff with a fake websocket
- `675dacc` feat(ais): websocket relay to aisstream.io in a daemon thread
- `c3e5ee7` test(ais): status, watch, vessels and SSE stream routes
- `6031189` feat(ais): status, watch, vessels and SSE stream routes
- (this notes commit)

## Objective
Live ships layer: aisstream.io websocket consumed server-side, in-memory vessel store,
`/api/ais/{status,watch,vessels,stream}` per `docs/api.md`. API key never sent to clients.

## Files changed
- `src/thermocline/ais/__init__.py`: `init_app(app)` (store + `AisService` in
  `app.extensions["ais"]`, registers blueprint)
- `src/thermocline/ais/messages.py`: `parse_message()` -> `Update(mmsi, fields)`
- `src/thermocline/ais/store.py`: `VesselStore`, `Subscriber`, `in_bbox`
- `src/thermocline/ais/relay.py`: `Relay`, `subscription_message`, `STREAM_URL`
- `src/thermocline/ais/service.py`: `AisService`, `parse_bbox`, `clamp_bbox`
- `src/thermocline/ais/routes.py`: blueprint `/api/ais`
- `tests/test_ais_messages.py`, `tests/test_ais_store.py`, `tests/test_ais_relay.py`,
  `tests/test_ais_routes.py`, `tests/fixtures/ais/*.json` (+ README)

## Tests and checks run
- RED runs: each new test file failed on NotImplementedError / 404 before implementation.
- `uv run pytest -q` -> 80 passed (6 pre-existing + 74 ais)
- `uv run ruff check .` -> All checks passed
- Relay + store tests run 15x in a loop: 15/15 green (no flakiness seen).
- Manual smoke: `AISSTREAM_API_KEY=dummy uv run flask --app thermocline run --port 8799`
  (threaded dev server). status/watch/vessels/stream answered; watch of a 40x40 deg box
  clamped to `[-82.5,17.5,-77.5,22.5]`; relay attempted the upstream, the workspace proxy
  refused it (HTTP 403), relay backed off and retried, server stayed responsive; the key
  did not appear in the log.

## Design decisions
- Parsing accepts PositionReport, StandardClassBPositionReport,
  ExtendedClassBPositionReport (position + name/type), ShipStaticData and
  StaticDataReport (Class B msg 24: part A name, part B ship type; dive boats are mostly
  Class B). These five are sent as `FilterMessageTypes`.
- Position from `Message.<Type>.Latitude/Longitude`, falling back to MetaData
  `latitude`/`longitude` (live stream casing) or `Latitude`/`Longitude` (documentation
  example casing). AIS sentinels become null: heading 511, COG 360, SOG 102.3, type 0;
  lat 91/lon 181 or `Valid: false` drops the message. Names: '@' padding and spaces
  stripped; an empty MetaData ShipName never wipes a known name.
- `updated` = server receive time (ISO 8601 UTC, `Z`), not MetaData `time_utc`; expiry
  (30 min) uses the same clock. Static-only vessels are kept but not listed/published
  until they report a position.
- Fan-out: per-client `deque(maxlen=AIS_QUEUE_SIZE)` + Condition; overflow drops the
  oldest and counts `dropped`.
- Relay: one connection; subscription sent immediately after connect; bbox change ->
  close and reconnect with the new subscription (as assigned), debounced 1 s; failures
  -> backoff 1,2,4..60 s + up to 1 s jitter, reset after a connection that delivered
  data; backoff is interruptible only by stop. `connect(url)` injectable (default
  `websockets.asyncio.client.connect`, permessage-deflate). Errors redact the key.
- Antimeridian: bbox with west > east accepted; subscription split into two boxes;
  store queries wrap.
- Watch clamps to `AIS_MAX_AREA_DEG2` (default 25 deg^2) around the centre, keeping
  aspect ratio; the status `bbox` is the clamped one. Order of checks: no key -> 409,
  bad bbox -> 400, `NETWORK_ENABLED` false -> 503.
- Relay starts lazily on first successful watch, only with a key and not `app.testing`;
  `atexit` stops it.
- SSE: `retry: 5000`, then a snapshot of known vessels as `vessel` events (so the client
  has no race between GET vessels and the stream), then live updates; `: heartbeat`
  comment every 15 s (`AIS_SSE_HEARTBEAT_S`). Unsubscribe in the generator's `finally`
  and via `call_on_close` (covers a response that was never iterated).
- **The server must run threaded**: each SSE client holds one worker thread. The Flask
  dev server is threaded by default; a production WSGI server needs threads/gevent.
- Without a key, `/api/ais/stream` returns the same 409 as watch (not specified by the
  contract; EventSource should not be opened when status.enabled is false).

## Assumptions
- MetaData live-stream keys are lowercase `latitude`/`longitude`/`time_utc` (from memory
  of the live feed; the docs page example shows `Latitude`/`Longitude`). Both handled.
- Service error frames look like `{"error": "..."}` (not documented); logged, ignored.

## Known limitations
- NOT verified live: the aisstream.io websocket (blocked by the workspace proxy). All
  message fixtures are handwritten from the docs page and the OpenAPI models.
- One watch area for the whole server (contract): two browsers watching different areas
  overwrite each other.
- A static-data message refreshes a vessel's expiry even if its position is older.
- Docs say a subscription may be updated in place on the same connection (max 1/s);
  this relay reconnects instead, as assigned.
- The docs page no longer calls the service "beta"; it says "no SLA or uptime
  guarantee, and events are not durably replayed". Limits: 3 subscribed connections per
  account, 3 open connections per IP, 1 subscription update/s.

## Unresolved issues
None requiring shared-file changes. Optional contract clarifications for `docs/api.md`
(orchestrator's call): stream returns 409 without a key; stream begins with a snapshot
of known vessels; watch clamps the area and echoes the clamped bbox; watch returns 503
when `NETWORK_ENABLED` is false; `updated` is an ISO 8601 UTC string.

## Recommended follow-up
- Frontend layer (another stream): poll `/api/ais/status`, POST `/api/ais/watch` on
  map moveend (debounced), open `EventSource('/api/ais/stream')` only when enabled,
  upsert features by `properties.mmsi`, rotate icons by `heading_deg ?? cog_deg`.
- Try a live session with a real key and record a few frames into
  `tests/fixtures/ais/` to confirm MetaData casing.
- Consider in-place resubscription on the same connection (rate-limited to 1/s).

## Final stream state
COMPLETED

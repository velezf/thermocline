# 0009: Everything under `/api/` answers errors in JSON; pages keep HTML errors

Status: accepted, 2026-11-29

## Decision

Every error from a path starting with `/api/` is JSON, `{"error": "<message>"}` with a
4xx/5xx status, optionally with extra keys (the `nearby` list of a 409, the per-source
`errors` of a POI fetch). Two layers enforce it:

- each feature blueprint turns its own exceptions into that shape (for example
  `ApiError` in `src/thermocline/api/blueprint.py`);
- an app-wide 404/405 handler in `create_app` (`src/thermocline/__init__.py`) covers
  routing errors that never reach a blueprint, such as `/api/dives/not-a-number` or a
  wrong method, and leaves non-API paths with Flask's HTML error pages.

## Alternatives

- Blueprint handlers only: routing-level 404/405 happen before any blueprint is chosen,
  so they came back as HTML (the api stream recorded this as a known limitation).
- JSON errors for every path: the HTML pages (`/`, `/inbox`, `/logbook`, ...) are
  opened by people, who should see a page, not JSON.
- Content negotiation on `Accept`: `fetch` callers send `*/*` by default, so it would
  not reliably pick JSON.

## Evidence

- Contract: `docs/api.md` ("Errors are JSON ...").
- The gap: `.claude/agent-notes/api.md`, known limitations and recommended follow-up;
  fixed by the integrator in `e4fbb34` ("/api/ routing errors return JSON, pages keep
  HTML").
- Tests in `tests/test_app.py`: `test_unknown_api_route_returns_json_404`,
  `test_wrong_method_on_api_returns_json_405`, `test_unknown_page_stays_html`.

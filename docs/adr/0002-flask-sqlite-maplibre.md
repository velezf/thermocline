# 0002: Flask + SQLite + MapLibre, run locally

Status: accepted, 2026-11-29

## Decision

A local Flask app (served on `DEFAULT_PORT`) with a single SQLite file in `instance/`,
and a MapLibre GL JS front end loaded from a CDN, no JS build step. Feature packages plug
in through `init_app(app)` (see `FEATURES`). Ocean layers are raster tiles fetched by the
browser straight from NASA GIBS / Copernicus Marine (no key); services that need a key
or rate limiting (aisstream.io, Nominatim) are called only from the server.

## Alternatives

- Native iOS app: offline logging on the boat, but far more work; revisit if wanted.
- Leaflet: simpler, but MapLibre handles many raster overlays and smooth zoom better.

## Evidence

Frank's stack (learning Python/Flask), the 2026-11-29 planning conversation.

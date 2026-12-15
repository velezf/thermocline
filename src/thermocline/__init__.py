"""Thermocline: a private, map-first dive log.

Feature packages plug in through ``FEATURES``: each listed module, if it exists,
exposes ``init_app(app)`` and registers its own blueprint and CLI commands. That
keeps this factory out of every feature branch's diff.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
from pathlib import Path

from flask import Flask, request, send_from_directory

from . import db

# Default port: chosen to avoid 5000 (macOS AirPlay Receiver) and 8000/8080.
DEFAULT_PORT = 8787

# How long browsers may keep /favicon.ico before asking again (a week).
FAVICON_MAX_AGE_S = 7 * 24 * 3600
# What every response tells the browser (docs/api.md): take the declared content type as it
# is, never show a page inside another site's frame, and send other sites only this site's
# origin, never the path. HSTS is Caddy's (deploy/Caddyfile): it belongs to the TLS end.
BROWSER_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}

FEATURES = (
    # First: its sign-in check runs before every other feature's request hooks (ADR 0055).
    "thermocline.auth",
    "thermocline.backup",
    "thermocline.importers.cli",
    "thermocline.api",
    "thermocline.web",
    "thermocline.ocean",
    "thermocline.pois",
    "thermocline.ais",
    "thermocline.logbook",
    "thermocline.buddies",
    "thermocline.export",
    "thermocline.outlook",
)


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader (KEY=VALUE lines); real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def create_app(test_config: dict | None = None) -> Flask:
    repo_root = Path(__file__).resolve().parents[2]
    # Flask's default for a src-layout package would be src/instance; keep data at the root.
    app = Flask(__name__, instance_path=str(repo_root / "instance"), instance_relative_config=True)
    if test_config is None:
        _load_dotenv(repo_root / ".env")

    app.config.from_mapping(
        DATABASE=str(Path(app.instance_path) / "thermocline.sqlite3"),
        REPO_ROOT=str(repo_root),
        LIBDC_PATH=os.environ.get("THERMOCLINE_LIBDC") or None,
        AISSTREAM_API_KEY=os.environ.get("AISSTREAM_API_KEY") or None,
        # TheDiveAPI's dive sites through RapidAPI (POI source "thediveapi", ADR 0041).
        RAPIDAPI_KEY=os.environ.get("RAPIDAPI_KEY") or None,
        # Copernicus Marine account for current particles (ADR 0045); the toolbox's own names.
        COPERNICUSMARINE_SERVICE_USERNAME=os.environ.get("COPERNICUSMARINE_SERVICE_USERNAME")
        or None,
        COPERNICUSMARINE_SERVICE_PASSWORD=os.environ.get("COPERNICUSMARINE_SERVICE_PASSWORD")
        or None,
        # Network calls to ocean/POI/AIS services; tests turn this off.
        NETWORK_ENABLED=True,
    )
    if test_config:
        app.config.update(test_config)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    db.init_app(app)

    for name in FEATURES:
        if importlib.util.find_spec(name.rsplit(".", 1)[0]) is None:
            continue
        if importlib.util.find_spec(name) is None:
            continue
        module = importlib.import_module(name)
        module.init_app(app)

    # After the features: migrating an older database needs the backup feature first.
    db.upgrade(app)

    @app.after_request
    def browser_headers(response):
        # On every answer (docs/api.md): pages, JSON, static files and errors alike. A route
        # that sets one of these itself keeps its own value.
        for name, value in BROWSER_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.errorhandler(404)
    @app.errorhandler(405)
    def http_error(err):
        # API callers always get JSON (docs/api.md); pages keep Flask's HTML error.
        if request.path.startswith("/api/"):
            return {"error": err.description}, err.code
        return err

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    # Browsers ask for /favicon.ico on their own (a JSON page has no <link>); pages link the SVG
    # too (templates/base.html). The artwork is static/icons/thermocline.svg.
    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(
            Path(app.static_folder) / "icons",
            "favicon-32.png",
            mimetype="image/png",
            max_age=FAVICON_MAX_AGE_S,
        )

    return app

"""Dive outlook (owner of the routes in docs/api.md, "Dive outlook"; ADR 0050): a call per
day for each site, from forecast wind, waves and current judged against the site's exposure.
Plugs in through ``init_app(app)``.

Config (all optional): ``OUTLOOK_CACHE_S`` (how long an answer is kept per site, default
3 hours), ``OUTLOOK_RETRY_S`` (how long an answer with a failed source is kept, default
10 minutes), ``OUTLOOK_CMEMS_SERIES`` (replaces the Copernicus time-range reader, for
tests). HTTP goes through the ocean package's session (``OCEAN_HTTP_SESSION``).
"""

from __future__ import annotations

from flask import Flask


def init_app(app: Flask) -> None:
    from .routes import bp
    from .service import OutlookCache

    app.extensions["outlook_cache"] = OutlookCache()
    app.register_blueprint(bp)

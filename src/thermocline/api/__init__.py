"""Dives, sites and settings JSON API (owner of those routes in ``docs/api.md``)."""

from __future__ import annotations

from flask import Flask

from .blueprint import bp


def init_app(app: Flask) -> None:
    from . import areas, dives, geocode, sites, view  # noqa: F401  (modules register routes on bp)

    app.register_blueprint(bp)

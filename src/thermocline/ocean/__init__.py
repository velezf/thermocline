"""Ocean layers and conditions (owner of the routes in docs/api.md, "Ocean layers and
conditions"). Plugs in through ``init_app(app)``."""

from __future__ import annotations

from flask import Flask


def init_app(app: Flask) -> None:
    from .routes import bp

    app.register_blueprint(bp)

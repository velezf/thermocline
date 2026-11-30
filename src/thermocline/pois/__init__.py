"""Points of interest (dive spots, wrecks, obstructions, dive shops) from open data.

Routes and the CLI command are specified in docs/api.md ("Points of interest").
"""

from __future__ import annotations

from flask import Flask


def init_app(app: Flask) -> None:
    """Register the POI blueprint and the ``fetch-pois`` CLI command."""
    from .cli import fetch_pois_command
    from .routes import bp

    app.register_blueprint(bp)
    app.cli.add_command(fetch_pois_command)

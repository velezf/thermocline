"""Ocean layers and conditions (owner of the routes in docs/api.md, "Ocean layers and
conditions"). Plugs in through ``init_app(app)``: the blueprint and the
``capture-conditions`` CLI command.

Config (all optional): ``OCEAN_HTTP_SESSION`` (a requests-like session to use instead
of a real one), ``OCEAN_REQUEST_DELAY_S`` (pause between ERDDAP requests, default 0.25),
``OCEAN_CAPTURE_DELAY_S`` (pause between dives in the CLI, default 1.0).
"""

from __future__ import annotations

from flask import Flask


def init_app(app: Flask) -> None:
    from .cli import capture_conditions_command
    from .particles import FieldCache
    from .routes import bp

    app.extensions["ocean_particles"] = FieldCache()
    app.register_blueprint(bp)
    app.cli.add_command(capture_conditions_command)

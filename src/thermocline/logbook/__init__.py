"""Logbook, journal and trips: the record side of thermocline.

Routes and shapes: docs/api.md, section "Logbook, journal, trips". This package writes
only the ``trip`` table and ``dive.trip_id`` (through the trips API); it reads the rest.
"""

from __future__ import annotations

from flask import Flask


def init_app(app: Flask) -> None:
    from . import pages, trips

    app.register_blueprint(trips.bp)
    app.register_blueprint(pages.bp)

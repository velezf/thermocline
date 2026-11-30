"""Logbook, journal, trips and courses: the record side of thermocline.

Routes and shapes: docs/api.md, section "Logbook, journal, trips, courses, sites". This package
writes only the ``trip`` table and ``dive.trip_id`` (through the trips API) and the
``course`` and ``course_dive`` tables (through the courses API); it reads the rest.
"""

from __future__ import annotations

from flask import Flask


def init_app(app: Flask) -> None:
    from . import courses, pages, trips

    app.register_blueprint(trips.bp)
    app.register_blueprint(courses.bp)
    app.register_blueprint(pages.bp)

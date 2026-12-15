"""Buddies (ADR 0057): mutual connections between accounts, and the dives they share.

Routes and shapes: docs/api.md, section "Buddies". This package writes the ``buddy`` and
``dived_with`` tables and the ``dive_audience`` setting, and ``dive.audience`` for all of an account's dives at once (one
dive's is a field of the dives API). What one account may see of another's is decided in
``access.py`` alone, and only this package's routes answer with someone else's dive.
"""

from __future__ import annotations

from flask import Flask


def init_app(app: Flask) -> None:
    from . import routes

    app.register_blueprint(routes.bp)

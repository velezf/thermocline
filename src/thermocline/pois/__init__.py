"""Points of interest (dive spots, wrecks, obstructions, dive shops) from open data."""

from __future__ import annotations

from flask import Flask


def init_app(app: Flask) -> None:
    """Register the POI blueprint and CLI commands (not yet implemented)."""

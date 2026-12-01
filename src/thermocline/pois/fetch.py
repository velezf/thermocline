"""Fetch POIs from the sources (open data, and TheDiveAPI with a key) into the local table."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from flask import current_app

from . import divecentres, noaa, osm, store, thediveapi, wikidata
from .bbox import BboxError, parse_bbox
from .http import SourceError, make_session
from .store import Bbox

SOURCES = {
    "osm": osm.fetch,
    "noaa": noaa.fetch,
    "wikidata": wikidata.fetch,
    "thediveapi": thediveapi.fetch,
    "divecentres": divecentres.fetch,
}
# Sources that need a key, and the config setting that holds it.
NEEDS_KEY = {"thediveapi": "RAPIDAPI_KEY", "divecentres": "RAPIDAPI_KEY"}


def available_sources() -> list[str]:
    """The default sources: every source whose key (if it needs one) is set."""
    return [n for n in SOURCES if n not in NEEDS_KEY or current_app.config.get(NEEDS_KEY[n])]


class NetworkDisabled(RuntimeError):
    pass


class InvalidRequest(ValueError):
    """The bbox or source list is unusable; nothing was fetched."""


def validate(raw_bbox, sources: Sequence[str] | None) -> tuple[Bbox, list[str]]:
    """Check the request before any network call. Raises ``InvalidRequest``."""
    if sources is None:
        sources = available_sources()
    if isinstance(sources, str) or not all(isinstance(s, str) for s in sources):
        raise InvalidRequest("sources must be a list of source names")
    unknown = sorted(set(sources) - set(SOURCES))
    if unknown:
        raise InvalidRequest(f"unknown sources: {', '.join(unknown)}")
    for name in sources:
        if name in NEEDS_KEY and not current_app.config.get(NEEDS_KEY[name]):
            raise InvalidRequest(f"{name} needs {NEEDS_KEY[name]} in .env")
    try:
        bbox = parse_bbox(raw_bbox, allow_antimeridian=False)
        if "osm" in sources:
            osm.check_bbox(bbox)
    except BboxError as exc:
        raise InvalidRequest(str(exc)) from exc
    return bbox, list(dict.fromkeys(sources))


def session():
    """The injected session (``POIS_SESSION`` config, used by tests) or a real one."""
    return current_app.config.get("POIS_SESSION") or make_session()


def run(
    conn: sqlite3.Connection, bbox: Bbox, sources: Sequence[str], http=None
) -> tuple[dict[str, int], dict[str, str], dict[str, dict]]:
    """Fetch each source independently; one failure never stops the others.

    Returns ``(fetched counts, errors, notes)`` keyed by source name; ``notes`` holds what a
    source reported beyond its records (the RapidAPI sources: requests left, a capped area).
    """
    if not current_app.config.get("NETWORK_ENABLED"):
        raise NetworkDisabled("network disabled")
    http = http or session()
    fetched: dict[str, int] = {}
    errors: dict[str, str] = {}
    notes: dict[str, dict] = {}
    for name in sources:
        try:
            records = SOURCES[name](bbox, http)
        except (SourceError, BboxError) as exc:
            errors[name] = str(exc)
            continue
        except Exception as exc:  # a parser bug in one source must not sink the rest
            current_app.logger.exception("POI source %s failed", name)
            errors[name] = f"{type(exc).__name__}: {exc}"
            continue
        fetched[name] = store.upsert(conn, records)
        if getattr(records, "notes", None):
            notes[name] = records.notes
    return fetched, errors, notes

"""TheDiveAPI's World Scuba Diving Sites API, sold through RapidAPI (ADR 0041).

Named dive sites with coordinates in a bbox (``GET /divesites/gps``). It needs the
RapidAPI key ``RAPIDAPI_KEY`` (gitignored ``.env``); without one the source is left out of
the defaults. The endpoint answers at most ``PAGE_CAP`` sites, so a full answer is split
into quarters and asked again, breadth first, with at most ``MAX_REQUESTS`` requests per
fetch: the free plan allows 20 a day. Names arrive HTML-escaped ("Ron&#039;s Wall"). There
is no depth, and every site is a ``divespot``.
"""

from __future__ import annotations

import html

from flask import current_app, has_app_context

from .http import SourceError, request_json
from .store import Bbox

HOST = "world-scuba-diving-sites-api.p.rapidapi.com"
URL = f"https://{HOST}/divesites/gps"
PAGE_CAP = 200
MAX_REQUESTS = 5


def parse(payload) -> list[dict]:
    if not isinstance(payload, dict):
        raise SourceError("thediveapi: unexpected response")
    if payload.get("success") is False:
        raise SourceError(f"thediveapi: {payload.get('error') or 'request failed'}")
    rows = payload.get("data")
    if not isinstance(rows, list):
        raise SourceError("thediveapi: unexpected response (no list of sites)")
    records = []
    for row in rows:
        try:
            lat, lon = float(row["latitude"]), float(row["longitude"])
            ref = str(row["id"])
        except (KeyError, TypeError, ValueError):
            continue
        name = html.unescape(row.get("name") or "").strip() or None
        records.append(
            {
                "kind": "divespot",
                "name": name,
                "lat": lat,
                "lon": lon,
                "depth_m": None,
                "description": html.unescape(row.get("location") or row.get("region") or ""),
                "url": None,
                "source": "thediveapi",
                "source_ref": ref,
            }
        )
    return records


def _quarters(bbox: Bbox) -> list[Bbox]:
    w, s, e, n = bbox
    mx, my = round((w + e) / 2, 6), round((s + n) / 2, 6)
    return [(w, s, mx, my), (mx, s, e, my), (w, my, mx, n), (mx, my, e, n)]


def _ask(session, key: str, bbox: Bbox) -> dict:
    w, s, e, n = bbox
    return request_json(
        session,
        "GET",
        URL,
        headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": HOST},
        params={"southWestLat": s, "southWestLng": w, "northEastLat": n, "northEastLng": e},
        timeout=30,
    )


def fetch(bbox: Bbox, session, key: str | None = None) -> list[dict]:
    if key is None and has_app_context():
        key = current_app.config.get("RAPIDAPI_KEY")
    if not key:
        raise SourceError("thediveapi: set RAPIDAPI_KEY in .env")
    found: dict[str, dict] = {}
    w, s, e, n = bbox
    queue: list[Bbox] = [(w, s, e, n)]
    asked = 0
    while queue and asked < MAX_REQUESTS:
        box = queue.pop(0)
        payload = _ask(session, key, box)
        asked += 1
        records = parse(payload)
        for record in records:
            found.setdefault(record["source_ref"], record)
        if len(payload["data"]) >= PAGE_CAP:
            queue.extend(_quarters(box))
    return list(found.values())

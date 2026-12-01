"""TheDiveAPI's World Scuba Diving Sites API, sold through RapidAPI (ADR 0041).

Named dive sites with coordinates in a bbox (``GET /divesites/gps``). It needs the
RapidAPI key ``RAPIDAPI_KEY`` (gitignored ``.env``); without one the source is left out of
the defaults. The endpoint answers at most ``PAGE_CAP`` sites, so a full answer is split
into quarters and asked again, breadth first, with at most ``MAX_REQUESTS`` requests per
fetch: the free plan allows 20 a day. Names arrive HTML-escaped ("Ron&#039;s Wall"). There
is no depth, and every site is a ``divespot``. The records carry ``notes`` (``rapidapi.py``):
requests left (RapidAPI's rate-limit headers) and whether the area had more than one fetch
brings. The request, the key and quota handling are shared with ``divecentres``.
"""

from __future__ import annotations

import html

from . import rapidapi
from .rapidapi import PAGE_CAP, Records
from .store import Bbox

SOURCE = "thediveapi"
HOST = "world-scuba-diving-sites-api.p.rapidapi.com"
PATH = "/divesites/gps"
MAX_REQUESTS = 5


def parse(payload) -> list[dict]:
    records = []
    for row in rapidapi.rows(payload, SOURCE):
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
                "source": SOURCE,
                "source_ref": ref,
            }
        )
    return records


def _quarters(bbox: Bbox) -> list[Bbox]:
    w, s, e, n = bbox
    mx, my = round((w + e) / 2, 6), round((s + n) / 2, 6)
    return [(w, s, mx, my), (mx, s, e, my), (w, my, mx, n), (mx, my, e, n)]


def fetch(bbox: Bbox, session, key: str | None = None) -> Records:
    key = rapidapi.api_key(key, SOURCE)
    found: dict[str, dict] = {}
    w, s, e, n = bbox
    queue: list[Bbox] = [(w, s, e, n)]
    asked = 0
    headers: dict = {}
    while queue and asked < MAX_REQUESTS:
        box = queue.pop(0)
        payload, headers = rapidapi.ask_bbox(
            session, key, host=HOST, path=PATH, source=SOURCE, bbox=box
        )
        asked += 1
        for record in parse(payload):
            found.setdefault(record["source_ref"], record)
        if len(payload["data"]) >= PAGE_CAP:
            queue.extend(_quarters(box))
    result = Records(found.values())
    # capped: boxes still full when the request budget ran out
    result.notes = rapidapi.quota_notes(headers, capped=bool(queue))
    return result

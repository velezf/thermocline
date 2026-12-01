"""World Dive Centres API (TheDiveAPI's developer, on RapidAPI): dive operators in a bbox
(``GET /divecentres/gps``), stored as ``dive_shop`` POIs (ADR 0043).

The same ``RAPIDAPI_KEY`` as ``thediveapi``. The free plan allows 20 requests a month, so a
fetch makes exactly one request; a full answer (``PAGE_CAP`` rows) is reported as capped
("zoom in for the rest") rather than split. Some operators are listed twice under two agency
numbers at the same spot ("Sunset House"); those are kept once.
"""

from __future__ import annotations

import html

from . import rapidapi
from .rapidapi import PAGE_CAP, Records
from .store import Bbox

SOURCE = "divecentres"
HOST = "world-dive-centres-api.p.rapidapi.com"
PATH = "/divecentres/gps"


def parse(payload) -> list[dict]:
    records = []
    seen = set()
    for row in rapidapi.rows(payload, SOURCE):
        try:
            lat, lon = float(row["latitude"]), float(row["longitude"])
            ref = str(row["id"])
        except (KeyError, TypeError, ValueError):
            continue
        name = html.unescape(row.get("name") or "").strip() or None
        place = (name or "").lower(), round(lat, 4), round(lon, 4)
        if name and place in seen:
            continue
        seen.add(place)
        what = [html.unescape(str(row.get(k) or "")).strip() for k in ("type", "location")]
        records.append(
            {
                "kind": "dive_shop",
                "name": name,
                "lat": lat,
                "lon": lon,
                "depth_m": None,
                "description": " · ".join(w for w in what if w),
                "url": None,
                "source": SOURCE,
                "source_ref": ref,
            }
        )
    return records


def fetch(bbox: Bbox, session, key: str | None = None) -> Records:
    key = rapidapi.api_key(key, SOURCE)
    payload, headers = rapidapi.ask_bbox(
        session, key, host=HOST, path=PATH, source=SOURCE, bbox=bbox
    )
    result = Records(parse(payload))
    result.notes = rapidapi.quota_notes(
        headers, capped=len(rapidapi.rows(payload, SOURCE)) >= PAGE_CAP
    )
    return result

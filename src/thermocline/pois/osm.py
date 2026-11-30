"""OpenStreetMap dive spots and dive centres via the Overpass API.

Tagging follows https://wiki.openstreetmap.org/wiki/Tag:sport%3Dscuba_diving:
dive spots carry ``sport=scuba_diving`` (+ ``scuba_diving:divespot=yes``) on a physical
feature; dive centres are ``amenity=dive_centre``, shops ``shop=scuba_diving``.
"""

from __future__ import annotations

import re

from .bbox import OVERPASS_MAX_SPAN_DEG, BboxError, span
from .http import SourceError, request_json
from .store import Bbox

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
QUERY_TIMEOUT_S = 60
FEET = 0.3048

# sport=scuba_diving on these (without divespot=yes) is a facility, not a dive spot.
_FACILITY_KEYS = ("club", "office", "building", "craft")
_FACILITY_LEISURE = ("swimming_pool", "sports_centre", "fitness_centre", "sports_hall")

_DEPTH = re.compile(
    r"(-?\d+(?:[.,]\d+)?)\s*(m|metres?|meters?|ft|feet|foot|')?", re.IGNORECASE
)


def build_query(bbox: Bbox) -> str:
    west, south, east, north = bbox
    area = f"({south},{west},{north},{east})"
    return (
        f"[out:json][timeout:{QUERY_TIMEOUT_S}];\n"
        "(\n"
        f'  nwr["sport"="scuba_diving"]{area};\n'
        f'  nwr["amenity"="dive_centre"]{area};\n'
        f'  nwr["shop"="scuba_diving"]{area};\n'
        ");\n"
        "out center tags;\n"
    )


def parse_depth(raw: str | None) -> float | None:
    """Metres from free-form tag values: '30', '30 m', '100 ft', "60'" ('12;40' -> 12)."""
    match = _DEPTH.search(raw or "")
    if not match:
        return None
    value = float(match.group(1).replace(",", "."))
    unit = (match.group(2) or "m").lower()
    return value * FEET if unit in ("ft", "feet", "foot", "'") else value


def _kind(tags: dict) -> str | None:
    if tags.get("amenity") == "dive_centre" or tags.get("shop") == "scuba_diving":
        return "dive_shop"
    if tags.get("sport") != "scuba_diving":
        return None
    divespot = tags.get("scuba_diving:divespot") == "yes"
    is_facility = any(k in tags for k in _FACILITY_KEYS) or (
        tags.get("leisure") in _FACILITY_LEISURE
    )
    if not divespot and is_facility:
        return None
    return "wreck" if tags.get("historic") == "wreck" else "divespot"


def _position(element: dict) -> tuple[float, float] | None:
    if "lat" in element and "lon" in element:
        return element["lat"], element["lon"]
    center = element.get("center")
    if center and "lat" in center and "lon" in center:
        return center["lat"], center["lon"]
    return None


def parse(payload: dict) -> list[dict]:
    records = []
    for element in payload.get("elements", []):
        tags = element.get("tags") or {}
        kind = _kind(tags)
        pos = _position(element)
        if kind is None or pos is None:
            continue
        ref = f"{element['type']}/{element['id']}"
        description = [tags["description"]] if tags.get("description") else []
        if kind == "dive_shop":
            website = tags.get("website") or tags.get("contact:website")
            if website:
                description.append(website)
        depth = parse_depth(
            tags.get("scuba_diving:maxdepth") or tags.get("scuba_diving:depth")
        )
        records.append(
            {
                "kind": kind,
                "name": tags.get("name") or tags.get("name:en") or None,
                "lat": pos[0],
                "lon": pos[1],
                "depth_m": depth,
                "description": "\n".join(description),
                "url": f"https://www.openstreetmap.org/{ref}",
                "source": "osm",
                "source_ref": ref,
            }
        )
    return records


def check_bbox(bbox: Bbox) -> None:
    lon_span, lat_span = span(bbox)
    if lon_span > OVERPASS_MAX_SPAN_DEG or lat_span > OVERPASS_MAX_SPAN_DEG:
        raise BboxError(
            f"bbox too large for Overpass (max {OVERPASS_MAX_SPAN_DEG:g} x "
            f"{OVERPASS_MAX_SPAN_DEG:g} degrees)"
        )


def fetch(bbox: Bbox, session) -> list[dict]:
    check_bbox(bbox)
    payload = request_json(session, "POST", OVERPASS_URL, data={"data": build_query(bbox)})
    remark = payload.get("remark") or ""
    if "error" in remark.lower():
        raise SourceError(f"overpass: {remark}")
    return parse(payload)

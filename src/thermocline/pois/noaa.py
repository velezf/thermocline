"""NOAA Office of Coast Survey wrecks and obstructions (US waters) from ENC Direct.

AWOIS and the old ``public_wrecks`` service are retired; NOAA points to ENC Direct to
GIS, whose ArcGIS REST map services expose S-57 ENC features per scale band. Layer ids
and fields were read live from
``https://encdirect.noaa.gov/arcgis/rest/services/encdirect/<service>/MapServer/layers``
on 2026-11-29 (layer ids differ between bands). Attributes are S-57: ``OBJNAM`` object
name, ``CATWRK``/``CATOBS`` category, ``VALSOU`` value of sounding (metres in NOAA ENCs),
``WATLEV`` water level code, ``INFORM`` information text, ``DSNM`` source ENC cell,
``SORDAT`` source date.
"""

from __future__ import annotations

import math

from .bbox import BboxError
from .http import SourceError, request_json
from .store import Bbox

BASE_URL = "https://encdirect.noaa.gov/arcgis/rest/services/encdirect"

# (service, layer id, kind, category field). The approach band (1:50k-1:150k) is the
# most detailed offshore; the coastal band (1:150k-1:600k) covers further out.
LAYERS = (
    ("enc_approach", 39, "wreck", "CATWRK"),       # Approach.Wreck_point
    ("enc_approach", 36, "obstruction", "CATOBS"),  # Approach.Obstruction_point
    ("enc_coastal", 33, "wreck", "CATWRK"),        # Coastal.Wreck_point
    ("enc_coastal", 30, "obstruction", "CATOBS"),   # Coastal.Obstruction_point
)
PAGE_SIZE = 1000  # the services' maxRecordCount
MAX_PAGES = 50
MERGE_DISTANCE_M = 30.0  # the same wreck charted in several cells/bands

# CATWRK/CATOBS are 30/25-character fields, so long S-57 labels arrive truncated.
_CATEGORY_FULL = {
    "wreck showing any portion of h": "wreck showing any portion of hull or superstructure",
    "wreck showing mast/masts": "wreck showing mast/masts",
}
# S-57 WATLEV attribute values.
_WATER_LEVEL = {
    1: "partly submerged at high water",
    2: "always dry",
    3: "always under water",
    4: "covers and uncovers",
    5: "awash",
    6: "subject to inundation or flooding",
    7: "floating",
}


def _text(value) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _description(attrs: dict, category_field: str) -> str:
    category = _text(attrs.get(category_field))
    category = _CATEGORY_FULL.get(category, category)
    level = _WATER_LEVEL.get(int(attrs["WATLEV"])) if attrs.get("WATLEV") else None
    first = "; ".join(p for p in (category, level) if p)
    lines = [first[:1].upper() + first[1:]] if first else []
    if _text(attrs.get("INFORM")):
        lines.append(_text(attrs["INFORM"]))
    cell = _text(attrs.get("DSNM")).removesuffix(".000")
    if cell:
        sordat = _text(attrs.get("SORDAT"))
        lines.append(f"NOAA ENC {cell}" + (f", source date {sordat}" if sordat else ""))
    return "\n".join(lines)


def parse(payload: dict, kind: str, category_field: str | None = None) -> list[dict]:
    category_field = category_field or ("CATWRK" if kind == "wreck" else "CATOBS")
    records = []
    for feature in payload.get("features", []):
        geom = feature.get("geometry") or {}
        lon, lat = geom.get("x"), geom.get("y")
        if not isinstance(lon, (int, float)) or not isinstance(lat, (int, float)):
            continue
        if not (math.isfinite(lon) and math.isfinite(lat)):
            continue
        attrs = feature.get("attributes") or {}
        depth = attrs.get("VALSOU")
        records.append(
            {
                "kind": kind,
                "name": _text(attrs.get("OBJNAM")) or None,
                "lat": lat,
                "lon": lon,
                "depth_m": float(depth) if isinstance(depth, (int, float)) else None,
                "description": _description(attrs, category_field),
                "url": None,
                "source": "noaa",
                # ENC Direct has no stable feature id (OBJECTID is missing on some
                # layers and changes on rebuilds), so the position is the identity.
                "source_ref": f"{kind}:{lat:.5f},{lon:.5f}",
            }
        )
    return records


def _distance_m(a: dict, b: dict) -> float:
    lat = math.radians((a["lat"] + b["lat"]) / 2)
    dy = (a["lat"] - b["lat"]) * 111_320
    dx = (a["lon"] - b["lon"]) * 111_320 * math.cos(lat)
    return math.hypot(dx, dy)


def merge_nearby(records: list[dict]) -> list[dict]:
    """Collapse records of the same kind within MERGE_DISTANCE_M; the first one wins,
    filling its missing name/depth/description from the duplicates."""
    cell = MERGE_DISTANCE_M / 111_320  # grid in degrees of latitude
    grid: dict[tuple, list[dict]] = {}
    kept: list[dict] = []
    for rec in records:
        gy, gx = int(rec["lat"] // cell), int(rec["lon"] // cell)
        match = None
        for dy in (-1, 0, 1):
            for dx in (-2, -1, 0, 1, 2):  # longitude cells shrink toward the poles
                for other in grid.get((rec["kind"], gy + dy, gx + dx), ()):
                    if _distance_m(rec, other) <= MERGE_DISTANCE_M:
                        match = other
                        break
                if match:
                    break
            if match:
                break
        if match is None:
            grid.setdefault((rec["kind"], gy, gx), []).append(rec)
            kept.append(rec)
            continue
        for field in ("name", "depth_m"):
            if match[field] is None and rec[field] is not None:
                match[field] = rec[field]
        if not match["description"]:
            match["description"] = rec["description"]
    return kept


def _fetch_layer(bbox: Bbox, session, service: str, layer: int, kind: str, field: str,
                 page_size: int) -> list[dict]:
    url = f"{BASE_URL}/{service}/MapServer/{layer}/query"
    records: list[dict] = []
    offset = 0
    for _ in range(MAX_PAGES):
        params = {
            "geometry": ",".join(str(v) for v in bbox),
            "geometryType": "esriGeometryEnvelope",
            "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects",
            "where": "1=1",
            "outFields": f"OBJNAM,{field},VALSOU,WATLEV,INFORM,DSNM,SORDAT",
            "outSR": 4326,
            "returnGeometry": "true",
            "resultOffset": offset,
            "resultRecordCount": page_size,
            "f": "json",
        }
        payload = request_json(session, "GET", url, params=params)
        if "error" in payload:
            err = payload["error"] or {}
            raise SourceError(
                f"noaa {service}/{layer}: {err.get('code', '')} {err.get('message', '')}".strip()
            )
        features = payload.get("features") or []
        records += parse(payload, kind, field)
        if not payload.get("exceededTransferLimit") or not features:
            break
        offset += len(features)
    return records


def fetch(bbox: Bbox, session, page_size: int = PAGE_SIZE) -> list[dict]:
    if bbox[0] > bbox[2]:
        raise BboxError("NOAA queries cannot cross the antimeridian")
    records: list[dict] = []
    for service, layer, kind, field in LAYERS:
        records += _fetch_layer(bbox, session, service, layer, kind, field, page_size)
    return merge_nearby(records)

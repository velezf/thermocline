"""Bounding box parsing and validation shared by the routes and the CLI."""

from __future__ import annotations

import math
from collections.abc import Sequence

from .store import Bbox

# Overpass is a shared volunteer service: refuse areas larger than this per side.
OVERPASS_MAX_SPAN_DEG = 4.0


class BboxError(ValueError):
    pass


def parse_bbox(value: str | Sequence, *, allow_antimeridian: bool = True) -> Bbox:
    """Parse ``"w,s,e,n"`` or ``[w, s, e, n]`` into floats, validating ranges."""
    parts = value.split(",") if isinstance(value, str) else list(value)
    if len(parts) != 4:
        raise BboxError("bbox must be w,s,e,n")
    try:
        west, south, east, north = (float(p) for p in parts)
    except (TypeError, ValueError):
        raise BboxError("bbox values must be numbers") from None
    if not all(math.isfinite(v) for v in (west, south, east, north)):
        raise BboxError("bbox values must be finite")
    if not (-180 <= west <= 180 and -180 <= east <= 180):
        raise BboxError("bbox longitudes must be within -180..180")
    if not (-90 <= south <= 90 and -90 <= north <= 90):
        raise BboxError("bbox latitudes must be within -90..90")
    if south > north:
        raise BboxError("bbox south must not exceed north")
    if west > east and not allow_antimeridian:
        raise BboxError("bbox west must not exceed east")
    return west, south, east, north


def span(bbox: Bbox) -> tuple[float, float]:
    """(longitude span, latitude span) in degrees."""
    west, south, east, north = bbox
    lon_span = east - west if west <= east else 360 - (west - east)
    return lon_span, north - south

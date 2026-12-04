"""Great-circle distances and nearby-site search."""

from __future__ import annotations

import math

from .siteaccess import site_rows

EARTH_RADIUS_M = 6_371_000.0  # mean Earth radius
METRES_PER_DEGREE_LAT = math.pi * EARTH_RADIUS_M / 180


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance in metres between two lat/lon points (degrees) on a spherical Earth."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def sites_within(lat: float, lon: float, radius_m: float) -> list[dict]:
    """``[Site + distance_m]`` within ``radius_m``, nearest first: the sites the signed-in
    account can see, so another's private site never lends its name or area.

    A latitude band prefilters in SQL; longitude is left to the haversine so the
    antimeridian and the poles need no special cases.
    """
    band = radius_m / METRES_PER_DEGREE_LAT + 1e-6
    out = []
    for row in site_rows("site.lat BETWEEN ? AND ?", (lat - band, lat + band)):
        d = haversine_m(lat, lon, row["lat"], row["lon"])
        if d <= radius_m:
            out.append({**row, "distance_m": round(d, 1)})
    out.sort(key=lambda s: (s["distance_m"], s["id"]))
    return out

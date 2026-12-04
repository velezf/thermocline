"""Site areas (ADR 0033): each site's country and area, the dive destination ("Key Largo",
"Bonaire"), for grouping Country > Area > Site.

A new site takes the area and country of the nearest site within ``AREA_NEAR_M`` that has
an area, so your own naming wins; failing that, Nominatim's municipality or town and the
country, in English (``Nominatim.place``). Routes: ``POST /api/sites/area`` sets one area on
many sites, ``POST /api/sites/fill-areas`` fills the blanks of existing sites (docs/api.md).
"""

from __future__ import annotations

from flask import current_app, jsonify

from ..db import get_db
from .blueprint import ApiError, bp, is_int, json_body, reject_unknown
from .geo import sites_within
from .nominatim import NominatimError, get_nominatim
from .siteaccess import editable_sql, site_rows

# A site this close with an area lends it to a new or moved site.
AREA_NEAR_M = 15_000.0
PLACE_FIELDS = ("area", "country")


def _geocoded(lat: float, lon: float) -> dict:
    """Nominatim's ``{area, country}``; blanks when offline or the geocoder fails."""
    if not current_app.config.get("NETWORK_ENABLED", True):
        return {"area": "", "country": ""}
    try:
        return get_nominatim().place(lat, lon)
    except NominatimError:
        return {"area": "", "country": ""}


def place_for(lat: float, lon: float, *, exclude_id: int | None = None) -> dict:
    """``{area, country}`` for a site at the point: the nearest named site's, else geocoded."""
    near = [s for s in sites_within(lat, lon, AREA_NEAR_M) if s["area"] and s["id"] != exclude_id]
    if near:
        country = near[0]["country"] or _geocoded(lat, lon)["country"]
        return {"area": near[0]["area"], "country": country}
    return _geocoded(lat, lon)


def fill_place(values: dict, lat: float, lon: float, *, exclude_id: int | None = None) -> dict:
    """``values`` with ``area`` and ``country`` filled in where the request left them out."""
    missing = [k for k in PLACE_FIELDS if k not in values]
    if not missing:
        return values
    found = place_for(lat, lon, exclude_id=exclude_id)
    return {**values, **{k: found[k] for k in missing}}


@bp.post("/sites/area")
def set_area():
    body = json_body()
    reject_unknown(body, {"site_ids", "area", "country"})
    ids = body.get("site_ids")
    if not isinstance(ids, list) or not ids or not all(map(is_int, ids)):
        raise ApiError("site_ids must be a non-empty list of integers")
    if not isinstance(body.get("area"), str):
        raise ApiError("area must be a string")
    if "country" in body and not isinstance(body["country"], str):
        raise ApiError("country must be a string")
    ids = list(dict.fromkeys(ids))
    marks = ", ".join("?" * len(ids))
    db = get_db()
    found = {r["id"]: r for r in site_rows(f"site.id IN ({marks})", tuple(ids))}
    missing = [i for i in ids if i not in found]
    if missing:
        raise ApiError("unknown site ids", missing=missing)
    locked = [i for i in ids if not found[i]["editable"]]
    if locked:
        raise ApiError(
            "only the person who added a shared site, or an admin, can set its area",
            403,
            locked=locked,
        )
    sets = {"area": body["area"].strip()}
    if "country" in body:
        sets["country"] = body["country"].strip()
    db.execute(
        f"UPDATE site SET {', '.join(f'{k} = ?' for k in sets)} WHERE id IN ({marks})",
        (*sets.values(), *ids),
    )
    db.commit()
    return jsonify({"updated": len(ids)})


@bp.post("/sites/fill-areas")
def fill_areas():
    """Fill blank areas and countries, oldest site first; never overwrites.

    Each filled site can lend its area to the next, so a reef tract fills from one name.
    """
    db = get_db()
    filled = []
    mine, params = editable_sql()  # only the sites the account may change (ADR 0055)
    rows = db.execute(
        f"SELECT * FROM site WHERE {mine} AND (area = '' OR country = '') ORDER BY id", params
    ).fetchall()
    for row in rows:
        found = place_for(row["lat"], row["lon"], exclude_id=row["id"])
        sets = {k: found[k] for k in PLACE_FIELDS if not row[k] and found[k]}
        if not sets:
            continue
        db.execute(
            f"UPDATE site SET {', '.join(f'{k} = ?' for k in sets)} WHERE id = ?",
            (*sets.values(), row["id"]),
        )
        filled.append(
            {"id": row["id"], "name": row["name"], **{k: row[k] for k in PLACE_FIELDS}, **sets}
        )
    db.commit()
    remaining = db.execute(
        f"SELECT count(*) FROM site WHERE {mine} AND (area = '' OR country = '')", params
    ).fetchone()[0]
    return jsonify({"filled": filled, "remaining": remaining})

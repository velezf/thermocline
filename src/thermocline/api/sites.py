"""Site routes and dive-site assignment. Who sees and changes which site: ``siteaccess``."""

from __future__ import annotations

import sqlite3

from flask import jsonify

from ..auth import current_owner
from ..db import get_db
from .areas import AREA_NEAR_M, fill_place, place_for
from .blueprint import (
    UTC_NOW_SQL,
    ApiError,
    bp,
    is_int,
    is_number,
    json_body,
    query_float,
    reject_unknown,
)
from .dives import dive_json, get_dive_or_404
from .geo import haversine_m, sites_within
from .siteaccess import (
    NOTE_FIELDS,
    PLACE_FIELDS,
    my_site_rows,
    require_editable,
    save_note,
    site_rows,
    visible_site,
    visible_site_or_404,
)

# Allowed values from the comment on site.kind in schema.sql.
SITE_KINDS = frozenset({"reef", "wreck", "shore", "wall", "quarry", "spring", "other"})
SITE_FIELDS = frozenset(
    {"name", "lat", "lon", "kind", "wishlist", "poi_id", "notes", "area", "country", "visibility"}
)
NEW_SITE_FIELDS = frozenset(
    {"name", "lat", "lon", "kind", "poi_id", "area", "country", "visibility"}
)
VISIBILITIES = ("shared", "private")
NEARBY_RULE_M = 150.0
DEFAULT_NEARBY_RADIUS_M = 500.0
# A site moved farther than this is a different place for its dives' conditions (ADR 0024).
SNAPSHOT_MOVE_M = 1000.0


def get_site_or_404(site_id: int) -> dict:
    """A site the signed-in account can see (``siteaccess``), or 404."""
    return visible_site_or_404(site_id)


def _validate_site_fields(body: dict, allowed: frozenset[str], *, partial: bool) -> dict:
    """Validate site fields; returns column values to write (incl. derived ``source``)."""
    reject_unknown(body, allowed)
    if partial and not body:
        raise ApiError(f"no fields to update; allowed: {', '.join(sorted(allowed))}")
    if not partial:
        missing = [k for k in ("name", "lat", "lon") if k not in body]
        if missing:
            raise ApiError(f"missing field(s): {', '.join(missing)}")
    values = dict(body)
    if "name" in body and not (isinstance(body["name"], str) and body["name"].strip()):
        raise ApiError("name must be a non-empty string")
    if "name" in body:
        values["name"] = body["name"].strip()
    if "lat" in body and not (is_number(body["lat"]) and -90 <= body["lat"] <= 90):
        raise ApiError("lat must be a number between -90 and 90")
    if "lon" in body and not (is_number(body["lon"]) and -180 <= body["lon"] <= 180):
        raise ApiError("lon must be a number between -180 and 180")
    if "kind" in body and body["kind"] not in SITE_KINDS:
        raise ApiError(f"kind must be one of: {', '.join(sorted(SITE_KINDS))}")
    if "wishlist" in body:
        w = body["wishlist"]
        if not (isinstance(w, bool) or (is_int(w) and w in (0, 1))):
            raise ApiError("wishlist must be true/false (or 0/1)")
        values["wishlist"] = int(w)
    if "notes" in body and not isinstance(body["notes"], str):
        raise ApiError("notes must be a string")
    if "visibility" in body and body["visibility"] not in VISIBILITIES:
        raise ApiError("visibility must be shared or private")
    for key in ("area", "country"):
        if key in body:
            if not isinstance(body[key], str):
                raise ApiError(f"{key} must be a string")
            values[key] = body[key].strip()
    if "poi_id" in body:
        poi_id = body["poi_id"]
        if poi_id is not None:
            if not is_int(poi_id):
                raise ApiError("poi_id must be an integer or null")
            if get_db().execute("SELECT 1 FROM poi WHERE id = ?", (poi_id,)).fetchone() is None:
                raise ApiError(f"poi {poi_id} does not exist")
        values["source"] = "manual" if poi_id is None else "poi"
    return values


def _insert_site(values: dict) -> int:
    """A new site added by the signed-in account (shared unless ``visibility`` says private),
    with its wishlist and notes as the account's own note."""
    columns = {k: v for k, v in values.items() if k in PLACE_FIELDS}
    columns["created_by"] = current_owner()
    columns["visibility"] = values.get("visibility", "shared")
    cur = get_db().execute(
        f"INSERT INTO site ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
        tuple(columns.values()),
    )
    note = {k: v for k, v in values.items() if k in NOTE_FIELDS}
    if note:
        save_note(cur.lastrowid, note)
    return cur.lastrowid


def my_dive_counts() -> dict[int, dict]:
    """``{site_id: {dive_count, last_dived}}`` over the account's dives; the logs of one
    combined dive count once (ADR 0051)."""
    rows = get_db().execute(
        """
        SELECT d.site_id,
               COUNT(DISTINCT COALESCE('c' || cd.combination_id, 'd' || d.id)) AS dive_count,
               MAX(d.start_local) AS last_dived
        FROM dive d LEFT JOIN combination_dive cd ON cd.dive_id = d.id
        WHERE d.user_id = ? AND d.site_id IS NOT NULL
        GROUP BY d.site_id
        """,
        (current_owner(),),
    )
    return {
        r["site_id"]: {"dive_count": r["dive_count"], "last_dived": r["last_dived"]} for r in rows
    }


@bp.get("/sites")
def list_sites():
    """The catalog: shared sites and the account's private ones (search, pickers, forms)."""
    return jsonify(site_rows())


@bp.get("/sites.geojson")
def sites_geojson():
    """The account's sites (created, dived or noted) for the map's "your sites" layer."""
    counts = my_dive_counts()
    rows = [
        {**r, **counts.get(r["id"], {"dive_count": 0, "last_dived": None})} for r in my_site_rows()
    ]
    features = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
            "properties": {
                "id": r["id"],
                "name": r["name"],
                "kind": r["kind"],
                "wishlist": r["wishlist"],
                "dive_count": r["dive_count"],
                "last_dived": r["last_dived"],
            },
        }
        for r in rows
    ]
    return jsonify({"type": "FeatureCollection", "features": features})


@bp.post("/sites")
def create_site():
    values = _validate_site_fields(json_body(), SITE_FIELDS, partial=False)
    site_id = _insert_site(fill_place(values, values["lat"], values["lon"]))
    get_db().commit()
    return jsonify(get_site_or_404(site_id)), 201


@bp.patch("/sites/<int:site_id>")
def patch_site(site_id: int):
    """Your wishlist and notes on any site you see; its place only if you may change it
    (``siteaccess``); who sees it only if you added it. All or nothing."""
    old = get_site_or_404(site_id)
    values = _validate_site_fields(json_body(), SITE_FIELDS, partial=True)
    place = {k: v for k, v in values.items() if k in PLACE_FIELDS}
    note = {k: v for k, v in values.items() if k in NOTE_FIELDS}
    if place:
        require_editable(old)
    if "visibility" in values:
        if not old["mine"]:
            raise ApiError("only the person who added a site can change who sees it", 403)
        place["visibility"] = values["visibility"]
    db = get_db()
    lat, lon = place.get("lat", old["lat"]), place.get("lon", old["lon"])
    moved_m = haversine_m(old["lat"], old["lon"], lat, lon)
    # moved to another destination: its area and country follow, unless given (ADR 0033)
    if moved_m > AREA_NEAR_M and not ("area" in place or "country" in place):
        place.update(place_for(lat, lon, exclude_id=site_id))
    try:
        if moved_m > SNAPSHOT_MOVE_M:
            # every diver's snapshot here described the old place (ADR 0024)
            db.execute(
                "DELETE FROM conditions_snapshot WHERE dive_id IN "
                "(SELECT id FROM dive WHERE site_id = ?)",
                (site_id,),
            )
        if place:
            db.execute(
                f"UPDATE site SET {', '.join(f'{k} = ?' for k in place)} WHERE id = ?",
                (*place.values(), site_id),
            )
        if note:
            save_note(site_id, note)
        db.commit()
    except sqlite3.IntegrityError as err:  # the database keeps a site others use shared
        db.rollback()
        raise ApiError(str(err), 409) from None
    return jsonify(get_site_or_404(site_id))


@bp.delete("/sites/<int:site_id>")
def delete_site(site_id: int):
    """Only a site you may change, and only while nobody else dives or notes it (409)."""
    site = get_site_or_404(site_id)
    require_editable(site)
    db = get_db()
    owner = current_owner()
    others = db.execute(
        "SELECT EXISTS (SELECT 1 FROM dive WHERE site_id = ?1 AND user_id <> ?2) "
        "OR EXISTS (SELECT 1 FROM site_note WHERE site_id = ?1 AND user_id <> ?2)",
        (site_id, owner),
    ).fetchone()[0]
    if others:
        raise ApiError("someone else dives or notes this site, so it stays", 409)
    # Your dives go back to the inbox; their conditions described this place (ADR 0024).
    db.execute(
        "DELETE FROM conditions_snapshot WHERE user_id = ? AND dive_id IN "
        "(SELECT id FROM dive WHERE site_id = ? AND user_id = ?)",
        (owner, site_id, owner),
    )
    db.execute("UPDATE dive SET site_id = NULL WHERE site_id = ? AND user_id = ?", (site_id, owner))
    db.execute("DELETE FROM site WHERE id = ?", (site_id,))  # your note goes with it
    db.commit()
    return "", 204


@bp.get("/sites/nearby")
def nearby_sites():
    lat = query_float("lat")
    lon = query_float("lon")
    radius_m = query_float("radius_m", DEFAULT_NEARBY_RADIUS_M)
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise ApiError("lat/lon out of range")
    if radius_m < 0:
        raise ApiError("radius_m must be non-negative")
    return jsonify(sites_within(lat, lon, radius_m))


def _drop_snapshots_of_moved(db, dive_ids: list[int], site_id: int) -> None:
    """A conditions snapshot describes the place it was captured for; a dive moving to
    another site loses it (ADR 0021), so the sheet and ``capture-conditions --missing``
    offer a fresh capture."""
    marks = ", ".join("?" * len(dive_ids))
    owner = current_owner()
    db.execute(
        "DELETE FROM conditions_snapshot WHERE user_id = ? AND dive_id IN "
        f"(SELECT id FROM dive WHERE user_id = ? AND id IN ({marks}) AND site_id IS NOT ?)",
        (owner, owner, *dive_ids, site_id),
    )


@bp.post("/dives/<int:dive_id>/site")
def assign_site(dive_id: int):
    get_dive_or_404(dive_id)
    body = json_body()
    reject_unknown(body, {"site_id", "new_site", "force"})
    has_id, has_new = "site_id" in body, "new_site" in body
    if has_id == has_new:
        raise ApiError('give exactly one of "site_id" or "new_site"')
    force = body.get("force", False)
    if not isinstance(force, bool):
        raise ApiError("force must be true or false")
    db = get_db()
    if has_id:
        site_id = body["site_id"]
        if not is_int(site_id):
            raise ApiError("site_id must be an integer")
        get_site_or_404(site_id)
    else:
        new_site = body["new_site"]
        if not isinstance(new_site, dict):
            raise ApiError("new_site must be an object")
        values = _validate_site_fields(new_site, NEW_SITE_FIELDS, partial=False)
        if not force:
            close = sites_within(values["lat"], values["lon"], NEARBY_RULE_M)
            if close:
                raise ApiError("nearby", 409, nearby=close)
        site_id = _insert_site(fill_place(values, values["lat"], values["lon"]))
    _drop_snapshots_of_moved(db, [dive_id], site_id)
    db.execute(
        f"UPDATE dive SET site_id = ?, updated_at = {UTC_NOW_SQL} WHERE id = ? AND user_id = ?",
        (site_id, dive_id, current_owner()),
    )
    db.commit()
    return jsonify(dive_json(dive_id))


@bp.post("/dives/site-bulk")
def bulk_assign_site():
    body = json_body()
    reject_unknown(body, {"dive_ids", "site_id"})
    dive_ids, site_id = body.get("dive_ids"), body.get("site_id")
    if not isinstance(dive_ids, list) or not dive_ids or not all(map(is_int, dive_ids)):
        raise ApiError("dive_ids must be a non-empty list of integers")
    if not is_int(site_id):
        raise ApiError("site_id must be an integer")
    db = get_db()
    if visible_site(site_id) is None:
        raise ApiError(f"site {site_id} does not exist")
    wanted = sorted(set(dive_ids))
    marks = ", ".join("?" * len(wanted))
    found = {
        r[0]
        for r in db.execute(
            f"SELECT id FROM dive WHERE user_id = ? AND id IN ({marks})", (current_owner(), *wanted)
        )
    }
    missing = [i for i in wanted if i not in found]
    if missing:
        raise ApiError(f"unknown dive id(s): {', '.join(map(str, missing))}")
    _drop_snapshots_of_moved(db, wanted, site_id)
    cur = db.execute(
        f"UPDATE dive SET site_id = ?, updated_at = {UTC_NOW_SQL} "
        f"WHERE user_id = ? AND id IN ({marks})",
        (site_id, current_owner(), *wanted),
    )
    db.commit()
    return jsonify({"updated": cur.rowcount})

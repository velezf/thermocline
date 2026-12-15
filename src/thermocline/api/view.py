"""GET /api/suggest-view and /api/settings."""

from __future__ import annotations

from flask import jsonify, request

from ..auth import current_owner
from ..db import get_db
from .blueprint import ApiError, bp, json_body, query_int, reject_unknown
from .dives import get_dive_or_404

TRIP_WINDOW_DAYS = 3
TRIP_ZOOM = 11
GPS_ZOOM = 15
LAST_SITE_ZOOM = 9
WORLD_VIEW = {"lat": 20, "lon": -40, "zoom": 2, "reason": "world"}

UNITS = ("imperial", "metric")
DEFAULT_UNITS = "imperial"


@bp.get("/suggest-view")
def suggest_view():
    if "dive_id" not in request.args:
        raise ApiError("query parameter dive_id is required")
    dive = get_dive_or_404(query_int("dive_id"))
    if dive["site_id"] is None and dive["gps_lat"] is not None and dive["gps_lon"] is not None:
        return jsonify(  # where the dive computer was (ADR 0064)
            {"lat": dive["gps_lat"], "lon": dive["gps_lon"], "zoom": GPS_ZOOM, "reason": "gps"}
        )
    db = get_db()
    # The target dive itself counts (distance 0) when it already has a site.
    trip = db.execute(
        """
        SELECT s.lat, s.lon
        FROM dive d JOIN site s ON s.id = d.site_id
        WHERE d.user_id = ? AND ABS(julianday(d.start_local) - julianday(?)) <= ?
        ORDER BY ABS(julianday(d.start_local) - julianday(?)), d.id
        LIMIT 1
        """,
        (current_owner(), dive["start_local"], TRIP_WINDOW_DAYS, dive["start_local"]),
    ).fetchone()
    if trip is not None:
        return jsonify(
            {"lat": trip["lat"], "lon": trip["lon"], "zoom": TRIP_ZOOM, "reason": "trip"}
        )
    last = (
        db.execute(
            """
        SELECT s.lat, s.lon FROM dive d JOIN site s ON s.id = d.site_id
        WHERE d.user_id = ?
        ORDER BY d.start_local DESC, d.id DESC LIMIT 1
        """,
            (current_owner(),),
        ).fetchone()
        or db.execute(
            "SELECT lat, lon FROM site WHERE created_by = ? ORDER BY created_at DESC, id DESC LIMIT 1",
            (current_owner(),),
        ).fetchone()
    )
    if last is not None:
        return jsonify(
            {"lat": last["lat"], "lon": last["lon"], "zoom": LAST_SITE_ZOOM, "reason": "last_site"}
        )
    return jsonify(WORLD_VIEW)


def _units() -> str:
    row = (
        get_db()
        .execute(
            "SELECT value FROM setting WHERE user_id = ? AND key = 'units'", (current_owner(),)
        )
        .fetchone()
    )
    return row["value"] if row is not None and row["value"] in UNITS else DEFAULT_UNITS


@bp.get("/settings")
def get_settings():
    return jsonify({"units": _units()})


@bp.put("/settings")
def put_settings():
    body = json_body()
    reject_unknown(body, {"units"})
    if body.get("units") not in UNITS:
        raise ApiError(f"units must be one of: {', '.join(UNITS)}")
    db = get_db()
    db.execute(
        "INSERT INTO setting (user_id, key, value) VALUES (?, 'units', ?) "
        "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
        (current_owner(), body["units"]),
    )
    db.commit()
    return jsonify({"units": _units()})

"""Dive routes: list, inbox, detail, samples, PATCH."""

from __future__ import annotations

import json

from flask import jsonify

from ..db import get_db
from .blueprint import (
    UTC_NOW_SQL,
    ApiError,
    bp,
    is_int,
    is_number,
    json_body,
    query_int,
    reject_unknown,
    row_dict,
)

SUMMARY_SQL = """
SELECT d.id, d.dive_number, d.start_local, d.duration_s, d.max_depth_m, d.min_temp_c,
       d.site_id, s.name AS site_name, s.lat, s.lon
FROM dive d LEFT JOIN site s ON s.id = d.site_id
"""

SAMPLE_COLUMNS = (
    "t_s", "depth_m", "temp_c", "pressure_bar", "ppo2", "cns", "ndl_s", "deco_stop_m", "tts_s",
)

# User-editable columns (docs/api.md, PATCH /api/dives/<id>), grouped by validation rule.
TEXT_FIELDS = frozenset({"buddy", "divemaster", "suit", "tank", "entry", "tags", "journal"})
NONNEG_NUMBER_FIELDS = frozenset(
    {"visibility_m", "weight_kg", "start_pressure_bar", "end_pressure_bar"}
)
PATCHABLE = TEXT_FIELDS | NONNEG_NUMBER_FIELDS | {"rating", "trip_id"}


def get_dive_or_404(dive_id: int):
    row = get_db().execute("SELECT * FROM dive WHERE id = ?", (dive_id,)).fetchone()
    if row is None:
        raise ApiError("dive not found", 404)
    return row


def dive_json(dive_id: int) -> dict:
    """The ``Dive`` shape: all dive columns + ``site`` object or null + decoded ``gases``."""
    dive = dict(get_dive_or_404(dive_id))
    site = None
    if dive["site_id"] is not None:
        site = row_dict(
            get_db().execute("SELECT * FROM site WHERE id = ?", (dive["site_id"],)).fetchone()
        )
    try:
        gases = json.loads(dive["gases_json"] or "[]")
    except ValueError:
        gases = []
    dive["site"] = site
    dive["gases"] = gases
    return dive


@bp.get("/dives")
def list_dives():
    site_id = query_int("site_id")
    if site_id is None:
        rows = get_db().execute(SUMMARY_SQL + " ORDER BY d.start_local DESC, d.id DESC")
    else:
        rows = get_db().execute(
            SUMMARY_SQL + " WHERE d.site_id = ? ORDER BY d.start_local DESC, d.id DESC",
            (site_id,),
        )
    return jsonify([dict(r) for r in rows])


@bp.get("/dives/inbox")
def inbox():
    rows = get_db().execute(
        SUMMARY_SQL + " WHERE d.site_id IS NULL ORDER BY d.start_local ASC, d.id ASC"
    )
    return jsonify([dict(r) for r in rows])


@bp.get("/dives/<int:dive_id>")
def get_dive(dive_id: int):
    return jsonify(dive_json(dive_id))


@bp.get("/dives/<int:dive_id>/samples")
def get_samples(dive_id: int):
    get_dive_or_404(dive_id)
    rows = get_db().execute(
        f"SELECT {', '.join(SAMPLE_COLUMNS)} FROM sample WHERE dive_id = ? ORDER BY t_s",
        (dive_id,),
    )
    return jsonify([dict(r) for r in rows])


def _validate_patch(body: dict) -> dict:
    reject_unknown(body, PATCHABLE)
    if not body:
        raise ApiError(f"no fields to update; allowed: {', '.join(sorted(PATCHABLE))}")
    for key, value in body.items():
        if key in TEXT_FIELDS:
            if not isinstance(value, str):
                raise ApiError(f"{key} must be a string")
        elif key in NONNEG_NUMBER_FIELDS:
            if value is not None and not (is_number(value) and value >= 0):
                raise ApiError(f"{key} must be a non-negative number or null")
        elif key == "rating":
            if value is not None and not (is_int(value) and 0 <= value <= 5):
                raise ApiError("rating must be an integer 0-5 or null")
        elif key == "trip_id" and value is not None:
            if not is_int(value):
                raise ApiError("trip_id must be an integer or null")
            found = get_db().execute("SELECT 1 FROM trip WHERE id = ?", (value,)).fetchone()
            if found is None:
                raise ApiError(f"trip {value} does not exist")
    return body


@bp.patch("/dives/<int:dive_id>")
def patch_dive(dive_id: int):
    get_dive_or_404(dive_id)
    fields = _validate_patch(json_body())
    db = get_db()
    assignments = ", ".join(f"{k} = ?" for k in fields)
    db.execute(
        f"UPDATE dive SET {assignments}, updated_at = {UTC_NOW_SQL} WHERE id = ?",
        (*fields.values(), dive_id),
    )
    db.commit()
    return jsonify(dive_json(dive_id))

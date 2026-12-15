"""Trips API: ``Trip`` = the ``trip`` columns + ``dive_ids`` (see docs/api.md).

``dive_ids`` is the trip's membership: setting it points those dives' ``trip_id`` at the
trip (moving them out of any other trip) and clears it from dives no longer listed.
"""

from __future__ import annotations

import sqlite3

from flask import Blueprint, jsonify, request

from ..auth import current_owner
from ..buddies.sharing import AUDIENCES, new_dive_audience
from ..db import get_db

bp = Blueprint("logbook_trips", __name__, url_prefix="/api/trips")

COLUMNS = ("name", "journal", "audience", "notes_shared")  # the trip's own, in a body
EDITABLE = (*COLUMNS, "dive_ids")


class ApiError(Exception):
    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status = status
        self.body = {"error": message, **extra}


@bp.errorhandler(ApiError)
def _api_error(err: ApiError):
    return jsonify(err.body), err.status


# ---------------------------------------------------------------- queries


def dive_ids_for(db: sqlite3.Connection, trip_id: int) -> list[int]:
    rows = db.execute(
        "SELECT id FROM dive WHERE trip_id = ? AND user_id = ? ORDER BY start_local, id",
        (trip_id, current_owner()),
    )
    return [r["id"] for r in rows]


def trip_dict(db: sqlite3.Connection, row) -> dict:
    """The contract's ``Trip``: the trip columns (only) plus ``dive_ids``."""
    cols = ("id", "name", "journal", "audience", "created_at")
    return {
        **{c: row[c] for c in cols},
        "notes_shared": bool(row["notes_shared"]),
        "dive_ids": dive_ids_for(db, row["id"]),
    }


def load_trip(db: sqlite3.Connection, trip_id: int) -> sqlite3.Row:
    row = db.execute(
        "SELECT * FROM trip WHERE id = ? AND user_id = ?", (trip_id, current_owner())
    ).fetchone()
    if row is None:
        raise ApiError(404, "trip not found")
    return row


def all_trips(db: sqlite3.Connection) -> list[sqlite3.Row]:
    """Trips ordered newest first by their first dive (trips with no dives by creation)."""
    return db.execute(
        """
        SELECT trip.*, MIN(dive.start_local) AS first_dive
        FROM trip LEFT JOIN dive ON dive.trip_id = trip.id AND dive.user_id = trip.user_id
        WHERE trip.user_id = ?
        GROUP BY trip.id
        ORDER BY COALESCE(MIN(dive.start_local), trip.created_at) DESC, trip.id DESC
        """,
        (current_owner(),),
    ).fetchall()


# ---------------------------------------------------------------- validation
# Shared with the courses API (courses.py), which groups dives the same way.


def json_object(editable: tuple[str, ...]) -> dict:
    """The request body as a JSON object with only ``editable`` keys, else ``ApiError`` 400."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ApiError(400, "expected a JSON object")
    unknown = sorted(set(body) - set(editable))
    if unknown:
        raise ApiError(400, f"unknown field(s): {', '.join(unknown)}")
    return body


def clean_name(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ApiError(400, "name must be a non-empty string")
    return value.strip()


def clean_dive_ids(ids, db: sqlite3.Connection) -> list[int]:
    """Distinct dive ids in request order; unknown ones are 400 with ``missing``."""
    if not isinstance(ids, list) or not all(
        isinstance(i, int) and not isinstance(i, bool) for i in ids
    ):
        raise ApiError(400, "dive_ids must be a list of integers")
    ids = list(dict.fromkeys(ids))
    found = set()
    if ids:
        q = f"SELECT id FROM dive WHERE user_id = ? AND id IN ({','.join('?' * len(ids))})"
        found = {r["id"] for r in db.execute(q, (current_owner(), *ids))}
    missing = [i for i in ids if i not in found]
    if missing:
        raise ApiError(400, "unknown dive ids", missing=missing)
    return ids


def _body() -> dict:
    return json_object(EDITABLE)


def _clean(body: dict, db: sqlite3.Connection) -> dict:
    out: dict = {}
    if "name" in body:
        out["name"] = clean_name(body["name"])
    if "journal" in body:
        if not isinstance(body["journal"], str):
            raise ApiError(400, "journal must be a string")
        out["journal"] = body["journal"]
    if "audience" in body:
        if body["audience"] not in AUDIENCES:
            raise ApiError(400, f"audience must be one of: {', '.join(AUDIENCES)}")
        out["audience"] = body["audience"]
    if "notes_shared" in body:
        if not isinstance(body["notes_shared"], bool):
            raise ApiError(400, "notes_shared must be true or false")
        out["notes_shared"] = body["notes_shared"]
    if "dive_ids" in body:
        out["dive_ids"] = clean_dive_ids(body["dive_ids"], db)
    return out


def _set_membership(db: sqlite3.Connection, trip_id: int, ids: list[int]) -> None:
    owner = current_owner()
    db.execute("UPDATE dive SET trip_id = NULL WHERE trip_id = ? AND user_id = ?", (trip_id, owner))
    if ids:
        q = f"UPDATE dive SET trip_id = ? WHERE user_id = ? AND id IN ({','.join('?' * len(ids))})"
        db.execute(q, (trip_id, owner, *ids))


# ---------------------------------------------------------------- routes


@bp.get("")
def list_trips():
    db = get_db()
    return jsonify([trip_dict(db, r) for r in all_trips(db)])


@bp.post("")
def create_trip():
    db = get_db()
    data = _clean(_body(), db)
    if "name" not in data:
        raise ApiError(400, "name must be a non-empty string")
    owner = current_owner()
    cur = db.execute(
        "INSERT INTO trip (user_id, name, journal, audience, notes_shared) VALUES (?, ?, ?, ?, ?)",
        (
            owner,
            data["name"],
            data.get("journal", ""),
            data.get("audience") or new_dive_audience(db, owner),
            data.get("notes_shared", False),
        ),
    )
    _set_membership(db, cur.lastrowid, data.get("dive_ids", []))
    db.commit()
    return jsonify(trip_dict(db, load_trip(db, cur.lastrowid))), 201


@bp.get("/<int:trip_id>")
def get_trip(trip_id: int):
    db = get_db()
    return jsonify(trip_dict(db, load_trip(db, trip_id)))


@bp.patch("/<int:trip_id>")
def patch_trip(trip_id: int):
    db = get_db()
    load_trip(db, trip_id)
    data = _clean(_body(), db)
    for col in COLUMNS:
        if col in data:
            db.execute(
                f"UPDATE trip SET {col} = ? WHERE id = ? AND user_id = ?",
                (data[col], trip_id, current_owner()),
            )
    if "dive_ids" in data:
        _set_membership(db, trip_id, data["dive_ids"])
    db.commit()
    return jsonify(trip_dict(db, load_trip(db, trip_id)))


@bp.delete("/<int:trip_id>")
def delete_trip(trip_id: int):
    db = get_db()
    load_trip(db, trip_id)
    # A trigger keeps the dives (schema.sql); cleared here too, so it holds without it.
    owner = current_owner()
    db.execute("UPDATE dive SET trip_id = NULL WHERE trip_id = ? AND user_id = ?", (trip_id, owner))
    db.execute("DELETE FROM trip WHERE id = ? AND user_id = ?", (trip_id, owner))
    db.commit()
    return "", 204

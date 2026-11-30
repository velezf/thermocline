"""Trips API: ``Trip`` = the ``trip`` columns + ``dive_ids`` (see docs/api.md).

``dive_ids`` is the trip's membership: setting it points those dives' ``trip_id`` at the
trip (moving them out of any other trip) and clears it from dives no longer listed.
"""

from __future__ import annotations

import sqlite3

from flask import Blueprint, jsonify, request

from ..db import get_db

bp = Blueprint("logbook_trips", __name__, url_prefix="/api/trips")

EDITABLE = ("name", "journal", "dive_ids")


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
        "SELECT id FROM dive WHERE trip_id = ? ORDER BY start_local, id", (trip_id,)
    )
    return [r["id"] for r in rows]


def trip_dict(db: sqlite3.Connection, row) -> dict:
    """The contract's ``Trip``: the trip columns (only) plus ``dive_ids``."""
    cols = ("id", "name", "journal", "created_at")
    return {**{c: row[c] for c in cols}, "dive_ids": dive_ids_for(db, row["id"])}


def load_trip(db: sqlite3.Connection, trip_id: int) -> sqlite3.Row:
    row = db.execute("SELECT * FROM trip WHERE id = ?", (trip_id,)).fetchone()
    if row is None:
        raise ApiError(404, "trip not found")
    return row


def all_trips(db: sqlite3.Connection) -> list[sqlite3.Row]:
    """Trips ordered newest first by their first dive (trips with no dives by creation)."""
    return db.execute(
        """
        SELECT trip.*, MIN(dive.start_local) AS first_dive
        FROM trip LEFT JOIN dive ON dive.trip_id = trip.id
        GROUP BY trip.id
        ORDER BY COALESCE(MIN(dive.start_local), trip.created_at) DESC, trip.id DESC
        """
    ).fetchall()


# ---------------------------------------------------------------- validation


def _body() -> dict:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ApiError(400, "expected a JSON object")
    unknown = sorted(set(body) - set(EDITABLE))
    if unknown:
        raise ApiError(400, f"unknown field(s): {', '.join(unknown)}")
    return body


def _clean(body: dict, db: sqlite3.Connection) -> dict:
    out: dict = {}
    if "name" in body:
        name = body["name"]
        if not isinstance(name, str) or not name.strip():
            raise ApiError(400, "name must be a non-empty string")
        out["name"] = name.strip()
    if "journal" in body:
        if not isinstance(body["journal"], str):
            raise ApiError(400, "journal must be a string")
        out["journal"] = body["journal"]
    if "dive_ids" in body:
        ids = body["dive_ids"]
        if not isinstance(ids, list) or not all(
            isinstance(i, int) and not isinstance(i, bool) for i in ids
        ):
            raise ApiError(400, "dive_ids must be a list of integers")
        ids = list(dict.fromkeys(ids))
        found = set()
        if ids:
            q = f"SELECT id FROM dive WHERE id IN ({','.join('?' * len(ids))})"
            found = {r["id"] for r in db.execute(q, ids)}
        missing = [i for i in ids if i not in found]
        if missing:
            raise ApiError(400, "unknown dive ids", missing=missing)
        out["dive_ids"] = ids
    return out


def _set_membership(db: sqlite3.Connection, trip_id: int, ids: list[int]) -> None:
    db.execute("UPDATE dive SET trip_id = NULL WHERE trip_id = ?", (trip_id,))
    if ids:
        q = f"UPDATE dive SET trip_id = ? WHERE id IN ({','.join('?' * len(ids))})"
        db.execute(q, (trip_id, *ids))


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
    cur = db.execute(
        "INSERT INTO trip (name, journal) VALUES (?, ?)", (data["name"], data.get("journal", ""))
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
    for col in ("name", "journal"):
        if col in data:
            db.execute(f"UPDATE trip SET {col} = ? WHERE id = ?", (data[col], trip_id))
    if "dive_ids" in data:
        _set_membership(db, trip_id, data["dive_ids"])
    db.commit()
    return jsonify(trip_dict(db, load_trip(db, trip_id)))


@bp.delete("/<int:trip_id>")
def delete_trip(trip_id: int):
    db = get_db()
    load_trip(db, trip_id)
    # dive.trip_id is ON DELETE SET NULL; clear explicitly too so it holds without the pragma.
    db.execute("UPDATE dive SET trip_id = NULL WHERE trip_id = ?", (trip_id,))
    db.execute("DELETE FROM trip WHERE id = ?", (trip_id,))
    db.commit()
    return "", 204

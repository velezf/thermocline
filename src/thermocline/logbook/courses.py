"""Courses API: ``Course`` = the ``course`` columns + ``dive_ids`` (see docs/api.md).

A course (a PADI class, say) groups training dives without merging them (ADR 0030).
``dive_ids`` is the course's membership, kept in ``course_dive``: setting it moves those
dives out of any other course and drops dives no longer listed. A dive's trip is untouched.
"""

from __future__ import annotations

import sqlite3

from flask import Blueprint, jsonify

from ..auth import current_owner
from ..db import get_db
from .trips import ApiError, clean_dive_ids, clean_name, json_object

bp = Blueprint("logbook_courses", __name__, url_prefix="/api/courses")

TEXT = ("agency", "instructor", "journal")
EDITABLE = ("name", *TEXT, "dive_ids")
COLUMNS = ("id", "name", "agency", "instructor", "journal", "created_at")


@bp.errorhandler(ApiError)
def _api_error(err: ApiError):
    return jsonify(err.body), err.status


# ---------------------------------------------------------------- queries


def dive_ids_for(db: sqlite3.Connection, course_id: int) -> list[int]:
    rows = db.execute(
        """
        SELECT dive.id FROM course_dive JOIN dive ON dive.id = course_dive.dive_id
        WHERE course_dive.course_id = ? AND course_dive.user_id = ?
        ORDER BY dive.start_local, dive.id
        """,
        (course_id, current_owner()),
    )
    return [r["id"] for r in rows]


def course_dict(db: sqlite3.Connection, row) -> dict:
    """The contract's ``Course``: the course columns plus ``dive_ids`` in dive order."""
    return {**{c: row[c] for c in COLUMNS}, "dive_ids": dive_ids_for(db, row["id"])}


def load_course(db: sqlite3.Connection, course_id: int) -> sqlite3.Row:
    row = db.execute(
        "SELECT * FROM course WHERE id = ? AND user_id = ?", (course_id, current_owner())
    ).fetchone()
    if row is None:
        raise ApiError(404, "course not found")
    return row


def all_courses(db: sqlite3.Connection) -> list[sqlite3.Row]:
    """Courses newest first by their first dive (courses with no dives by creation)."""
    return db.execute(
        """
        SELECT course.*, MIN(dive.start_local) AS first_dive
        FROM course
        LEFT JOIN course_dive ON course_dive.course_id = course.id
        LEFT JOIN dive ON dive.id = course_dive.dive_id
        WHERE course.user_id = ?
        GROUP BY course.id
        ORDER BY COALESCE(MIN(dive.start_local), course.created_at) DESC, course.id DESC
        """,
        (current_owner(),),
    ).fetchall()


def course_of_dives(db: sqlite3.Connection) -> dict[int, int]:
    """``{dive_id: course_id}`` for every dive in a course."""
    rows = db.execute("SELECT * FROM course_dive WHERE user_id = ?", (current_owner(),))
    return {r["dive_id"]: r["course_id"] for r in rows}


# ---------------------------------------------------------------- validation


def _clean(body: dict, db: sqlite3.Connection) -> dict:
    out: dict = {}
    if "name" in body:
        out["name"] = clean_name(body["name"])
    for key in TEXT:
        if key in body:
            if not isinstance(body[key], str):
                raise ApiError(400, f"{key} must be a string")
            out[key] = body[key].strip() if key != "journal" else body[key]
    if "dive_ids" in body:
        out["dive_ids"] = clean_dive_ids(body["dive_ids"], db)
    return out


def _set_membership(db: sqlite3.Connection, course_id: int, ids: list[int]) -> None:
    owner = current_owner()
    db.execute("DELETE FROM course_dive WHERE course_id = ? AND user_id = ?", (course_id, owner))
    # dive_id is the key, so REPLACE moves a dive out of any other course (of the same owner:
    # the dive's ids were checked against the owner, and the keys refuse anyone else's)
    db.executemany(
        "INSERT OR REPLACE INTO course_dive (dive_id, user_id, course_id) VALUES (?, ?, ?)",
        [(i, owner, course_id) for i in ids],
    )


# ---------------------------------------------------------------- routes


@bp.get("")
def list_courses():
    db = get_db()
    return jsonify([course_dict(db, r) for r in all_courses(db)])


@bp.post("")
def create_course():
    db = get_db()
    data = _clean(json_object(EDITABLE), db)
    if "name" not in data:
        raise ApiError(400, "name must be a non-empty string")
    cur = db.execute(
        "INSERT INTO course (user_id, name, agency, instructor, journal) VALUES (?, ?, ?, ?, ?)",
        (current_owner(), data["name"], *(data.get(k, "") for k in TEXT)),
    )
    _set_membership(db, cur.lastrowid, data.get("dive_ids", []))
    db.commit()
    return jsonify(course_dict(db, load_course(db, cur.lastrowid))), 201


@bp.get("/<int:course_id>")
def get_course(course_id: int):
    db = get_db()
    return jsonify(course_dict(db, load_course(db, course_id)))


@bp.patch("/<int:course_id>")
def patch_course(course_id: int):
    db = get_db()
    load_course(db, course_id)
    data = _clean(json_object(EDITABLE), db)
    for col in ("name", *TEXT):
        if col in data:
            db.execute(
                f"UPDATE course SET {col} = ? WHERE id = ? AND user_id = ?",
                (data[col], course_id, current_owner()),
            )
    if "dive_ids" in data:
        _set_membership(db, course_id, data["dive_ids"])
    db.commit()
    return jsonify(course_dict(db, load_course(db, course_id)))


@bp.delete("/<int:course_id>")
def delete_course(course_id: int):
    db = get_db()
    load_course(db, course_id)
    # course_dive cascades; delete explicitly too so it holds without the pragma
    owner = current_owner()
    db.execute("DELETE FROM course_dive WHERE course_id = ? AND user_id = ?", (course_id, owner))
    db.execute("DELETE FROM course WHERE id = ? AND user_id = ?", (course_id, owner))
    db.commit()
    return "", 204

"""Buddy pages and their API (docs/api.md, "Buddies")."""

from __future__ import annotations

from flask import Blueprint, abort, jsonify, render_template

from ..api.blueprint import ApiError, is_int, json_body, reject_unknown
from ..auth import current_owner
from ..db import get_db
from ..logbook import sheet
from . import access, connections, sharing, together

bp = Blueprint("buddies", __name__)


@bp.errorhandler(ApiError)
def _api_error(exc: ApiError):
    return jsonify({"error": exc.message, **exc.extra}), exc.status


@bp.app_template_global()
def buddy_requests_waiting() -> int:
    """How many people wait for the signed-in account's answer (the logbook's Buddies tab)."""
    return connections.requests_waiting(get_db(), current_owner())


# --- connections ----------------------------------------------------------------------------


@bp.get("/api/buddies")
def list_people():
    return jsonify(connections.people(get_db(), current_owner()))


@bp.post("/api/buddies")
def ask():
    body = json_body()
    reject_unknown(body, {"user_id"})
    other, me, db = body.get("user_id"), current_owner(), get_db()
    if not is_int(other):
        raise ApiError("user_id must be an account's id")
    if other == me:
        raise ApiError("you can't be your own buddy")
    if not connections.exists(db, other):
        raise ApiError("no such account", 404)
    state, made = connections.ask(db, me, other)
    db.commit()
    return jsonify({"id": other, "state": state}), 201 if made else 200


def _answer(user_id: int, status: str, state: str | None):
    db = get_db()
    if not connections.answer(db, current_owner(), user_id, status):
        raise ApiError("no request from that account is waiting", 404)
    db.commit()
    return jsonify({"id": user_id, "state": state})


@bp.post("/api/buddies/<int:user_id>/accept")
def accept(user_id: int):
    return _answer(user_id, "accepted", "buddies")


@bp.post("/api/buddies/<int:user_id>/decline")
def decline(user_id: int):
    return _answer(user_id, "declined", None)


@bp.delete("/api/buddies/<int:user_id>")
def end(user_id: int):
    db = get_db()
    if not connections.end(db, current_owner(), user_id):
        raise ApiError("that account is not your buddy", 404)
    db.commit()
    return "", 204


# --- dives done together --------------------------------------------------------------------


def _own_dive(dive_id: int) -> None:
    found = get_db().execute(
        "SELECT 1 FROM dive WHERE id = ? AND user_id = ?", (dive_id, current_owner())
    )
    if found.fetchone() is None:
        raise ApiError("dive not found", 404)


def _people(dive_id: int):
    return jsonify(together.as_json(together.companions(dive_id).get(dive_id, [])))


@bp.get("/api/dives/<int:dive_id>/together")
def who_was_there(dive_id: int):
    _own_dive(dive_id)
    return _people(dive_id)


@bp.post("/api/dives/<int:dive_id>/together")
def say_together(dive_id: int):
    _own_dive(dive_id)
    body = json_body()
    reject_unknown(body, {"dive_id", "together"})
    other, yes = body.get("dive_id"), body.get("together")
    if not is_int(other) or not isinstance(yes, bool):
        raise ApiError("dive_id must be a dive's id, and together true or false")
    if not together.answer(dive_id, other, yes):
        raise ApiError("no such dive to answer about", 404)
    get_db().commit()
    return _people(dive_id)


# --- what I share ---------------------------------------------------------------------------


def _audience(body: dict, key: str) -> str:
    reject_unknown(body, {key})
    if body.get(key) not in sharing.AUDIENCES:
        raise ApiError(f"{key} must be one of: {', '.join(sharing.AUDIENCES)}")
    return body[key]


@bp.get("/api/sharing")
def get_sharing():
    return jsonify({"new_dives": sharing.new_dive_audience(get_db(), current_owner())})


@bp.put("/api/sharing")
def put_sharing():
    audience, db = _audience(json_body(), "new_dives"), get_db()
    sharing.set_new_dive_audience(db, current_owner(), audience)
    db.commit()
    return jsonify({"new_dives": audience})


@bp.post("/api/sharing/all-dives")
def share_all_dives():
    audience, db = _audience(json_body(), "audience"), get_db()
    changed = db.execute(
        "UPDATE dive SET audience = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') "
        "WHERE user_id = ? AND audience <> ?",
        (audience, current_owner(), audience),
    ).rowcount
    db.commit()
    return jsonify({"updated": changed})


# --- pages ----------------------------------------------------------------------------------


@bp.get("/buddies")
def buddies_page():
    db, me = get_db(), current_owner()
    groups: dict[str | None, list[dict]] = {"asking": [], "buddies": [], "asked": [], None: []}
    for person in connections.people(db, me):
        groups[person["state"]].append(person)
    for person in groups["buddies"]:
        person["dives"] = len(access.shared_dives(person["id"]))
    shared, total = db.execute(
        "SELECT COALESCE(sum(audience = 'buddies'), 0), count(*) FROM dive WHERE user_id = ?", (me,)
    ).fetchone()
    return render_template(
        "buddies/buddies.html",
        asking=groups["asking"],
        buddies=groups["buddies"],
        asked=groups["asked"],
        others=groups[None],
        new_dives=sharing.new_dive_audience(db, me),
        shared=shared,
        total=total,
        questions=together.questions(together.companions()),
        sheet=sheet,
    )


@bp.get("/buddies/<int:user_id>")
def buddy_page(user_id: int):
    buddy = access.buddy(user_id)
    if buddy is None:
        abort(404)
    return render_template(
        "buddies/buddy.html",
        buddy=buddy,
        trips=access.shared_trips(user_id),
        dives=access.shared_dives(user_id),
        sheet=sheet,
    )


@bp.get("/buddies/<int:user_id>/trips/<int:trip_id>")
def buddy_trip(user_id: int, trip_id: int):
    buddy, found = access.buddy(user_id), access.shared_trip(user_id, trip_id)
    if buddy is None or found is None:
        abort(404)
    trip, dives = found
    return render_template("buddies/trip.html", buddy=buddy, trip=trip, dives=dives, sheet=sheet)


@bp.get("/buddies/<int:user_id>/dives/<int:dive_id>")
def buddy_dive(user_id: int, dive_id: int):
    buddy, dive = access.buddy(user_id), access.shared_dive(user_id, dive_id)
    if buddy is None or dive is None:
        abort(404)
    samples, cond = access.samples_and_conditions(user_id, dive)
    return render_template(
        "buddies/dive.html",
        buddy=buddy,
        dive=dive,
        samples=samples,
        cond=cond,
        my_dive=next(
            (
                c.mine
                for people in together.companions().values()
                for c in people
                if c.state == "together" and c.theirs and dive_id in c.theirs.ids
            ),
            None,
        ),
        sheet=sheet,
    )

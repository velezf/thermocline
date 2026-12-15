"""Dive routes: list, inbox, detail, samples, create, PATCH, DELETE."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime

from flask import jsonify, url_for

from ..auth import current_owner
from ..buddies.sharing import AUDIENCES, new_dive_audience
from ..db import get_db
from ..libdc import DIVEMODES
from .blueprint import (
    UTC_NOW_SQL,
    ApiError,
    bp,
    is_int,
    is_number,
    json_body,
    query_int,
    reject_unknown,
)
from .siteaccess import visible_site

SUMMARY_SQL = """
SELECT d.id, d.dive_number, d.start_local, d.duration_s, d.max_depth_m, d.min_temp_c,
       d.site_id, s.name AS site_name, s.lat, s.lon
FROM dive d LEFT JOIN site s ON s.id = d.site_id
WHERE d.user_id = ?
"""

SAMPLE_COLUMNS = (
    "t_s",
    "depth_m",
    "temp_c",
    "pressure_bar",
    "ppo2",
    "cns",
    "ndl_s",
    "deco_stop_m",
    "tts_s",
)

# User-editable columns (docs/api.md, PATCH /api/dives/<id>), grouped by validation rule.
TEXT_FIELDS = frozenset(
    {"title", "buddy", "divemaster", "suit", "tank", "entry", "tags", "journal"}
)
NONNEG_NUMBER_FIELDS = frozenset(
    {"visibility_m", "weight_kg", "start_pressure_bar", "end_pressure_bar"}
)
SHARING_FIELDS = frozenset({"audience", "notes_shared"})  # ADR 0057
PATCHABLE = TEXT_FIELDS | NONNEG_NUMBER_FIELDS | SHARING_FIELDS | {"rating", "trip_id"}

# A dive entered by hand (ADR 0052) is known by this fingerprint prefix alone; an imported
# dive's fingerprint is ``<serial>:<libdivecomputer fingerprint hex>`` (schema.sql).
MANUAL_PREFIX = "manual:"
# What a dive computer records. Only a manual dive changes these after it is created.
CORE_FIELDS = frozenset(
    {
        "start_local",
        "duration_s",
        "max_depth_m",
        "avg_depth_m",
        "min_temp_c",
        "max_temp_c",
        "dive_mode",
        "gases",
        "dive_number",
    }
)
REQUIRED = ("start_local", "duration_s", "max_depth_m")
CREATABLE = PATCHABLE | CORE_FIELDS | {"site_id"}
# The modes libdivecomputer reports, so a manual dive uses the same words as an imported one.
DIVE_MODES = tuple(DIVEMODES.values())
START_FORMAT = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?")


def is_manual(dive) -> bool:
    """True for a dive entered by hand (ADR 0052)."""
    return str(dive["fingerprint"]).startswith(MANUAL_PREFIX)


def get_dive_or_404(dive_id: int):
    """The signed-in account's dive, or 404 (someone else's answers the same as a missing one)."""
    row = (
        get_db()
        .execute("SELECT * FROM dive WHERE id = ? AND user_id = ?", (dive_id, current_owner()))
        .fetchone()
    )
    if row is None:
        raise ApiError("dive not found", 404)
    return row


def dive_json(dive_id: int) -> dict:
    """The ``Dive`` shape: all dive columns + ``site`` object or null + decoded ``gases``."""
    dive = dict(get_dive_or_404(dive_id))
    site = visible_site(dive["site_id"]) if dive["site_id"] is not None else None
    try:
        gases = json.loads(dive["gases_json"] or "[]")
    except ValueError:
        gases = []
    dive["site"] = site
    dive["gases"] = gases
    dive["manual"] = is_manual(dive)
    dive["notes_shared"] = bool(dive["notes_shared"])
    return dive


@bp.get("/dives")
def list_dives():
    site_id = query_int("site_id")
    if site_id is None:
        rows = get_db().execute(
            SUMMARY_SQL + " ORDER BY d.start_local DESC, d.id DESC", (current_owner(),)
        )
    else:
        rows = get_db().execute(
            SUMMARY_SQL + " AND d.site_id = ? ORDER BY d.start_local DESC, d.id DESC",
            (current_owner(), site_id),
        )
    return jsonify([dict(r) for r in rows])


@bp.get("/dives/inbox")
def inbox():
    rows = get_db().execute(
        SUMMARY_SQL + " AND d.site_id IS NULL ORDER BY d.start_local ASC, d.id ASC",
        (current_owner(),),
    )
    return jsonify([dict(r) for r in rows])


@bp.get("/dives/<int:dive_id>")
def get_dive(dive_id: int):
    return jsonify(dive_json(dive_id))


@bp.get("/dives/<int:dive_id>/samples")
def get_samples(dive_id: int):
    get_dive_or_404(dive_id)
    rows = get_db().execute(
        f"SELECT {', '.join(SAMPLE_COLUMNS)} FROM sample "
        "WHERE dive_id = ? AND user_id = ? ORDER BY t_s",
        (dive_id, current_owner()),
    )
    return jsonify([dict(r) for r in rows])


def _check_field(key: str, value) -> None:
    """A logbook field (or a new dive's ``site_id``), or a 400."""
    if key in TEXT_FIELDS:
        if not isinstance(value, str):
            raise ApiError(f"{key} must be a string")
    elif key in NONNEG_NUMBER_FIELDS:
        if value is not None and not (is_number(value) and value >= 0):
            raise ApiError(f"{key} must be a non-negative number or null")
    elif key == "rating":
        if value is not None and not (is_int(value) and 0 <= value <= 5):
            raise ApiError("rating must be an integer 0-5 or null")
    elif key == "audience":
        if value not in AUDIENCES:
            raise ApiError(f"audience must be one of: {', '.join(AUDIENCES)}")
    elif key == "notes_shared":
        if not isinstance(value, bool):
            raise ApiError("notes_shared must be true or false")
    elif key in ("trip_id", "site_id") and value is not None:
        table = key.removesuffix("_id")
        if not is_int(value):
            raise ApiError(f"{key} must be an integer or null")
        if table == "trip":  # the account's own trip; a site the account can see
            found = (
                get_db()
                .execute(
                    "SELECT 1 FROM trip WHERE id = ? AND user_id = ?", (value, current_owner())
                )
                .fetchone()
            )
        else:
            found = visible_site(value)
        if found is None:
            raise ApiError(f"{table} {value} does not exist")


def _start_local(value) -> str:
    """Local wall-clock time with no offset (schema.sql), stored as ``YYYY-MM-DDTHH:MM:SS``."""
    if not isinstance(value, str) or not START_FORMAT.fullmatch(value):
        raise ApiError(
            "start_local must be a local date and time, YYYY-MM-DDTHH:MM[:SS], with no UTC offset"
        )
    try:
        return datetime.fromisoformat(value).isoformat(timespec="seconds")
    except ValueError:
        raise ApiError(f"start_local {value} is not a real date and time") from None


def _gases_json(value) -> str:
    """``gases`` (fractions, as the ``Dive`` shape decodes them) as ``gases_json``."""
    shape = 'gases must be a list like [{"o2": 0.32, "he": 0}], with fractions'
    if not isinstance(value, list):
        raise ApiError(shape)
    gases = []
    for gas in value:
        if not isinstance(gas, dict) or not set(gas) <= {"o2", "he"}:
            raise ApiError(shape)
        o2, he = gas.get("o2"), gas.get("he", 0)
        if not (is_number(o2) and 0 < o2 <= 1):
            raise ApiError("a gas's o2 must be a fraction above 0 and at most 1")
        if not (is_number(he) and 0 <= he < 1):
            raise ApiError("a gas's he must be a fraction of at least 0 and below 1")
        if o2 + he > 1 + 1e-9:
            raise ApiError("a gas's o2 and he add up to more than 1")
        gases.append({"o2": float(o2), "he": float(he)})
    return json.dumps(gases)


def _core_value(key: str, value):
    """One core field's value as stored, or a 400 (ADR 0052)."""
    if key == "start_local":
        return _start_local(value)
    if key == "gases":
        return _gases_json(value)
    if key == "duration_s" and not (is_int(value) and value > 0):
        raise ApiError("duration_s must be a whole number of seconds above 0")
    if key == "max_depth_m" and not (is_number(value) and value > 0):
        raise ApiError("max_depth_m must be a number of metres above 0")
    if value is None:
        return None
    if key == "avg_depth_m" and not (is_number(value) and value >= 0):
        raise ApiError("avg_depth_m must be a non-negative number or null")
    if key in ("min_temp_c", "max_temp_c") and not is_number(value):
        raise ApiError(f"{key} must be a number or null")
    if key == "dive_mode" and value not in DIVE_MODES:
        raise ApiError(f"dive_mode must be one of {', '.join(DIVE_MODES)}, or null")
    if key == "dive_number" and not (is_int(value) and value > 0):
        raise ApiError("dive_number must be a whole number above 0, or null")
    return value


def _columns(body: dict, allowed: frozenset[str]) -> dict:
    """``body`` validated against ``allowed``, as column values (``gases`` → ``gases_json``)."""
    reject_unknown(body, allowed)
    if not body:
        raise ApiError(f"no fields to update; allowed: {', '.join(sorted(allowed))}")
    columns = {}
    for key, value in body.items():
        if key in CORE_FIELDS:
            columns["gases_json" if key == "gases" else key] = _core_value(key, value)
        else:
            _check_field(key, value)
            columns[key] = value
    return columns


def _check_ranges(dive: dict) -> None:
    """Rules across fields, on the dive as it would be stored."""
    avg, deepest = dive.get("avg_depth_m"), dive.get("max_depth_m")
    if avg is not None and deepest is not None and avg > deepest:
        raise ApiError("avg_depth_m cannot be deeper than max_depth_m")
    low, high = dive.get("min_temp_c"), dive.get("max_temp_c")
    if low is not None and high is not None and low > high:
        raise ApiError("min_temp_c cannot be warmer than max_temp_c")


@bp.post("/dives")
def create_dive():
    """A dive entered by hand (ADR 0052): a ``manual:<uuid4>`` fingerprint and no computer."""
    body = json_body()
    reject_unknown(body, CREATABLE)
    missing = [key for key in REQUIRED if body.get(key) is None]
    if missing:
        raise ApiError(f"{', '.join(missing)} {'is' if len(missing) == 1 else 'are'} required")
    columns = {
        "user_id": current_owner(),
        "fingerprint": f"{MANUAL_PREFIX}{uuid.uuid4()}",
        "audience": new_dive_audience(get_db(), current_owner()),
        **_columns(body, CREATABLE),
    }
    _check_ranges(columns)
    db = get_db()
    cur = db.execute(
        f"INSERT INTO dive ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
        tuple(columns.values()),
    )
    db.commit()
    dive_id = cur.lastrowid
    return jsonify(dive_json(dive_id)), 201, {"Location": url_for(".get_dive", dive_id=dive_id)}


# Batch edit (the logbook's "Edit details"): fields that repeat across a day or trip.
# Per-dive fields (journal, rating, visibility, pressures, trip) stay single-dive edits.
BULK_FIELDS = frozenset({"buddy", "divemaster", "suit", "tank", "entry", "weight_kg", "audience"})


def _merge_tags(existing: str, added: str) -> str:
    """``existing`` plus ``added`` (comma-separated), first spelling wins, case-insensitive."""
    seen: dict[str, str] = {}
    for tag in f"{existing},{added}".split(","):
        tag = tag.strip()
        if tag:
            seen.setdefault(tag.lower(), tag)
    return ", ".join(seen.values())


@bp.post("/dives/edit-bulk")
def bulk_edit_dives():
    """Set the same fields on several dives and add tags to each; all or nothing."""
    body = json_body()
    reject_unknown(body, {"dive_ids", "changes"})
    dive_ids, changes = body.get("dive_ids"), body.get("changes")
    if not isinstance(dive_ids, list) or not dive_ids or not all(map(is_int, dive_ids)):
        raise ApiError("dive_ids must be a non-empty list of integers")
    if not isinstance(changes, dict) or not changes:
        raise ApiError(
            f"changes must name at least one of: {', '.join(sorted(BULK_FIELDS | {'add_tags'}))}"
        )
    add_tags = changes.get("add_tags")
    if add_tags is not None and not isinstance(add_tags, str):
        raise ApiError("add_tags must be a string")
    fields = {k: v for k, v in changes.items() if k != "add_tags"}
    if fields:
        fields = _columns(fields, BULK_FIELDS)
    db = get_db()
    wanted = sorted(set(dive_ids))
    marks = ", ".join("?" * len(wanted))
    found = {
        r[0]: r[1]
        for r in db.execute(
            f"SELECT id, tags FROM dive WHERE user_id = ? AND id IN ({marks})",
            (current_owner(), *wanted),
        )
    }
    missing = [i for i in wanted if i not in found]
    if missing:
        raise ApiError(f"unknown dive id(s): {', '.join(map(str, missing))}", missing=missing)
    for dive_id in wanted:
        values = dict(fields)
        if add_tags:
            values["tags"] = _merge_tags(found[dive_id], add_tags)
        if values:
            db.execute(
                f"UPDATE dive SET {', '.join(f'{k} = ?' for k in values)}, updated_at = {UTC_NOW_SQL} "
                "WHERE id = ? AND user_id = ?",
                (*values.values(), dive_id, current_owner()),
            )
    db.commit()
    return jsonify({"updated": len(wanted)})


@bp.patch("/dives/<int:dive_id>")
def patch_dive(dive_id: int):
    dive = get_dive_or_404(dive_id)
    body = json_body()
    manual = is_manual(dive)
    core = sorted(set(body) & CORE_FIELDS)
    if core and not manual:
        them = "it" if len(core) == 1 else "them"
        raise ApiError(
            f"{', '.join(core)}: recorded by the dive computer; only a dive entered by hand "
            f"can change {them}"
        )
    fields = _columns(body, PATCHABLE | CORE_FIELDS if manual else PATCHABLE)
    if core:
        _check_ranges({**dict(dive), **fields})
    db = get_db()
    assignments = ", ".join(f"{k} = ?" for k in fields)
    db.execute(
        f"UPDATE dive SET {assignments}, updated_at = {UTC_NOW_SQL} WHERE id = ? AND user_id = ?",
        (*fields.values(), dive_id, current_owner()),
    )
    if fields.get("start_local", dive["start_local"]) != dive["start_local"]:
        # the snapshot described the old day and hour (ADR 0052, as ADR 0021 for a new place)
        db.execute(
            "DELETE FROM conditions_snapshot WHERE dive_id = ? AND user_id = ?",
            (dive_id, current_owner()),
        )
    db.commit()
    return jsonify(dive_json(dive_id))


@bp.delete("/dives/<int:dive_id>")
def delete_dive(dive_id: int):
    """Only a manual dive: an imported one would come back with the next import (ADR 0052).

    Its samples, raw log, conditions snapshot, course membership and photo rows go with it
    (``ON DELETE CASCADE`` in schema.sql); its site, trip and course stay.
    """
    dive = get_dive_or_404(dive_id)
    if not is_manual(dive):
        raise ApiError(
            "this dive came from a dive computer, and the next import of the same export "
            "would bring it back; only a dive entered by hand can be deleted",
            409,
        )
    db = get_db()
    try:
        db.execute("DELETE FROM dive WHERE id = ? AND user_id = ?", (dive_id, current_owner()))
        db.commit()
    except sqlite3.IntegrityError as err:
        db.rollback()
        raise ApiError(
            f"the dive could not be deleted: something still refers to it ({err})", 409
        ) from None
    return "", 204

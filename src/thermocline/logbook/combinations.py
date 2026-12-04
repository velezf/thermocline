"""Combined dives API: ``Combination`` = the ``combination`` columns + ``dive_ids`` + the whole
dive's ``start_local``, ``duration_s``, ``max_depth_m`` and ``min_temp_c`` (see docs/api.md).

A combination groups the logs of one dive (split by a brief surfacing, or the same dive on two
computers) as one row on the logbook list, and never merges them (ADR 0051). Nothing here writes
a part's ``dive`` row: create writes ``combination`` and ``combination_dive`` (replacing any
whole combinations it includes, ADR 0053), and delete (split) removes them. The rule for one dive is ``combine_problem``; the logbook's "Combine?" hint uses
it too, so it never offers what the API refuses.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from flask import Blueprint, jsonify

from ..auth import current_owner
from ..db import get_db
from . import sheet
from .courses import course_of_dives
from .trips import ApiError, clean_dive_ids, json_object

bp = Blueprint("logbook_combinations", __name__, url_prefix="/api/combinations")

# The logs of one dive: each starts less than this after the parts before it end (overlap is
# allowed). The one threshold for the API's rule and the logbook's "Combine?" hint.
COMBINE_GAP_S = 600

COLUMNS = ("id", "created_at")

_EPOCH = datetime(1970, 1, 1)


@bp.errorhandler(ApiError)
def _api_error(err: ApiError):
    return jsonify(err.body), err.status


# ---------------------------------------------------------------- the whole dive (pure)


def _seconds(start_local: str | None) -> float | None:
    """Wall-clock seconds of a ``start_local`` (no zone, so no daylight-saving jumps)."""
    try:
        return (datetime.fromisoformat(start_local) - _EPOCH).total_seconds()
    except (TypeError, ValueError):
        return None


def _span(part) -> tuple[float, float] | None:
    start = _seconds(part["start_local"])
    if start is None:
        return None
    return start, start + (part["duration_s"] or 0)


def union_s(parts) -> int | None:
    """Seconds covered by at least one part: the union of their time intervals, right for a
    split dive (the surface intervals are left out) and for overlapping computers alike."""
    if all(p["duration_s"] is None for p in parts):
        return None
    total, current = 0.0, None
    for start, end in sorted(s for s in map(_span, parts) if s):
        if current and start <= current[1]:
            current = (current[0], max(current[1], end))
            continue
        if current:
            total += current[1] - current[0]
        current = (start, end)
    if current:
        total += current[1] - current[0]
    return int(total)


def gaps_s(parts) -> list[float | None]:
    """For each part after the first (in dive order): seconds from the latest end of the parts
    before it to its start; negative when it overlaps them. None when a start is unreadable."""
    out: list[float | None] = []
    end = None
    for part in parts:
        span = _span(part)
        if end is not None:
            out.append(None if span is None else span[0] - end)
        if span is not None:
            end = span[1] if end is None else max(end, span[1])
    return out


def _extreme(parts, key: str, pick):
    values = [p[key] for p in parts if p[key] is not None]
    return pick(values) if values else None


def summary(parts) -> dict:
    """The whole dive from its parts (in dive order): the first start, the union of the
    times, the deepest depth, the coldest and warmest temperatures."""
    return {
        "start_local": parts[0]["start_local"],
        "duration_s": union_s(parts),
        "max_depth_m": _extreme(parts, "max_depth_m", max),
        "min_temp_c": _extreme(parts, "min_temp_c", min),
        "max_temp_c": _extreme(parts, "max_temp_c", max),
    }


def label(part) -> str:
    """``No. 41``, or the start time for a dive with no number."""
    if part["dive_number"] is not None:
        return f"No. {part['dive_number']}"
    return f"the {sheet.clock(part['start_local'])} dive"


def row_label(row) -> str:
    """A logbook row's name: ``No. 41`` for a dive, ``No. 41 + 42`` for a combination."""
    return f"No. {row.numbers}" if isinstance(row, Combined) else label(row)


def logs(row) -> list:
    """A logbook row's dive rows in dive order: a combination's parts, else the dive itself."""
    return list(row.parts) if isinstance(row, Combined) else [row]


def _duration_text(seconds: float) -> str:
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60:02d} min"


SAME = (
    ("site", "site_id", "at different sites (or one has none); give them one site first"),
    ("trip", "trip_id", "on different trips (or one is on none); put them on one trip first"),
    ("course", "course_id", "in different courses (or one is in none); put them in one first"),
)


def combine_problem(parts, course_of: dict) -> tuple[str, str] | None:
    """Why these dives cannot be combined as one dive: ``(reason, message)``, or None.

    ``parts``: dive rows in dive order (``start_local``, ``id``); ``course_of``: dive id ->
    course id. Reasons, checked in this order: ``gap`` (in dive order a part starts
    ``COMBINE_GAP_S`` or more after the parts before it end; overlap is fine), then ``site``,
    ``trip``, ``course`` (all parts must share each, where "none" is a value too).
    """
    for part, gap in zip(parts[1:], gaps_s(parts)):
        if gap is None:
            return "gap", f"{label(part)} has no readable start time."
        if gap >= COMBINE_GAP_S:
            return "gap", (
                f"{label(part)} starts {_duration_text(gap)} after the dive before it ends; "
                f"the logs of one dive are less than {COMBINE_GAP_S // 60} min apart."
            )
    for reason, key, why in SAME:
        values = {course_of.get(p["id"]) if key == "course_id" else p[key] for p in parts}
        if len(values) > 1:
            return reason, f"The logs are {why}."
    return None


class Combined:
    """A combination as one logbook entry. It reads like its first part's dive row
    (``entry["site_name"]``, ``entry["id"]`` is that part's id), except for the whole dive:
    ``start_local``, ``duration_s``, ``max_depth_m``, ``min_temp_c``, ``max_temp_c`` (see
    ``summary``), ``tags`` (every part's) and ``rating`` (the first part's that has one)."""

    def __init__(self, combination_id: int, parts: list):
        self.combination_id = combination_id
        self.parts = parts  # dive rows in dive order
        rated = [p["rating"] for p in parts if p["rating"]]
        tags = sheet.tag_list(",".join(p["tags"] or "" for p in parts))
        self.whole = {
            **summary(parts),
            "tags": ", ".join(tags),
            "rating": rated[0] if rated else None,
        }

    def __getitem__(self, key: str):
        return self.whole[key] if key in self.whole else self.parts[0][key]

    @property
    def first(self):
        return self.parts[0]

    @property
    def href(self) -> str:
        return f"/combinations/{self.combination_id}"

    @property
    def numbers(self) -> str:
        """``41 + 42`` (a dash for a dive with no number); three or more logs numbered one after
        another as a range, ``29–32``, so the logbook's No. column stays narrow (ADR 0053)."""
        nums = [p["dive_number"] for p in self.parts]
        if len(nums) > 2 and None not in nums and nums == list(range(nums[0], nums[0] + len(nums))):
            return f"{nums[0]}–{nums[-1]}"
        return " + ".join("—" if n is None else str(n) for n in nums)

    @property
    def search_words(self) -> list:
        """What the logbook filter matches in every part (as for a single dive's row)."""
        keys = (
            "dive_number",
            "title",
            "site_name",
            "site_area",
            "site_country",
            "source_site",
            "source_location",
            "buddy",
            "divemaster",
            "tags",
        )
        return [dict(p).get(k) for p in self.parts for k in keys]

    @property
    def computers(self) -> int:
        """How many computers logged the parts (vendor, model and serial as recorded)."""
        seen = {
            (p["computer_vendor"], p["computer_model"], p["computer_serial"])
            for p in self.parts
            if p["computer_vendor"] or p["computer_model"] or p["computer_serial"]
        }
        return len(seen)


def entries(dives, combination_of: dict) -> list:
    """Logbook entries from dive rows sorted by start (either direction): each dive on its
    own, or the parts of one combination as one ``Combined`` where its first part is. A part
    whose combination has no other part among ``dives`` stays on its own."""
    groups: dict[int, list] = {}
    for d in dives:
        cid = combination_of.get(d["id"])
        if cid is not None:
            groups.setdefault(cid, []).append(d)
    combined = {}
    for cid, parts in groups.items():
        if len(parts) > 1:
            parts.sort(key=lambda p: (p["start_local"], p["id"]))
            combined[parts[0]["id"]] = Combined(cid, parts)
    out = []
    for d in dives:
        if d["id"] in combined:
            out.append(combined[d["id"]])
        elif len(groups.get(combination_of.get(d["id"]), ())) < 2:
            out.append(d)
    return out


# ---------------------------------------------------------------- queries


def combination_of_dives(db: sqlite3.Connection) -> dict[int, int]:
    """``{dive_id: combination_id}`` for every dive in a combination."""
    rows = db.execute("SELECT * FROM combination_dive WHERE user_id = ?", (current_owner(),))
    return {r["dive_id"]: r["combination_id"] for r in rows}


def parts_of(db: sqlite3.Connection, combination_id: int, select: str = "SELECT dive.* FROM dive"):
    """The combination's dive rows in dive order; ``select`` may join more (``FROM dive`` last)."""
    return db.execute(
        f"{select} JOIN combination_dive ON combination_dive.dive_id = dive.id "
        "WHERE combination_dive.combination_id = ? AND combination_dive.user_id = ? "
        "ORDER BY dive.start_local, dive.id",
        (combination_id, current_owner()),
    ).fetchall()


def combined_for_dive(db: sqlite3.Connection, dive_id: int) -> Combined | None:
    row = db.execute(
        "SELECT combination_id FROM combination_dive WHERE dive_id = ? AND user_id = ?",
        (dive_id, current_owner()),
    ).fetchone()
    if row is None:
        return None
    return Combined(row["combination_id"], parts_of(db, row["combination_id"]))


def load_combination(db: sqlite3.Connection, combination_id: int) -> sqlite3.Row:
    row = db.execute(
        "SELECT * FROM combination WHERE id = ? AND user_id = ?", (combination_id, current_owner())
    ).fetchone()
    if row is None:
        raise ApiError(404, "combination not found")
    return row


def combination_dict(db: sqlite3.Connection, row) -> dict:
    """The contract's ``Combination``."""
    parts = parts_of(db, row["id"])
    whole = summary(parts)
    return {
        **{c: row[c] for c in COLUMNS},
        "dive_ids": [p["id"] for p in parts],
        **{k: whole[k] for k in ("start_local", "duration_s", "max_depth_m", "min_temp_c")},
    }


# ---------------------------------------------------------------- routes


@bp.post("")
def create_combination():
    db = get_db()
    body = json_object(("dive_ids",))
    if "dive_ids" not in body:
        raise ApiError(400, "dive_ids must be a list of integers")
    ids = clean_dive_ids(body["dive_ids"], db)
    if len(ids) < 2:
        raise ApiError(400, "combine at least two dives")
    owner = current_owner()
    q = (
        f"SELECT * FROM dive WHERE user_id = ? AND id IN ({','.join('?' * len(ids))}) "
        "ORDER BY start_local, id"
    )
    parts = db.execute(q, (owner, *ids)).fetchall()
    absorbed = _absorbed(db, ids, {p["id"]: p for p in parts})
    problem = combine_problem(parts, course_of_dives(db))
    if problem:
        raise ApiError(409, problem[1], reason=problem[0])
    for combination_id in absorbed:
        _remove(db, combination_id)
    cur = db.execute("INSERT INTO combination (user_id) VALUES (?)", (owner,))
    db.executemany(
        "INSERT INTO combination_dive (dive_id, user_id, combination_id) VALUES (?, ?, ?)",
        [(i, owner, cur.lastrowid) for i in ids],
    )
    db.commit()
    return jsonify(combination_dict(db, load_combination(db, cur.lastrowid))), 201


def _absorbed(db: sqlite3.Connection, ids: list[int], by_id: dict) -> list[int]:
    """The combinations that combining ``ids`` replaces: each one whose parts are all among
    ``ids`` (a combined dive taking more logs, or two combined dives joining). 409 when a
    combination is only partly included (that would take a log out of it), or when ``ids`` are
    exactly one combination already (nothing to combine)."""
    taken = combination_of_dives(db)
    members: dict[int, set[int]] = {}
    for dive_id, combination_id in taken.items():
        members.setdefault(combination_id, set()).add(dive_id)
    wanted = set(ids)
    partial = [i for i in ids if i in taken and not members[taken[i]] <= wanted]
    if partial:
        names = ", ".join(label(by_id[i]) for i in partial)
        verb = "is" if len(partial) == 1 else "are"
        raise ApiError(
            409,
            f"{names} {verb} part of a combined dive whose other logs are not included; "
            "include them all or split it first",
            reason="combined",
            combined=partial,
        )
    absorbed = sorted({taken[i] for i in ids if i in taken})
    if len(absorbed) + sum(i not in taken for i in ids) < 2:
        raise ApiError(
            409,
            "These logs are already one combined dive.",
            reason="combined",
            combined=list(ids),
        )
    return absorbed


def _remove(db: sqlite3.Connection, combination_id: int) -> None:
    """Delete a combination's own rows (never a part's): split, or replaced by a larger one."""
    # the parts cascade; delete them explicitly too so it holds without the pragma
    owner = current_owner()
    db.execute(
        "DELETE FROM combination_dive WHERE combination_id = ? AND user_id = ?",
        (combination_id, owner),
    )
    db.execute("DELETE FROM combination WHERE id = ? AND user_id = ?", (combination_id, owner))


@bp.get("/<int:combination_id>")
def get_combination(combination_id: int):
    db = get_db()
    return jsonify(combination_dict(db, load_combination(db, combination_id)))


@bp.delete("/<int:combination_id>")
def split_combination(combination_id: int):
    db = get_db()
    load_combination(db, combination_id)
    _remove(db, combination_id)
    db.commit()
    return "", 204

"""Server-rendered logbook pages: the dive sheet, the logbook list, trip and course pages,
and the combined view of one dive's logs (ADR 0051).

Values reach templates in SI; the browser formats them with static/js/units.js. Each
quantity is rendered with its SI value in ``data-si`` and a metric fallback text.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from itertools import pairwise

from flask import Blueprint, abort, render_template

from .. import web
from ..api.areas import AREA_NEAR_M
from ..api.dives import DIVE_MODES, is_manual
from ..api.siteaccess import my_site_rows, site_rows, visible_site
from ..api.sites import my_dive_counts
from ..auth import current_owner
from ..buddies import together
from ..db import get_db
from . import combinations, sheet
from .courses import all_courses, course_of_dives
from .trips import all_trips

bp = Blueprint("logbook", __name__)

SAMPLE_COLS = (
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

# Every use adds "WHERE dive.user_id = ?" (or a join, then it): the signed-in account's dives.
LIST_SQL = """
    SELECT dive.*, site.name AS site_name, site.area AS site_area, site.country AS site_country
    FROM dive LEFT JOIN site ON site.id = dive.site_id
"""


def your_tags(db: sqlite3.Connection) -> list[dict]:
    """Every tag in the log with how many dives carry it (tag suggestions, ADR 0031)."""
    rows = db.execute("SELECT tags FROM dive WHERE user_id = ? AND tags <> ''", (current_owner(),))
    return sheet.tag_counts(r["tags"] for r in rows)


@bp.app_template_global()
def metric(value, kind: str, digits: int | None = None) -> str:
    """Fallback text for a quantity before units.js formats it (SI, which is metric)."""
    if value is None:
        return "—"
    unit, default = {
        "depth": ("m", 1),
        "temp": ("°C", 0),
        "pressure": ("bar", 0),
        "weight": ("kg", 1),
        "knots": ("m/s", 1),
    }[kind]
    d = default if digits is None else digits
    return f"{value:.{d}f} {unit}"


@bp.app_template_filter("si")
def si_attr(value) -> str:
    """The ``data-si`` attribute text: the stored value, or empty for null."""
    return "" if value is None else str(value)


def _neighbour(db: sqlite3.Connection, dive: sqlite3.Row, older: bool):
    op, order = ("<", "DESC") if older else (">", "ASC")
    return db.execute(
        f"SELECT id, dive_number, start_local, duration_s FROM dive "
        f"WHERE user_id = ? AND (start_local, id) {op} (?, ?) "
        f"ORDER BY start_local {order}, id {order} LIMIT 1",
        (current_owner(), dive["start_local"], dive["id"]),
    ).fetchone()


def _gases(gases_json: str) -> list:
    try:
        gases = json.loads(gases_json or "[]")
    except ValueError:
        return []
    return gases if isinstance(gases, list) else []


@bp.get("/dives/<int:dive_id>")
def dive_sheet(dive_id: int):
    db = get_db()
    owner = current_owner()
    dive = db.execute(
        "SELECT * FROM dive WHERE id = ? AND user_id = ?", (dive_id, owner)
    ).fetchone()
    if dive is None:
        abort(404)
    site = trip = None
    if dive["site_id"] is not None:
        site = visible_site(dive["site_id"])
    if dive["trip_id"] is not None:
        trip = db.execute(
            "SELECT id, name FROM trip WHERE id = ? AND user_id = ?", (dive["trip_id"], owner)
        ).fetchone()
    course = db.execute(
        "SELECT course.id, course.name, course.agency FROM course_dive "
        "JOIN course ON course.id = course_dive.course_id "
        "WHERE course_dive.dive_id = ? AND course_dive.user_id = ?",
        (dive_id, owner),
    ).fetchone()
    combined = combinations.combined_for_dive(db, dive_id)
    prev, nxt = _neighbour(db, dive, older=True), _neighbour(db, dive, older=False)
    samples = [
        dict(r)
        for r in db.execute(
            f"SELECT {', '.join(SAMPLE_COLS)} FROM sample "
            "WHERE dive_id = ? AND user_id = ? ORDER BY t_s",
            (dive_id, owner),
        )
    ]
    cond = db.execute(
        "SELECT * FROM conditions_snapshot WHERE dive_id = ? AND user_id = ?", (dive_id, owner)
    ).fetchone()
    used = None
    if dive["start_pressure_bar"] is not None and dive["end_pressure_bar"] is not None:
        used = dive["start_pressure_bar"] - dive["end_pressure_bar"]
    dive_data = {
        **dict(dive),
        "site": dict(site) if site else None,
        "gases": _gases(dive["gases_json"]),
    }
    people = together.companions(dive_id).get(dive_id, [])
    return render_template(
        "logbook/dive.html",
        people=people,
        buddy_profiles=together.profiles(dive, people),
        dive=dive,
        site=site,
        trip=trip,
        course=course,
        combined=combined,
        your_tags=your_tags(db),
        prev=prev,
        next=nxt,
        samples=samples,
        cond=cond,
        dive_data=dive_data,
        gases=sheet.gas_labels(dive["gases_json"]),
        tags=sheet.tag_list(dive["tags"]),
        used_bar=used,
        surface_interval=sheet.surface_interval_s(prev, dive["start_local"]),
        sources=sheet.sources_lines(cond["sources_json"], dive["start_local"][:10]) if cond else [],
        sheet=sheet,
        # One MapLibre pin and one basemap, owned by thermocline.web (ADR 0016); the
        # pin itself reaches the template through web's `maplibre` context processor.
        ocean_tiles=web.ESRI_OCEAN_BASE_TILES,
        ocean_maxzoom=web.ESRI_OCEAN_MAXZOOM,
        ocean_attribution=web.ESRI_OCEAN_ATTRIBUTION,
        land_tiles=web.ESRI_WORLD_TOPO_TILES,
        land_minzoom=web.LAND_FALLBACK_MINZOOM,
        land_attribution=web.ESRI_WORLD_TOPO_ATTRIBUTION,
    )


@bp.get("/logbook")
def logbook():
    db = get_db()
    dives = db.execute(
        LIST_SQL + " WHERE dive.user_id = ? ORDER BY dive.start_local DESC, dive.id DESC",
        (current_owner(),),
    ).fetchall()
    # one row per single dive or combination (ADR 0051); a row reads like its first dive
    rows = combinations.entries(dives, combinations.combination_of_dives(db))
    deepest = None
    for d in rows:
        if d["max_depth_m"] is not None and (
            deepest is None or d["max_depth_m"] > deepest["max_depth_m"]
        ):
            deepest = d
    # consecutive dives of one trip sit under one header row, and within it consecutive
    # dives of one course under another (ADRs 0030, 0037)
    course_of = course_of_dives(db)
    courses = {c["id"]: c for c in all_courses(db)}
    course_size = Counter(course_of[d["id"]] for d in rows if d["id"] in course_of)
    trip_of = {d["id"]: d["trip_id"] for d in rows if d["trip_id"] is not None}
    trips = {t["id"]: t for t in all_trips(db)}
    trip_starts: dict[int, list[str]] = {}
    for d in rows:
        if d["trip_id"] is not None:
            trip_starts.setdefault(d["trip_id"], []).append(d["start_local"])
    by_id = {d["id"]: d for d in rows}
    runs = [
        {
            "trip": trips[tid] if tid is not None else None,
            "size": len(trip_starts.get(tid, [])),
            "shown": len(trip_ids),
            "range": sheet.date_range(trip_starts.get(tid, [])),
            "courses": [
                {
                    "course": courses[cid] if cid is not None else None,
                    "size": course_size.get(cid, 0),
                    "dives": [by_id[i] for i in ids],
                }
                for cid, ids in sheet.group_runs(trip_ids, course_of)
            ],
        }
        for tid, trip_ids in sheet.group_runs([d["id"] for d in rows], trip_of)
    ]
    course_data = [
        {
            "id": c["id"],
            "name": c["name"],
            "agency": c["agency"],
            "dive_ids": [d["id"] for d in reversed(dives) if course_of.get(d["id"]) == c["id"]],
        }
        for c in courses.values()
    ]
    trip_data = [
        {
            "id": t["id"],
            "name": t["name"],
            "dive_ids": [d["id"] for d in reversed(dives) if d["trip_id"] == t["id"]],
        }
        for t in trips.values()
    ]
    return render_template(
        "logbook/logbook.html",
        people=together.companions(),
        dives=rows,
        runs=runs,
        hints=combine_hints(rows, course_of),
        course_of=course_of,
        courses=courses,
        course_data=course_data,
        trip_data=trip_data,
        your_tags=your_tags(db),
        total_s=sum(d["duration_s"] or 0 for d in rows),
        deepest=deepest,
        sheet=sheet,
    )


def combine_hints(rows, course_of: dict) -> dict[int, dict]:
    """The "Combine?" hints, keyed by the newer row of each pair (rows are newest first): two
    consecutive rows, single dives or combinations, whose logs the combinations API would accept
    as one dive (ADRs 0051, 0053). ``ids``: every log of both rows; ``rows``: the two rows' ids,
    newer first; the gap is from the older row's latest end to the newer row's start."""
    hints = {}
    for newer, older in pairwise(rows):
        older_logs, newer_logs = combinations.logs(older), combinations.logs(newer)
        together = sorted(older_logs + newer_logs, key=lambda p: (p["start_local"], p["id"]))
        if combinations.combine_problem(together, course_of):
            continue
        gap = combinations.gaps_s(older_logs + newer_logs)[len(older_logs) - 1]
        names = f"{combinations.row_label(older)} and {combinations.row_label(newer)}"
        hints[newer["id"]] = {
            "ids": [p["id"] for p in older_logs + newer_logs],
            "rows": [newer["id"], older["id"]],
            "names": names,
            "text": "the logs overlap" if gap < 0 else f"{sheet.minutes(gap)} apart",
        }
    return hints


def _entries(db: sqlite3.Connection, dives) -> list:
    """A trip's or course's dives with each combination as one entry (ADR 0051)."""
    return combinations.entries(dives, combinations.combination_of_dives(db))


def _trip_dives(db: sqlite3.Connection, trip_id: int) -> list[sqlite3.Row]:
    return db.execute(
        LIST_SQL
        + " WHERE dive.user_id = ? AND dive.trip_id = ? ORDER BY dive.start_local, dive.id",
        (current_owner(), trip_id),
    ).fetchall()


@bp.get("/trips")
def trips():
    db = get_db()
    rows = []
    for t in all_trips(db):
        dives = _trip_dives(db, t["id"])
        rows.append(
            {
                "trip": t,
                "count": len(_entries(db, dives)),
                "range": sheet.date_range(d["start_local"] for d in dives),
                "sites": list(dict.fromkeys(d["site_name"] for d in dives if d["site_name"])),
            }
        )
    return render_template("logbook/trips.html", trips=rows, sheet=sheet)


@bp.get("/trips/<int:trip_id>")
def trip_page(trip_id: int):
    db = get_db()
    trip = db.execute(
        "SELECT * FROM trip WHERE id = ? AND user_id = ?", (trip_id, current_owner())
    ).fetchone()
    if trip is None:
        abort(404)
    dives = _trip_dives(db, trip_id)
    # every dive, for the membership picker (with the trip each one is in now)
    everything = db.execute(
        """
        SELECT dive.id, dive.dive_number, dive.start_local, dive.trip_id,
               site.name AS site_name, trip.name AS trip_name
        FROM dive
        LEFT JOIN site ON site.id = dive.site_id
        LEFT JOIN trip ON trip.id = dive.trip_id
        WHERE dive.user_id = ?
        ORDER BY dive.start_local DESC, dive.id DESC
        """,
        (current_owner(),),
    ).fetchall()
    shown = _entries(db, dives)
    return render_template(
        "logbook/trip.html",
        trip=trip,
        dives=shown,
        all_dives=everything,
        date_range=sheet.date_range(d["start_local"] for d in dives),
        total_s=sum(d["duration_s"] or 0 for d in shown),
        trip_data={**dict(trip), "dive_ids": [d["id"] for d in dives]},
        shared_dives=sum(d["audience"] == "buddies" for d in dives),
        sheet=sheet,
    )


# ---------------------------------------------------------------- courses


def _course_dives(db: sqlite3.Connection, course_id: int) -> list[sqlite3.Row]:
    return db.execute(
        LIST_SQL + " JOIN course_dive ON course_dive.dive_id = dive.id"
        " WHERE dive.user_id = ? AND course_dive.course_id = ?"
        " ORDER BY dive.start_local, dive.id",
        (current_owner(), course_id),
    ).fetchall()


@bp.get("/courses")
def courses_page():
    db = get_db()
    rows = []
    for c in all_courses(db):
        dives = _course_dives(db, c["id"])
        rows.append(
            {
                "course": c,
                "count": len(_entries(db, dives)),
                "range": sheet.date_range(d["start_local"] for d in dives),
                "sites": list(dict.fromkeys(d["site_name"] for d in dives if d["site_name"])),
            }
        )
    return render_template("logbook/courses.html", courses=rows, sheet=sheet)


@bp.get("/courses/<int:course_id>")
def course_page(course_id: int):
    db = get_db()
    course = db.execute(
        "SELECT * FROM course WHERE id = ? AND user_id = ?", (course_id, current_owner())
    ).fetchone()
    if course is None:
        abort(404)
    dives = _course_dives(db, course_id)
    # every dive, for the membership picker (with the course each one is in now)
    everything = db.execute(
        """
        SELECT dive.id, dive.dive_number, dive.start_local, site.name AS site_name,
               course_dive.course_id, course.name AS course_name
        FROM dive
        LEFT JOIN site ON site.id = dive.site_id
        LEFT JOIN course_dive ON course_dive.dive_id = dive.id
        LEFT JOIN course ON course.id = course_dive.course_id
        WHERE dive.user_id = ?
        ORDER BY dive.start_local DESC, dive.id DESC
        """,
        (current_owner(),),
    ).fetchall()
    shown = _entries(db, dives)
    return render_template(
        "logbook/course.html",
        course=course,
        dives=shown,
        all_dives=everything,
        date_range=sheet.date_range(d["start_local"] for d in dives),
        total_s=sum(d["duration_s"] or 0 for d in shown),
        course_data={**dict(course), "dive_ids": [d["id"] for d in dives]},
        sheet=sheet,
    )


# ---------------------------------------------------------------- combined dives


@bp.get("/combinations/<int:combination_id>")
def combination_page(combination_id: int):
    """One dive's logs, each session from its own computer, with its own profile (ADR 0051)."""
    db = get_db()
    parts = combinations.parts_of(db, combination_id, LIST_SQL)
    if not parts:
        abort(404)
    whole = combinations.Combined(combination_id, parts)
    first = whole.first
    site = trip = None
    if first["site_id"] is not None:
        site = visible_site(first["site_id"])
    owner = current_owner()
    if first["trip_id"] is not None:
        trip = db.execute(
            "SELECT id, name FROM trip WHERE id = ? AND user_id = ?", (first["trip_id"], owner)
        ).fetchone()
    course = db.execute(
        "SELECT course.id, course.name, course.agency FROM course_dive "
        "JOIN course ON course.id = course_dive.course_id "
        "WHERE course_dive.dive_id = ? AND course_dive.user_id = ?",
        (first["id"], owner),
    ).fetchone()
    samples = {
        p["id"]: [
            dict(r)
            for r in db.execute(
                f"SELECT {', '.join(SAMPLE_COLS)} FROM sample "
                "WHERE dive_id = ? AND user_id = ? ORDER BY t_s",
                (p["id"], owner),
            )
        ]
        for p in parts
    }
    gaps = [None, *combinations.gaps_s(parts)]
    has_conditions = db.execute(
        "SELECT 1 FROM conditions_snapshot WHERE dive_id = ? AND user_id = ?", (first["id"], owner)
    ).fetchone()
    return render_template(
        "logbook/combination.html",
        people=together.companions(first["id"]).get(first["id"], []),
        whole=whole,
        sessions=list(zip(parts, gaps)),
        site=site,
        trip=trip,
        course=course,
        samples=samples,
        has_conditions=has_conditions is not None,
        # parts another page moved apart since (one part's site, trip or course changed)
        problem=combinations.combine_problem(parts, course_of_dives(db)),
        label=combinations.label,
        sheet=sheet,
    )


# ---------------------------------------------------------------- sites by area


@bp.get("/sites")
def sites_page():
    # your sites: created, dived or noted (ADR 0055); the catalog is search and the map
    counts = my_dive_counts()
    rows = [
        {**r, **counts.get(r["id"], {"dive_count": 0, "last_dived": None})} for r in my_site_rows()
    ]
    groups = sheet.site_groups(rows)
    # the named areas, for the "Set area" box: an existing name brings its country
    area_data = sorted(
        (
            {"area": a["area"], "country": g["country"]}
            for g in groups
            for a in g["areas"]
            if a["area"]
        ),
        key=lambda x: (x["area"].lower(), x["country"].lower()),
    )
    # each site's editable fields, for Edit on one selected site (ADR 0039)
    site_data = [
        {
            "id": r["id"],
            "name": r["name"],
            "kind": r["kind"],
            "area": r["area"],
            "country": r["country"],
            "wishlist": bool(r["wishlist"]),
            "notes": r["notes"],
            "lat": r["lat"],
            "lon": r["lon"],
            "editable": r["editable"],
            "visibility": r["visibility"],
        }
        for r in rows
    ]
    return render_template(
        "logbook/sites.html",
        groups=groups,
        area_data=area_data,
        site_data=site_data,
        missing=sum(1 for r in rows if not r["area"] or not r["country"]),
        area_near_km=round(AREA_NEAR_M / 1000),
        total=len(rows),
        sheet=sheet,
    )


# ---------------------------------------------------------------- dives entered by hand


@bp.app_template_test("manual")
def manual_dive(dive) -> bool:
    """``{% if dive is manual %}``: a dive entered by hand (ADR 0052)."""
    return is_manual(dive)


@bp.app_template_global()
def dive_modes() -> tuple[str, ...]:
    """The modes a dive entered by hand can take: the words imported dives use."""
    return DIVE_MODES


@bp.get("/dives/new")
def new_dive():
    """The form for a dive entered by hand; it saves through ``POST /api/dives`` (ADR 0052)."""
    rows = site_rows()  # the sites the account can log a dive at
    return render_template("logbook/dive_new.html", site_groups=sheet.site_groups(rows))

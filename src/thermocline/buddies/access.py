"""What one account may see of another's dives (ADR 0057), decided here only.

- **Buddies** are two enabled accounts with an ``accepted`` row in ``buddy``.
- **A buddy's dive** is readable while they are buddies and its ``audience`` is ``buddies``.
  Every query checks both itself, so ending the connection or making a dive private works at
  once.
- **The fields** are the lists below, never ``SELECT *``: a column added to ``dive`` later stays
  private until someone adds it here. The journal comes only with ``notes_shared``.
- **A trip** shows when its own ``audience`` is ``buddies`` and at least one of its dives shows; its
  dates and count come from those dives alone (ADR 0067).
- **The site** comes with it when it is a shared one. Of a private site a buddy learns only that
  the dive was at one (ADR 0055).
"""

from __future__ import annotations

import sqlite3

from ..auth import current_owner
from ..db import get_db

# The sheet: what happened on the dive. Not who was there, the gear, tags, or the computer.
DIVE_FIELDS = (
    "id",
    "dive_number",
    "title",
    "start_local",
    "duration_s",
    "max_depth_m",
    "avg_depth_m",
    "min_temp_c",
    "max_temp_c",
    "rating",
    "notes_shared",
)
SAMPLE_FIELDS = ("t_s", "depth_m", "temp_c", "ndl_s", "deco_stop_m")
CONDITION_FIELDS = (
    "sst_c",
    "current_speed_ms",
    "current_dir_deg",
    "chlorophyll_mg_m3",
    "kd490_per_m",
    "wave_height_m",
    "moon_phase",
    "moon_illumination",
    "dhw_c_weeks",
    "bleaching_alert",
)
# Parameters: the owner of the dives, then the viewer (twice). True while they are buddies.
_ARE_BUDDIES = """
EXISTS (
    SELECT 1 FROM buddy JOIN user owner ON owner.id = ? AND owner.disabled_at IS NULL
    WHERE buddy.status = 'accepted'
      AND buddy.user_a = min(owner.id, ?) AND buddy.user_b = max(owner.id, ?)
)
"""
_SHARED_DIVES = f"""
SELECT {", ".join(f"dive.{f}" for f in DIVE_FIELDS)},
       CASE WHEN dive.notes_shared THEN dive.journal ELSE '' END AS journal,
       site.id AS site_id, site.name AS site_name, site.area AS site_area,
       site.country AS site_country, site.lat AS site_lat, site.lon AS site_lon,
       (dive.site_id IS NOT NULL AND site.id IS NULL) AS at_private_site,
       trip.id AS trip_id, trip.name AS trip_name
FROM dive LEFT JOIN site ON site.id = dive.site_id AND site.visibility = 'shared'
     LEFT JOIN trip ON trip.id = dive.trip_id AND trip.user_id = dive.user_id
                    AND trip.audience = 'buddies'
WHERE dive.user_id = ? AND dive.audience = 'buddies' AND {_ARE_BUDDIES}
"""


def buddy(user_id: int) -> sqlite3.Row | None:
    """The account ``user_id`` (id, name) if it is the signed-in account's buddy."""
    me = current_owner()
    return (
        get_db()
        .execute(
            f"SELECT id, name FROM user WHERE id = ? AND {_ARE_BUDDIES}", (user_id, user_id, me, me)
        )
        .fetchone()
    )


def shared_dives(user_id: int) -> list[sqlite3.Row]:
    """The dives ``user_id`` shares with the signed-in account, newest first."""
    me = current_owner()
    return (
        get_db()
        .execute(
            _SHARED_DIVES + " ORDER BY dive.start_local DESC, dive.id DESC",
            (user_id, user_id, me, me),
        )
        .fetchall()
    )


def shared_dive(user_id: int, dive_id: int) -> sqlite3.Row | None:
    """One dive of ``user_id``'s, if the signed-in account may see it."""
    me = current_owner()
    return (
        get_db()
        .execute(_SHARED_DIVES + " AND dive.id = ?", (user_id, user_id, me, me, dive_id))
        .fetchone()
    )


def shared_trips(user_id: int) -> list[dict]:
    """The trips ``user_id`` shares, newest first: ``{id, name, dives, first_dive, last_dive}``."""
    trips: dict[int, dict] = {}
    for dive in shared_dives(user_id):  # newest first
        if dive["trip_id"] is None:
            continue
        trip = trips.setdefault(
            dive["trip_id"],
            {
                "id": dive["trip_id"],
                "name": dive["trip_name"],
                "dives": 0,
                "last_dive": dive["start_local"],
            },
        )
        trip["dives"] += 1
        trip["first_dive"] = dive["start_local"]
    return list(trips.values())


def shared_trip(user_id: int, trip_id: int) -> tuple[dict, list[sqlite3.Row]] | None:
    """One of them, with ``notes_shared`` and ``journal``, and its shared dives in dive order."""
    trip = next((t for t in shared_trips(user_id) if t["id"] == trip_id), None)
    if trip is None:
        return None
    notes = (
        get_db()
        .execute(
            "SELECT notes_shared, CASE WHEN notes_shared THEN journal ELSE '' END AS journal "
            "FROM trip WHERE id = ? AND user_id = ? AND audience = 'buddies'",
            (trip_id, user_id),
        )
        .fetchone()
    )
    dives = [d for d in reversed(shared_dives(user_id)) if d["trip_id"] == trip_id]
    return {**trip, **dict(notes)}, dives


def samples_and_conditions(user_id: int, dive: sqlite3.Row) -> tuple[list[dict], dict | None]:
    """The profile and ocean conditions of a dive ``shared_dive`` returned."""
    db, key = get_db(), (dive["id"], user_id)
    samples = db.execute(
        f"SELECT {', '.join(SAMPLE_FIELDS)} FROM sample WHERE dive_id = ? AND user_id = ? "
        "ORDER BY t_s",
        key,
    )
    conditions = db.execute(
        f"SELECT {', '.join(CONDITION_FIELDS)} FROM conditions_snapshot "
        "WHERE dive_id = ? AND user_id = ?",
        key,
    ).fetchone()
    return [dict(s) for s in samples], dict(conditions) if conditions else None


# What matching two dives needs (together.py): when and where, and which logs are one dive. A
# private site counts as none, so a match never tells where one is.
_TO_MATCH = """
SELECT dive.id, dive.user_id, user.name, dive.dive_number, dive.start_local, dive.duration_s,
       dive.audience, site.id AS site_id, site.name AS site_name, site.lat AS site_lat,
       site.lon AS site_lon, combination_dive.combination_id
FROM dive JOIN user ON user.id = dive.user_id
     LEFT JOIN site ON site.id = dive.site_id AND site.visibility = 'shared'
     LEFT JOIN combination_dive ON combination_dive.dive_id = dive.id
"""


def own_dives_to_match() -> list[sqlite3.Row]:
    return get_db().execute(_TO_MATCH + " WHERE dive.user_id = ?", (current_owner(),)).fetchall()


def shared_dives_to_match() -> list[sqlite3.Row]:
    """Every dive any buddy shares with the signed-in account."""
    return (
        get_db()
        .execute(
            _TO_MATCH
            + """
            JOIN buddy ON buddy.status = 'accepted'
                 AND buddy.user_a = min(dive.user_id, ?1) AND buddy.user_b = max(dive.user_id, ?1)
            WHERE dive.user_id <> ?1 AND dive.audience = 'buddies' AND user.disabled_at IS NULL
            """,
            (current_owner(),),
        )
        .fetchall()
    )


def depths(user_id: int, dive_id: int) -> list[sqlite3.Row]:
    """A shared dive's depth line alone, to draw beside mine; empty if I may not see it."""
    if shared_dive(user_id, dive_id) is None:
        return []
    return (
        get_db()
        .execute(
            "SELECT t_s, depth_m FROM sample WHERE dive_id = ? AND user_id = ? "
            "AND depth_m IS NOT NULL ORDER BY t_s",
            (dive_id, user_id),
        )
        .fetchall()
    )

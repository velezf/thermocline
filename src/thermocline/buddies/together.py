"""Dives done together (ADRs 0057, 0066).

Two buddies' dives **match** when both are open to buddies, both are at shared sites no more
than ``SAME_PLACE_M`` apart, they started within ``SAME_START_S`` of each other and they overlap.
Start times are each computer's wall clock at the same place. Matches are worked out when
someone looks, never stored, so placing a dive, accepting a buddy or making a dive private
counts at once.

What is stored (``dived_with``) is what each of the two said: ``yes``, ``no`` or nothing yet. To
the signed-in account a pair reads:

- ``together``: both said yes. The name stays even when the other's dive is no longer shown.
- ``asking``: they said yes and wait for me.
- ``asked``: I said yes and wait; also when they said no, which I'm not told.
- ``suggested``: the dives match and neither has said anything.

After my ``no``, or theirs while I've said nothing, there is nothing to show. A combined dive
(ADR 0051) is one dive here: an answer about any of its logs is an answer about all.
"""

from __future__ import annotations

import sqlite3
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta

from ..api.geo import haversine_m
from ..auth import current_owner
from ..db import get_db
from . import access

SAME_START_S = 20 * 60
SAME_PLACE_M = 300
ORDER = {"together": 0, "asking": 1, "suggested": 2, "asked": 3}


class Whole:
    """One dive: a log, or the logs of a combined dive, in dive order."""

    def __init__(self, logs: list[sqlite3.Row]):
        self.logs = sorted(logs, key=lambda d: (d["start_local"], d["id"]))
        self.first = self.logs[0]
        self.ids = frozenset(d["id"] for d in self.logs)
        spans = [s for s in map(_span, self.logs) if s]
        self.start = min((s[0] for s in spans), default=None)
        self.end = max((s[1] for s in spans), default=None)

    @property
    def id(self) -> int:
        return self.first["id"]


@dataclass(frozen=True)
class Companion:
    """Someone on one of my dives, or who may have been."""

    user_id: int
    name: str
    state: str  # together | asking | suggested | asked
    mine: Whole
    theirs: Whole | None  # None once their dive is no longer shown to me
    pair: tuple[int, int]  # (my log, their log) the answers are about

    @property
    def href(self) -> str | None:
        return f"/buddies/{self.user_id}/dives/{self.theirs.id}" if self.theirs else None


def _span(dive) -> tuple[datetime, datetime] | None:
    try:
        start = datetime.fromisoformat(dive["start_local"])
    except (TypeError, ValueError):
        return None
    return start, start + timedelta(seconds=dive["duration_s"] or 0)


def _wholes(rows) -> list[Whole]:
    groups: dict[tuple, list] = {}
    for row in rows:
        combined = row["combination_id"]
        key = ("one", row["id"]) if combined is None else ("combined", combined)
        groups.setdefault(key, []).append(row)
    return [Whole(logs) for logs in groups.values()]


def match(mine: Whole, theirs: Whole) -> float | None:
    """Seconds between the two starts if these could be the same dive, else None."""
    if mine.start is None or theirs.start is None:
        return None
    apart = abs((mine.start - theirs.start).total_seconds())
    if apart > SAME_START_S or mine.start > theirs.end or theirs.start > mine.end:
        return None
    a, b = mine.first, theirs.first
    if a["site_id"] is None or b["site_id"] is None:  # none, or a private one (access.py)
        return None
    away = haversine_m(a["site_lat"], a["site_lon"], b["site_lat"], b["site_lon"])
    return apart if away <= SAME_PLACE_M else None


def _state(i_said: str | None, they_said: str | None) -> str | None:
    if i_said == "yes":
        return "together" if they_said == "yes" else "asked"
    return "asking" if i_said is None and they_said == "yes" else None


def companions(dive_id: int | None = None) -> dict[int, list[Companion]]:
    """My dives that have any, by the id of each log: who was there, or may have been.
    ``dive_id`` narrows the work to the dive that log belongs to."""
    me, db = current_owner(), get_db()
    mine = _wholes(access.own_dives_to_match())
    if dive_id is not None:
        mine = [w for w in mine if dive_id in w.ids]
    my_whole = {i: w for w in mine for i in w.ids}
    if not my_whole:
        return {}
    theirs = _wholes(access.shared_dives_to_match())
    their_whole = {i: w for w in theirs for i in w.ids}

    found: dict[int, dict[int, Companion]] = {w.id: {} for w in mine}  # by my dive, then person
    settled: set[tuple[int, int]] = set()  # (my dive, their dive) somebody has answered about
    for row in db.execute(
        """
        SELECT pair.*, user.name FROM (
            SELECT dive_a AS mine, said_a AS i_said, dive_b AS theirs, said_b AS they_said,
                   user_b AS user_id FROM dived_with WHERE user_a = ?1
            UNION ALL
            SELECT dive_b, said_b, dive_a, said_a, user_a FROM dived_with WHERE user_b = ?1
        ) AS pair JOIN user ON user.id = pair.user_id
        ORDER BY pair.mine, pair.theirs
        """,
        (me,),
    ):
        my, their = my_whole.get(row["mine"]), their_whole.get(row["theirs"])
        if my is None:
            continue
        if their is not None:
            settled.add((my.id, their.id))
        state = _state(row["i_said"], row["they_said"])
        if state is None or (their is None and state != "together"):
            continue
        new = Companion(row["user_id"], row["name"], state, my, their, (row["mine"], row["theirs"]))
        old = found[my.id].get(new.user_id)
        if old is None or ORDER[new.state] < ORDER[old.state]:
            found[my.id][new.user_id] = new

    timed = sorted((t for t in theirs if t.start), key=lambda t: t.start)
    starts, window = [t.start for t in timed], timedelta(seconds=SAME_START_S)
    for my in mine:
        if my.start is None or any(log["audience"] != "buddies" for log in my.logs):
            continue
        around = timed[
            bisect_left(starts, my.start - window) : bisect_right(starts, my.start + window)
        ]
        near = [(match(my, t), t.id, t) for t in around if (my.id, t.id) not in settled]
        for _, _, their in sorted((n for n in near if n[0] is not None), key=lambda n: n[:2]):
            person = their.first
            if person["user_id"] not in found[my.id]:
                found[my.id][person["user_id"]] = Companion(
                    *(person["user_id"], person["name"], "suggested", my, their),
                    (my.id, their.id),
                )
    out = {}
    for my in mine:
        people = sorted(found[my.id].values(), key=lambda c: (ORDER[c.state], c.name.lower()))
        if people:
            out |= dict.fromkeys(my.ids, people)
    return out


def questions(all_companions: dict[int, list[Companion]]) -> list[Companion]:
    """What waits for my answer, newest dive first; each dive once."""
    waiting = {
        (c.mine.id, c.user_id): c
        for people in all_companions.values()
        for c in people
        if c.state in ("asking", "suggested")
    }
    return sorted(
        waiting.values(), key=lambda c: (c.mine.first["start_local"], c.mine.id), reverse=True
    )


def answer(dive_id: int, other_dive_id: int, together: bool) -> bool:
    """Say whether my dive was done with theirs. False unless that dive is on offer here: any
    other id is answered like one that doesn't exist."""
    me, db = current_owner(), get_db()
    for companion in companions(dive_id).get(dive_id, ()):
        if companion.theirs is not None and other_dive_id in companion.theirs.ids:
            break
    else:
        return False
    (mine, theirs), said = companion.pair, "yes" if together else "no"
    if me < companion.user_id:
        row, column = (mine, me, theirs, companion.user_id), "said_a"
    else:
        row, column = (theirs, companion.user_id, mine, me), "said_b"
    db.execute(
        f"INSERT INTO dived_with (dive_a, user_a, dive_b, user_b, {column}) VALUES (?, ?, ?, ?, ?) "
        f"ON CONFLICT (dive_a, dive_b) DO UPDATE SET {column} = excluded.{column}",
        (*row, said),
    )
    return True


def profiles(dive: sqlite3.Row, people: list[Companion]) -> list[dict]:
    """The depth lines of those I dived with, on my dive's clock: ``{name, samples}``, each
    sample ``{t_s, depth_m}`` from my dive's start by the two computers' own clocks."""
    mine, out = _span(dive), []
    for c in people:
        if c.state != "together" or c.theirs is None or mine is None:
            continue
        samples = []
        for log in c.theirs.logs:
            span = _span(log)
            if span is None:
                continue
            shift = int((span[0] - mine[0]).total_seconds())
            samples += [
                {"t_s": s["t_s"] + shift, "depth_m": s["depth_m"]}
                for s in access.depths(c.user_id, log["id"])
            ]
        if samples:
            out.append({"name": c.name, "samples": sorted(samples, key=lambda s: s["t_s"])})
    return out


def as_json(people: list[Companion]) -> list[dict]:
    return [
        {
            "user_id": c.user_id,
            "name": c.name,
            "dive_id": c.theirs.id if c.theirs else None,
            "state": c.state,
            "href": c.href,
        }
        for c in people
    ]

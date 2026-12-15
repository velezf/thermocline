"""Asking, answering and ending (ADR 0057): the ``buddy`` table, one row per pair.

``state`` is the pair as the signed-in account sees it: ``buddies``; ``asked`` (they asked, and
wait); ``asking`` (the other asked them); or None. A declined request still reads ``asked`` to
whoever sent it: they aren't told, and asking again doesn't ask the other a second time.
"""

from __future__ import annotations

import sqlite3

NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


def _pair(one: int, other: int) -> tuple[int, int]:
    return min(one, other), max(one, other)


def _row(db: sqlite3.Connection, one: int, other: int) -> sqlite3.Row | None:
    return db.execute(
        "SELECT status, requested_by FROM buddy WHERE user_a = ? AND user_b = ?", _pair(one, other)
    ).fetchone()


def _state(status: str | None, requested_by: int | None, me: int) -> str | None:
    if status is None:
        return None
    if status == "accepted":
        return "buddies"
    if requested_by == me:
        return "asked"
    return "asking" if status == "pending" else None


def exists(db: sqlite3.Connection, user_id: int) -> bool:
    return (
        db.execute("SELECT 1 FROM user WHERE id = ? AND disabled_at IS NULL", (user_id,)).fetchone()
        is not None
    )


def people(db: sqlite3.Connection, me: int) -> list[dict]:
    """Every other enabled account, by name: ``{id, name, state}``."""
    rows = db.execute(
        "SELECT user.id, user.name, buddy.status, buddy.requested_by "
        "FROM user LEFT JOIN buddy "
        "  ON buddy.user_a = min(user.id, ?1) AND buddy.user_b = max(user.id, ?1) "
        "WHERE user.id <> ?1 AND user.disabled_at IS NULL "
        "ORDER BY user.name COLLATE NOCASE, user.id",
        (me,),
    )
    return [
        {"id": r["id"], "name": r["name"], "state": _state(r["status"], r["requested_by"], me)}
        for r in rows
    ]


def requests_waiting(db: sqlite3.Connection, me: int) -> int:
    return sum(p["state"] == "asking" for p in people(db, me))


def ask(db: sqlite3.Connection, me: int, other: int) -> tuple[str, bool]:
    """Ask ``other``; → (state, whether a new request was made). If they had asked first, both
    have now said yes."""
    row = _row(db, me, other)
    if row is None:
        db.execute(
            "INSERT INTO buddy (user_a, user_b, requested_by) VALUES (?, ?, ?)",
            (*_pair(me, other), me),
        )
        return "asked", True
    if row["status"] != "accepted" and row["requested_by"] != me:
        _answer(db, me, other, "accepted")
        return "buddies", False
    return _state(row["status"], row["requested_by"], me), False


def answer(db: sqlite3.Connection, me: int, other: int, status: str) -> bool:
    """Accept or decline the request ``other`` made; False if there is none waiting."""
    row = _row(db, me, other)
    if row is None or _state(row["status"], row["requested_by"], me) != "asking":
        return False
    _answer(db, me, other, status)
    return True


def _answer(db: sqlite3.Connection, me: int, other: int, status: str) -> None:
    db.execute(
        f"UPDATE buddy SET status = ?, answered_at = {NOW} WHERE user_a = ? AND user_b = ?",
        (status, *_pair(me, other)),
    )


def end(db: sqlite3.Connection, me: int, other: int) -> bool:
    """End the connection, or take back a request; False if there is neither."""
    row = _row(db, me, other)
    if row is None or _state(row["status"], row["requested_by"], me) not in ("buddies", "asked"):
        return False
    db.execute("DELETE FROM buddy WHERE user_a = ? AND user_b = ?", _pair(me, other))
    return True

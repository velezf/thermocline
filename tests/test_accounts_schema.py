"""An owner on every personal row (ADR 0055): the database itself refuses links across owners.

These run on the bare database, with no route in between, because the point is that the
schema holds even when a query forgets to check the owner.
"""

from __future__ import annotations

import sqlite3

import pytest

from thermocline.db import connect, init_db

A, B = 1, 2


@pytest.fixture
def db(tmp_path):
    conn = connect(str(tmp_path / "db.sqlite3"))
    init_db(conn)
    conn.executemany("INSERT INTO user (id, name) VALUES (?, ?)", [(A, "A"), (B, "B")])
    conn.commit()
    yield conn
    conn.close()


def add(conn: sqlite3.Connection, table: str, **cols) -> int:
    cur = conn.execute(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
        tuple(cols.values()),
    )
    return cur.lastrowid


def dive(conn, owner, n=1, **kw) -> int:
    return add(conn, "dive", user_id=owner, fingerprint=f"t:{n}", start_local="2025-06-01", **kw)


FK = "FOREIGN KEY constraint failed"


@pytest.mark.parametrize(
    "table, cols",
    [
        ("dive", {"fingerprint": "t:1", "start_local": "2025-06-01"}),
        ("trip", {"name": "x"}),
        ("course", {"name": "x"}),
        ("import_source", {"sha256": "x", "filename": "x", "importer": "x"}),
        ("setting", {"key": "units", "value": "metric"}),
    ],
)
def test_every_personal_row_needs_an_owner(db, table, cols):
    with pytest.raises(sqlite3.IntegrityError, match="NOT NULL"):
        add(db, table, **cols)


@pytest.mark.parametrize(
    "pair",
    [
        {"user_a": B, "user_b": A, "requested_by": A},  # one order only, so a pair has one row
        {"user_a": A, "user_b": A, "requested_by": A},
        {"user_a": A, "user_b": B, "requested_by": 3},  # only one of the two can have asked
        {"user_a": A, "user_b": B, "requested_by": A, "status": "friends"},
    ],
)
def test_a_buddy_row_is_one_pair_asked_by_one_of_them(db, pair):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add(db, "buddy", **pair)


def test_dived_with_names_each_persons_own_dive_once(db):
    """The database refuses a pair that puts a dive under someone who doesn't own it (ADR 0066)."""
    mine, theirs = dive(db, A, 1), dive(db, B, 2)
    add(db, "dived_with", dive_a=mine, user_a=A, dive_b=theirs, user_b=B, said_a="yes")
    for bad in (
        {"dive_a": theirs, "user_a": A, "dive_b": mine, "user_b": B},  # each other's dives
        {"dive_a": mine, "user_a": A, "dive_b": dive(db, A, 3), "user_b": B},
    ):
        with pytest.raises(sqlite3.IntegrityError, match=FK):
            add(db, "dived_with", said_a="yes", **bad)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add(db, "dived_with", dive_a=mine, user_a=A, dive_b=dive(db, A, 4), user_b=A, said_a="yes")


def test_a_dive_cannot_join_another_owners_trip(db):
    theirs = add(db, "trip", user_id=B, name="B's trip")
    with pytest.raises(sqlite3.IntegrityError, match=FK):
        dive(db, A, trip_id=theirs)
    mine = dive(db, A)
    with pytest.raises(sqlite3.IntegrityError, match=FK):
        db.execute("UPDATE dive SET trip_id = ? WHERE id = ?", (theirs, mine))


def test_a_dive_cannot_join_another_owners_course_or_combination(db):
    mine, mine2 = dive(db, A, 1), dive(db, A, 2)
    course = add(db, "course", user_id=B, name="B's course")
    combination = add(db, "combination", user_id=B)
    with pytest.raises(sqlite3.IntegrityError, match=FK):
        add(db, "course_dive", user_id=A, dive_id=mine, course_id=course)
    with pytest.raises(sqlite3.IntegrityError, match=FK):
        add(db, "course_dive", user_id=B, dive_id=mine, course_id=course)
    with pytest.raises(sqlite3.IntegrityError, match=FK):
        add(db, "combination_dive", user_id=B, dive_id=mine2, combination_id=combination)


@pytest.mark.parametrize(
    "table, cols",
    [
        ("sample", {"t_s": 0, "depth_m": 1.0}),
        ("raw_log", {"format": "x", "data": b"x"}),
        ("conditions_snapshot", {"sst_c": 27.0}),
    ],
)
def test_a_dives_parts_cannot_belong_to_someone_else(db, table, cols):
    mine = dive(db, A)
    with pytest.raises(sqlite3.IntegrityError, match=FK):
        add(db, table, user_id=B, dive_id=mine, **cols)
    add(db, table, user_id=A, dive_id=mine, **cols)  # the owner's own part is fine


def test_the_same_dive_imported_by_two_people_is_two_dives(db):
    dive(db, A, 7)
    dive(db, B, 7)  # same fingerprint, another owner
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        dive(db, A, 7)


def test_deleting_a_trip_keeps_its_dives(db):
    trip = add(db, "trip", user_id=A, name="Bonaire")
    d = dive(db, A, trip_id=trip)
    db.execute("DELETE FROM trip WHERE id = ?", (trip,))
    assert db.execute("SELECT trip_id FROM dive WHERE id = ?", (d,)).fetchone()[0] is None


def test_deleting_an_import_keeps_its_dives(db):
    source = add(db, "import_source", user_id=A, sha256="x", filename="x", importer="x")
    d = dive(db, A, import_source_id=source)
    db.execute("DELETE FROM import_source WHERE id = ?", (source,))
    assert db.execute("SELECT import_source_id FROM dive WHERE id = ?", (d,)).fetchone()[0] is None


def test_deleting_a_dive_still_removes_its_parts(db):
    d, other = dive(db, A, 1), dive(db, A, 2)
    course = add(db, "course", user_id=A, name="AOW")
    combination = add(db, "combination", user_id=A)
    add(db, "sample", user_id=A, dive_id=d, t_s=0)
    add(db, "raw_log", user_id=A, dive_id=d, format="x", data=b"x")
    add(db, "conditions_snapshot", user_id=A, dive_id=d)
    add(db, "course_dive", user_id=A, dive_id=d, course_id=course)
    add(db, "combination_dive", user_id=A, dive_id=d, combination_id=combination)
    add(db, "combination_dive", user_id=A, dive_id=other, combination_id=combination)
    db.execute("DELETE FROM dive WHERE id = ?", (d,))
    for table in ("sample", "raw_log", "conditions_snapshot", "course_dive"):
        assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table
    # the combination, left with one part, goes too (its trigger, ADR 0051)
    assert db.execute("SELECT count(*) FROM combination").fetchone()[0] == 0


def test_an_account_with_a_log_cannot_be_deleted(db):
    dive(db, A)
    with pytest.raises(sqlite3.IntegrityError, match=FK):
        db.execute("DELETE FROM user WHERE id = ?", (A,))


def test_settings_belong_to_each_account(db):
    add(db, "setting", user_id=A, key="units", value="metric")
    add(db, "setting", user_id=B, key="units", value="imperial")
    rows = db.execute("SELECT user_id, value FROM setting ORDER BY user_id").fetchall()
    assert [tuple(r) for r in rows] == [(A, "metric"), (B, "imperial")]

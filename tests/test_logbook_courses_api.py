"""Courses API (/api/courses): docs/api.md "Logbook, journal, trips, courses, sites"."""

import pytest


@pytest.fixture
def three_dives(make_dive):
    return [
        make_dive(start_local="2024-05-18T12:47:00"),
        make_dive(start_local="2024-05-18T12:28:00"),
        make_dive(start_local="2024-05-18T14:08:00"),
    ]


def course_of(conn, dive_ids):
    q = f"SELECT dive_id, course_id FROM course_dive WHERE dive_id IN ({','.join('?' * len(dive_ids))})"
    return {r[0]: r[1] for r in conn.execute(q, dive_ids)}


def create(client, **body):
    r = client.post("/api/courses", json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def test_list_is_empty_at_first(client):
    r = client.get("/api/courses")
    assert r.status_code == 200
    assert r.get_json() == []


def test_create_course_with_dives(client, conn, three_dives):
    course = create(
        client,
        name="Advanced Open Water Diver",
        agency="PADI",
        instructor="Kim",
        dive_ids=three_dives,
    )
    assert course["name"] == "Advanced Open Water Diver"
    assert course["agency"] == "PADI" and course["instructor"] == "Kim"
    assert course["journal"] == "" and "created_at" in course
    a, b, c = three_dives
    assert course["dive_ids"] == [b, a, c]  # dive order, not request order
    assert set(course_of(conn, three_dives).values()) == {course["id"]}


def test_grouping_keeps_every_dive_record(client, conn, three_dives):
    """A course groups dives; it never merges them (each keeps its own row and profile)."""
    before = conn.execute("SELECT count(*) FROM dive").fetchone()[0]
    create(client, name="Advanced Open Water Diver", dive_ids=three_dives)
    assert conn.execute("SELECT count(*) FROM dive").fetchone()[0] == before


def test_agency_and_instructor_default_to_empty(client):
    course = create(client, name="Rescue Diver")
    assert course["agency"] == "" and course["instructor"] == "" and course["dive_ids"] == []


def test_create_requires_a_name(client):
    for body in ({}, {"name": ""}, {"name": "   "}, {"name": 7}):
        r = client.post("/api/courses", json=body)
        assert r.status_code == 400, body
        assert "error" in r.get_json()


@pytest.mark.parametrize(
    "body",
    [
        {"name": "x", "colour": "blue"},
        {"name": "x", "agency": 3},
        {"name": "x", "instructor": None},
        {"name": "x", "dive_ids": "1,2"},
        {"name": "x", "dive_ids": [True]},
    ],
)
def test_create_rejects_bad_fields(client, body):
    r = client.post("/api/courses", json=body)
    assert r.status_code == 400
    assert "error" in r.get_json()


def test_create_rejects_non_json(client):
    assert client.post("/api/courses", data="name=x").status_code == 400


def test_create_rejects_unknown_dive_ids_and_writes_nothing(client, conn, three_dives):
    r = client.post("/api/courses", json={"name": "x", "dive_ids": [three_dives[0], 9999]})
    assert r.status_code == 400
    assert r.get_json()["missing"] == [9999]
    assert conn.execute("SELECT count(*) FROM course").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM course_dive").fetchone()[0] == 0


def test_patch_dive_ids_replaces_membership(client, conn, three_dives):
    a, b, c = three_dives
    course = create(client, name="AOW", dive_ids=[a, b])
    r = client.patch(f"/api/courses/{course['id']}", json={"dive_ids": [b, c]})
    assert r.status_code == 200
    assert r.get_json()["dive_ids"] == [b, c]
    assert course_of(conn, three_dives) == {b: course["id"], c: course["id"]}


def test_patch_moves_dives_from_another_course(client, conn, three_dives):
    a, b, c = three_dives
    first = create(client, name="Open Water Diver", dive_ids=[a, b])
    second = create(client, name="Advanced Open Water Diver", dive_ids=[c])
    client.patch(f"/api/courses/{second['id']}", json={"dive_ids": [b, c]})
    assert client.get(f"/api/courses/{first['id']}").get_json()["dive_ids"] == [a]
    assert course_of(conn, three_dives) == {a: first["id"], b: second["id"], c: second["id"]}


def test_patch_fields(client):
    course = create(client, name="AOW")
    r = client.patch(
        f"/api/courses/{course['id']}",
        json={
            "name": " Advanced Open Water Diver ",
            "agency": "PADI",
            "instructor": "Kim",
            "journal": "**Done**",
        },
    )
    got = r.get_json()
    assert (got["name"], got["agency"], got["instructor"], got["journal"]) == (
        "Advanced Open Water Diver",
        "PADI",
        "Kim",
        "**Done**",
    )


def test_patch_rejects_unknown_dive_ids_and_changes_nothing(client, conn, three_dives):
    a, b, _ = three_dives
    course = create(client, name="AOW", dive_ids=[a])
    r = client.patch(
        f"/api/courses/{course['id']}", json={"name": "Renamed", "dive_ids": [b, 9999]}
    )
    assert r.status_code == 400 and r.get_json()["missing"] == [9999]
    got = client.get(f"/api/courses/{course['id']}").get_json()
    assert got["name"] == "AOW" and got["dive_ids"] == [a]


def test_unknown_course_is_404(client):
    assert client.get("/api/courses/99").status_code == 404
    assert client.patch("/api/courses/99", json={"name": "x"}).status_code == 404
    assert client.delete("/api/courses/99").status_code == 404


def test_delete_keeps_the_dives(client, conn, three_dives):
    course = create(client, name="AOW", dive_ids=three_dives)
    assert client.delete(f"/api/courses/{course['id']}").status_code == 204
    assert conn.execute("SELECT count(*) FROM course_dive").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM dive").fetchone()[0] == 3


def test_a_dive_can_be_in_a_trip_and_a_course(client, three_dives):
    a, b, c = three_dives
    trip = client.post("/api/trips", json={"name": "Keys", "dive_ids": three_dives}).get_json()
    course = create(client, name="Deep Diver", dive_ids=[a])
    assert client.get(f"/api/trips/{trip['id']}").get_json()["dive_ids"] == [b, a, c]
    assert client.get(f"/api/courses/{course['id']}").get_json()["dive_ids"] == [a]


def test_list_newest_first_by_first_dive(client, make_dive):
    old = make_dive(start_local="2023-01-01T09:00:00")
    new = make_dive(start_local="2024-05-18T09:00:00")
    create(client, name="Open Water Diver", dive_ids=[old])
    create(client, name="Advanced Open Water Diver", dive_ids=[new])
    names = [c["name"] for c in client.get("/api/courses").get_json()]
    assert names == ["Advanced Open Water Diver", "Open Water Diver"]

"""Trips API (/api/trips): docs/api.md "Logbook, journal, trips, courses, sites"."""

import pytest


@pytest.fixture
def three_dives(make_dive):
    return [
        make_dive(start_local="2025-03-02T09:00:00"),
        make_dive(start_local="2025-03-01T09:00:00"),
        make_dive(start_local="2025-03-03T09:00:00"),
    ]


def trip_ids_of(conn, dive_ids):
    q = f"SELECT id, trip_id FROM dive WHERE id IN ({','.join('?' * len(dive_ids))})"
    return {r[0]: r[1] for r in conn.execute(q, dive_ids)}


def test_list_is_empty_at_first(client):
    r = client.get("/api/trips")
    assert r.status_code == 200
    assert r.get_json() == []


def test_create_trip_with_dives_sets_trip_id(client, conn, three_dives):
    r = client.post("/api/trips", json={"name": "Bonaire 2025", "dive_ids": three_dives})
    assert r.status_code == 201
    trip = r.get_json()
    assert trip["name"] == "Bonaire 2025"
    assert trip["journal"] == ""
    assert "created_at" in trip
    # dive_ids come back in dive order (by start time), not request order
    a, b, c = three_dives
    assert trip["dive_ids"] == [b, a, c]
    assert set(trip_ids_of(conn, three_dives).values()) == {trip["id"]}


def test_create_requires_a_name(client):
    for body in ({}, {"name": ""}, {"name": "   "}, {"name": 7}):
        r = client.post("/api/trips", json=body)
        assert r.status_code == 400, body
        assert "error" in r.get_json()


def test_create_rejects_unknown_keys(client):
    r = client.post("/api/trips", json={"name": "x", "colour": "blue"})
    assert r.status_code == 400
    assert "colour" in r.get_json()["error"]


def test_create_rejects_non_json(client):
    r = client.post("/api/trips", data="name=x")
    assert r.status_code == 400


def test_create_rejects_unknown_dive_ids_and_writes_nothing(client, conn, three_dives):
    r = client.post("/api/trips", json={"name": "x", "dive_ids": [three_dives[0], 9999]})
    assert r.status_code == 400
    body = r.get_json()
    assert body["missing"] == [9999]
    assert conn.execute("SELECT COUNT(*) FROM trip").fetchone()[0] == 0
    assert trip_ids_of(conn, three_dives) == {d: None for d in three_dives}


@pytest.mark.parametrize("bad", ["1,2", [1, "2"], [True], [1.5], {"a": 1}])
def test_create_rejects_malformed_dive_ids(client, three_dives, bad):
    r = client.post("/api/trips", json={"name": "x", "dive_ids": bad})
    assert r.status_code == 400


def test_get_one_and_404(client, three_dives):
    tid = client.post("/api/trips", json={"name": "A", "dive_ids": three_dives[:1]}).get_json()[
        "id"
    ]
    r = client.get(f"/api/trips/{tid}")
    assert r.status_code == 200
    assert r.get_json()["dive_ids"] == three_dives[:1]
    assert client.get("/api/trips/999").status_code == 404
    assert client.get("/api/trips/999").get_json() == {"error": "trip not found"}


def test_list_includes_dive_ids(client, three_dives):
    client.post("/api/trips", json={"name": "A", "dive_ids": [three_dives[0]]})
    client.post("/api/trips", json={"name": "B"})
    trips = client.get("/api/trips").get_json()
    assert {t["name"]: t["dive_ids"] for t in trips} == {"A": [three_dives[0]], "B": []}


def test_patch_name_and_journal(client):
    tid = client.post("/api/trips", json={"name": "A"}).get_json()["id"]
    r = client.patch(f"/api/trips/{tid}", json={"name": "Cozumel", "journal": "# Day 1"})
    assert r.status_code == 200
    assert r.get_json()["name"] == "Cozumel"
    assert r.get_json()["journal"] == "# Day 1"


def test_patch_dive_ids_replaces_membership(client, conn, three_dives):
    a, b, c = three_dives
    tid = client.post("/api/trips", json={"name": "A", "dive_ids": [a, b]}).get_json()["id"]
    r = client.patch(f"/api/trips/{tid}", json={"dive_ids": [c]})
    assert r.status_code == 200
    assert r.get_json()["dive_ids"] == [c]
    assert trip_ids_of(conn, three_dives) == {a: None, b: None, c: tid}


def test_patch_moves_dives_from_another_trip(client, conn, three_dives):
    a, b, _ = three_dives
    t1 = client.post("/api/trips", json={"name": "1", "dive_ids": [a, b]}).get_json()["id"]
    t2 = client.post("/api/trips", json={"name": "2"}).get_json()["id"]
    client.patch(f"/api/trips/{t2}", json={"dive_ids": [b]})
    assert client.get(f"/api/trips/{t1}").get_json()["dive_ids"] == [a]
    assert client.get(f"/api/trips/{t2}").get_json()["dive_ids"] == [b]


def test_patch_validation(client, three_dives):
    tid = client.post("/api/trips", json={"name": "A", "dive_ids": three_dives}).get_json()["id"]
    assert client.patch(f"/api/trips/{tid}", json={"name": ""}).status_code == 400
    assert client.patch(f"/api/trips/{tid}", json={"journal": 3}).status_code == 400
    assert client.patch(f"/api/trips/{tid}", json={"id": 5}).status_code == 400
    assert client.patch(f"/api/trips/{tid}", json={"dive_ids": [12345]}).status_code == 400
    # nothing changed
    assert client.get(f"/api/trips/{tid}").get_json()["name"] == "A"
    assert len(client.get(f"/api/trips/{tid}").get_json()["dive_ids"]) == 3
    assert client.patch("/api/trips/999", json={"name": "x"}).status_code == 404


def test_delete_clears_dive_trip_ids(client, conn, three_dives):
    tid = client.post("/api/trips", json={"name": "A", "dive_ids": three_dives}).get_json()["id"]
    r = client.delete(f"/api/trips/{tid}")
    assert r.status_code == 204
    assert client.get(f"/api/trips/{tid}").status_code == 404
    assert trip_ids_of(conn, three_dives) == {d: None for d in three_dives}
    # dives themselves survive
    assert conn.execute("SELECT COUNT(*) FROM dive").fetchone()[0] == 3
    assert client.delete(f"/api/trips/{tid}").status_code == 404

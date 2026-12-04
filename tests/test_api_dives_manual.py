"""Dives entered by hand (ADR 0052): POST /api/dives, and PATCH of core fields and DELETE,
which only a manual dive allows. Contract: docs/api.md, "Dives, sites, settings"."""

import json
import uuid
import xml.etree.ElementTree as ET

import pytest
from test_import_service import FIXTURE, loader, needs_libdc
from test_ocean_conditions import ALL_ROUTES
from test_ocean_erddap import FakeSession

from thermocline.importers.service import import_shearwater_cloud

MINIMAL = {"start_local": "2019-07-04T09:15", "duration_s": 2700, "max_depth_m": 18.3}
CORE_CHANGES = {
    "start_local": "2019-07-05T14:00:00",
    "duration_s": 3000,
    "max_depth_m": 24.0,
    "avg_depth_m": 12.5,
    "min_temp_c": 25.0,
    "max_temp_c": 27.0,
    "dive_mode": "oc",
    "gases": [{"o2": 0.32, "he": 0.0}],
    "dive_number": 12,
}


def create(client, **fields):
    r = client.post("/api/dives", json={**MINIMAL, **fields})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def dive_count(conn):
    return conn.execute("SELECT count(*) FROM dive").fetchone()[0]


# --- POST /api/dives -------------------------------------------------------------------


def test_create_a_minimal_dive(client):
    r = client.post("/api/dives", json=MINIMAL)
    assert r.status_code == 201
    body = r.get_json()
    assert r.headers["Location"].endswith(f"/api/dives/{body['id']}")
    assert body["start_local"] == "2019-07-04T09:15:00"
    assert body["duration_s"] == 2700
    assert body["max_depth_m"] == 18.3
    assert body["manual"] is True
    prefix, _, rest = body["fingerprint"].partition(":")
    assert prefix == "manual" and uuid.UUID(rest).version == 4
    for column in ("computer_vendor", "computer_model", "computer_serial", "import_source_id"):
        assert body[column] is None, column
    assert body["dive_number"] is None and body["site"] is None and body["gases"] == []
    assert client.get(f"/api/dives/{body['id']}").get_json() == body


def test_create_with_every_optional_field(client, conn, make_site):
    site = make_site(name="Blue Heron Bridge")
    trip = conn.execute("INSERT INTO trip (user_id, name) VALUES (1, 'Florida 2019')").lastrowid
    conn.commit()
    body = create(
        client,
        site_id=site,
        trip_id=trip,
        dive_number=7,
        avg_depth_m=9.5,
        min_temp_c=26.0,
        max_temp_c=28.5,
        dive_mode="oc",
        gases=[{"o2": 0.32, "he": 0.0}],
        start_pressure_bar=200.0,
        end_pressure_bar=50.0,
        title="Rental computer",
        buddy="Sam",
        divemaster="Ana",
        rating=4,
        visibility_m=12.0,
        weight_kg=4.5,
        suit="3mm",
        tank="AL80",
        entry="shore",
        tags="macro, night",
        journal="Seahorses under the bridge.",
    )
    assert body["site"]["name"] == "Blue Heron Bridge" and body["site_id"] == site
    assert body["trip_id"] == trip and body["dive_number"] == 7
    assert (body["avg_depth_m"], body["min_temp_c"], body["max_temp_c"]) == (9.5, 26.0, 28.5)
    assert body["dive_mode"] == "oc"
    assert body["gases"] == [{"o2": 0.32, "he": 0.0}]
    assert json.loads(body["gases_json"]) == [{"o2": 0.32, "he": 0.0}]
    assert (body["start_pressure_bar"], body["end_pressure_bar"]) == (200.0, 50.0)
    assert body["title"] == "Rental computer" and body["buddy"] == "Sam"
    assert body["divemaster"] == "Ana" and body["rating"] == 4
    assert (body["visibility_m"], body["weight_kg"]) == (12.0, 4.5)
    assert (body["suit"], body["tank"], body["entry"]) == ("3mm", "AL80", "shore")
    assert body["tags"] == "macro, night" and body["journal"] == "Seahorses under the bridge."


@pytest.mark.parametrize(
    "given, stored",
    [
        ("2019-07-04T09:15", "2019-07-04T09:15:00"),
        ("2019-07-04T09:15:30", "2019-07-04T09:15:30"),
        ("2019-07-04 09:15", "2019-07-04T09:15:00"),
    ],
)
def test_start_is_stored_like_imported_dives(client, given, stored):
    assert create(client, start_local=given)["start_local"] == stored


def test_each_manual_dive_gets_its_own_fingerprint(client):
    a, b = create(client), create(client)
    assert a["fingerprint"] != b["fingerprint"]


def test_a_manual_dive_without_a_site_waits_in_the_inbox(client, make_site):
    unplaced = create(client)["id"]
    placed = create(client, site_id=make_site())["id"]
    inbox = [d["id"] for d in client.get("/api/dives/inbox").get_json()]
    assert unplaced in inbox and placed not in inbox
    assert {unplaced, placed} <= {d["id"] for d in client.get("/api/dives").get_json()}


def test_a_computer_dive_is_not_manual(client, make_dive):
    assert client.get(f"/api/dives/{make_dive()}").get_json()["manual"] is False


@pytest.mark.parametrize(
    "change",
    [
        {"start_local": None},
        {"duration_s": None},
        {"max_depth_m": None},
        {"start_local": "2019-07-04"},  # a date without a time
        {"start_local": "2019-07-04T09:15+02:00"},  # local wall clock carries no offset
        {"start_local": "2019-07-04T09:15Z"},
        {"start_local": "2019-13-04T09:15"},
        {"start_local": "yesterday"},
        {"start_local": 20190704},
        {"duration_s": 0},
        {"duration_s": -60},
        {"duration_s": 45.5},
        {"duration_s": "2700"},
        {"duration_s": True},
        {"max_depth_m": 0},
        {"max_depth_m": -3},
        {"max_depth_m": "deep"},
        {"max_depth_m": float("inf")},
        {"avg_depth_m": -1},
        {"avg_depth_m": 20.0},  # deeper than max_depth_m
        {"min_temp_c": "warm"},
        {"min_temp_c": 28.0, "max_temp_c": 26.0},
        {"dive_mode": "scuba"},
        {"dive_mode": 2},
        {"gases": "air"},
        {"gases": None},
        {"gases": [0.32]},
        {"gases": [{"o2": 1.5}]},
        {"gases": [{"o2": 0}]},
        {"gases": [{"he": 0.3}]},
        {"gases": [{"o2": 0.32, "he": 0.8}]},
        {"gases": [{"o2": 0.32, "n2": 0.68}]},
        {"dive_number": 0},
        {"dive_number": 2.5},
        {"dive_number": "7"},
        {"site_id": 999},
        {"site_id": "1"},
        {"trip_id": 999},
        {"rating": 6},
        {"buddy": 3},
        {"visibility_m": -1},
        {"fingerprint": "manual:mine"},
        {"computer_model": "Peregrine"},
        {"nonsense": 1},
    ],
)
def test_create_rejects_bad_payloads(client, conn, change):
    r = client.post("/api/dives", json={**MINIMAL, **change})
    assert r.status_code == 400
    assert "error" in r.get_json()
    assert dive_count(conn) == 0


def test_create_names_every_missing_required_field(client, conn):
    r = client.post("/api/dives", json={"buddy": "Sam"})
    assert r.status_code == 400
    error = r.get_json()["error"]
    assert all(name in error for name in ("start_local", "duration_s", "max_depth_m"))
    assert dive_count(conn) == 0


def test_create_rejects_a_body_that_is_not_an_object(client, conn):
    assert client.post("/api/dives", json=[MINIMAL]).status_code == 400
    r = client.post("/api/dives", data="not json", content_type="application/json")
    assert r.status_code == 400 and "error" in r.get_json()
    assert dive_count(conn) == 0


# --- PATCH /api/dives/<id>: core fields ------------------------------------------------


def test_patch_core_fields_of_a_manual_dive(client, conn):
    dive = create(client)
    conn.execute("UPDATE dive SET updated_at = '2000-01-01T00:00:00Z' WHERE id = ?", (dive["id"],))
    conn.commit()
    r = client.patch(f"/api/dives/{dive['id']}", json={**CORE_CHANGES, "buddy": "Sam"})
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    for key, value in CORE_CHANGES.items():
        assert body[key] == value, key
    assert json.loads(body["gases_json"]) == CORE_CHANGES["gases"]
    assert body["buddy"] == "Sam"
    assert body["updated_at"] != "2000-01-01T00:00:00Z"
    assert body["fingerprint"] == dive["fingerprint"]


def test_patch_clears_optional_core_fields(client):
    dive = create(
        client,
        avg_depth_m=9.0,
        min_temp_c=25.0,
        max_temp_c=26.0,
        dive_mode="oc",
        gases=[{"o2": 0.32, "he": 0.0}],
        dive_number=3,
    )
    cleared = {
        "avg_depth_m": None,
        "min_temp_c": None,
        "max_temp_c": None,
        "dive_mode": None,
        "gases": [],
        "dive_number": None,
    }
    body = client.patch(f"/api/dives/{dive['id']}", json=cleared).get_json()
    for key, value in cleared.items():
        assert body[key] == value, key


def test_patch_normalises_the_start(client):
    dive = create(client)
    body = client.patch(
        f"/api/dives/{dive['id']}", json={"start_local": "2019-07-04 10:00"}
    ).get_json()
    assert body["start_local"] == "2019-07-04T10:00:00"


@pytest.mark.parametrize(
    "change",
    [
        {"start_local": None},
        {"duration_s": None},
        {"max_depth_m": None},
        {"start_local": "2019-07-04T09:15+02:00"},
        {"max_depth_m": 8.0},  # shallower than the stored avg_depth_m (10)
        {"avg_depth_m": 19.0},  # deeper than the stored max_depth_m (18.3)
        {"min_temp_c": 27.0},  # warmer than the stored max_temp_c (26)
        {"max_temp_c": 20.0},  # colder than the stored min_temp_c (24)
        {"gases": [{"o2": 0.32, "he": 0.8}]},
        {"dive_number": -1},
        {"fingerprint": "x"},
    ],
)
def test_patch_rejects_bad_core_values(client, change):
    dive = create(client, avg_depth_m=10.0, min_temp_c=24.0, max_temp_c=26.0)
    r = client.patch(f"/api/dives/{dive['id']}", json=change)
    assert r.status_code == 400
    assert "error" in r.get_json()
    assert client.get(f"/api/dives/{dive['id']}").get_json() == dive


@pytest.mark.parametrize("field", sorted(CORE_CHANGES))
def test_core_fields_stay_closed_on_a_computer_dive(client, make_dive, field):
    d = make_dive(updated_at="2000-01-01T00:00:00Z", computer_vendor="Shearwater")
    before = client.get(f"/api/dives/{d}").get_json()
    r = client.patch(f"/api/dives/{d}", json={field: CORE_CHANGES[field]})
    assert r.status_code == 400
    error = r.get_json()["error"]
    assert field in error and "computer" in error
    assert client.get(f"/api/dives/{d}").get_json() == before


def test_changing_the_start_drops_the_conditions_snapshot(client, conn, make_site):
    dive = create(client, site_id=make_site())["id"]

    def snapshot():
        conn.execute(
            "INSERT OR REPLACE INTO conditions_snapshot (dive_id, user_id, sst_c) VALUES (?, 1, 28)",
            (dive,),
        )
        conn.commit()

    def has_snapshot():
        row = conn.execute(
            "SELECT 1 FROM conditions_snapshot WHERE dive_id = ?", (dive,)
        ).fetchone()
        return row is not None

    snapshot()
    client.patch(f"/api/dives/{dive}", json={"max_depth_m": 20.0, "buddy": "Sam"})
    assert has_snapshot()
    client.patch(f"/api/dives/{dive}", json={"start_local": "2019-07-04T09:15:00"})  # same time
    assert has_snapshot()
    client.patch(f"/api/dives/{dive}", json={"start_local": "2019-07-04T13:00"})
    assert not has_snapshot()


def test_a_refused_start_change_keeps_the_snapshot(client, conn, make_site):
    dive = create(client, site_id=make_site())["id"]
    conn.execute(
        "INSERT INTO conditions_snapshot (user_id, dive_id, sst_c) VALUES (1, ?, 28)", (dive,)
    )
    conn.commit()
    r = client.patch(f"/api/dives/{dive}", json={"start_local": "2019-07-05T09:00", "rating": 9})
    assert r.status_code == 400
    assert conn.execute("SELECT 1 FROM conditions_snapshot WHERE dive_id = ?", (dive,)).fetchone()


def test_batch_edit_still_refuses_core_fields(client):
    dive = create(client)
    r = client.post(
        "/api/dives/edit-bulk", json={"dive_ids": [dive["id"]], "changes": {"max_depth_m": 3}}
    )
    assert r.status_code == 400


# --- DELETE /api/dives/<id> ------------------------------------------------------------


def test_delete_a_manual_dive_and_what_hangs_on_it(client, conn, make_site):
    site = make_site()
    trip = conn.execute("INSERT INTO trip (user_id, name) VALUES (1, 'Keys')").lastrowid
    course = conn.execute(
        "INSERT INTO course (user_id, name) VALUES (1, 'Advanced Open Water')"
    ).lastrowid
    conn.commit()
    dive = create(client, site_id=site, trip_id=trip)["id"]
    keep = create(client, site_id=site, trip_id=trip)["id"]
    conn.execute(
        "INSERT INTO course_dive (user_id, dive_id, course_id) VALUES (1, ?, ?)", (dive, course)
    )
    conn.execute(
        "INSERT INTO conditions_snapshot (user_id, dive_id, sst_c) VALUES (1, ?, 28)", (dive,)
    )
    conn.execute(
        "INSERT INTO sample (user_id, dive_id, t_s, depth_m) VALUES (1, ?, 0, 0), (1, ?, 60, 5)",
        (dive, dive),
    )
    conn.execute("INSERT INTO photo (user_id, dive_id, path) VALUES (1, ?, 'a.jpg')", (dive,))
    conn.commit()

    r = client.delete(f"/api/dives/{dive}")
    assert r.status_code == 204
    assert client.get(f"/api/dives/{dive}").status_code == 404
    for table in ("sample", "conditions_snapshot", "course_dive", "photo", "raw_log"):
        left = conn.execute(f"SELECT count(*) FROM {table} WHERE dive_id = ?", (dive,))
        assert left.fetchone()[0] == 0, table
    assert conn.execute("SELECT 1 FROM site WHERE id = ?", (site,)).fetchone()
    assert conn.execute("SELECT 1 FROM trip WHERE id = ?", (trip,)).fetchone()
    assert conn.execute("SELECT 1 FROM course WHERE id = ?", (course,)).fetchone()
    assert client.get(f"/api/dives/{keep}").status_code == 200


def test_a_computer_dive_cannot_be_deleted(client, make_dive):
    d = make_dive(computer_vendor="Shearwater")
    r = client.delete(f"/api/dives/{d}")
    assert r.status_code == 409
    assert "import" in r.get_json()["error"]
    assert client.get(f"/api/dives/{d}").status_code == 200


def test_delete_a_missing_dive_is_404(client):
    r = client.delete("/api/dives/999")
    assert r.status_code == 404 and "error" in r.get_json()


def test_delete_is_refused_while_a_row_without_cascade_refers_to_the_dive(client, conn):
    # a table added later that refers to dive(id) without ON DELETE CASCADE
    dive = create(client)["id"]
    conn.execute("CREATE TABLE pin (dive_id INTEGER NOT NULL REFERENCES dive(id))")
    conn.execute("INSERT INTO pin (dive_id) VALUES (?)", (dive,))
    conn.commit()
    r = client.delete(f"/api/dives/{dive}")
    assert r.status_code == 409
    assert "refers to it" in r.get_json()["error"]
    assert client.get(f"/api/dives/{dive}").status_code == 200


# --- the rest of the app with a manual dive --------------------------------------------


@needs_libdc
def test_reimport_never_touches_manual_dives(client, conn):
    manual = create(client, buddy="Sam", journal="Paper log, page 3", dive_number=26)
    row = dict(conn.execute("SELECT * FROM dive WHERE id = ?", (manual["id"],)).fetchone())
    first = import_shearwater_cloud(conn, FIXTURE, owner=1, load_libdc=loader)
    again = import_shearwater_cloud(conn, FIXTURE, owner=1, load_libdc=loader)
    assert (first.added, again.added) == (2, 0)
    assert dict(conn.execute("SELECT * FROM dive WHERE id = ?", (manual["id"],)).fetchone()) == row
    assert dive_count(conn) == 3


def test_subsurface_export_writes_a_dive_without_computer_or_samples(client):
    create(client, dive_number=5, min_temp_c=26.5)
    r = client.get("/export/subsurface.ssrf")
    assert r.status_code == 200
    dive = ET.fromstring(r.data).find("dives/dive")
    assert dive.get("number") == "5"
    assert (dive.get("date"), dive.get("time")) == ("2019-07-04", "09:15:00")
    assert dive.get("duration") == "45:00 min"
    dc = dive.find("divecomputer")
    # Subsurface's own mark for a dive entered by hand (manual_dc_name in its
    # core/divecomputer.cpp), so Subsurface treats it as one of its manual dives.
    assert dc.get("model") == "manually added dive"
    assert dc.find("depth").get("max") == "18.3 m"
    assert dc.find("temperature").get("water") == "26.5 C"
    assert dc.findall("sample") == []
    assert all(x.get("key") != "Serial" for x in dc.findall("extradata"))


def test_conditions_capture_works_for_a_placed_manual_dive(app, client, make_site):
    app.config.update(
        NETWORK_ENABLED=True,
        OCEAN_HTTP_SESSION=FakeSession(ALL_ROUTES),
        OCEAN_REQUEST_DELAY_S=0,
        OCEAN_CAPTURE_DELAY_S=0,
    )
    dive = create(client, site_id=make_site(lat=25.0, lon=-80.3), start_local="2025-06-15T10:30")
    r = client.post(f"/api/dives/{dive['id']}/conditions")
    assert r.status_code == 201
    assert r.get_json()["dive_id"] == dive["id"]

"""Dive routes owned by thermocline.api (docs/api.md, "Dives, sites, settings")."""

import json

import pytest

SUMMARY_KEYS = {
    "id",
    "dive_number",
    "start_local",
    "duration_s",
    "max_depth_m",
    "min_temp_c",
    "site_id",
    "site_name",
    "lat",
    "lon",
}


# --- GET /api/dives --------------------------------------------------------------------


def test_list_dives_newest_first_with_site_fields(client, make_site, make_dive):
    site = make_site(name="Molasses", lat=25.01, lon=-80.37)
    old = make_dive(start_local="2025-01-01T09:00:00", site_id=site, min_temp_c=24.5)
    new = make_dive(start_local="2025-03-01T09:00:00")

    r = client.get("/api/dives")
    assert r.status_code == 200
    body = r.get_json()
    assert [d["id"] for d in body] == [new, old]
    assert set(body[0]) == SUMMARY_KEYS
    assert body[0]["site_id"] is None and body[0]["lat"] is None
    assert body[1]["site_name"] == "Molasses"
    assert body[1]["lat"] == 25.01 and body[1]["lon"] == -80.37
    assert body[1]["min_temp_c"] == 24.5


def test_list_dives_empty(client):
    assert client.get("/api/dives").get_json() == []


def test_list_dives_filters_by_site(client, make_site, make_dive):
    a = make_site(name="A")
    b = make_site(name="B", lat=10, lon=10)
    da = make_dive(site_id=a)
    make_dive(site_id=b)
    make_dive()
    body = client.get(f"/api/dives?site_id={a}").get_json()
    assert [d["id"] for d in body] == [da]


def test_list_dives_bad_site_filter(client):
    r = client.get("/api/dives?site_id=abc")
    assert r.status_code == 400
    assert "error" in r.get_json()


# --- GET /api/dives/inbox --------------------------------------------------------------


def test_inbox_only_siteless_oldest_first(client, make_site, make_dive):
    s = make_site()
    later = make_dive(start_local="2025-05-02T10:00:00")
    make_dive(start_local="2025-05-01T12:00:00", site_id=s)
    earlier = make_dive(start_local="2025-05-01T10:00:00")
    body = client.get("/api/dives/inbox").get_json()
    assert [d["id"] for d in body] == [earlier, later]
    assert set(body[0]) == SUMMARY_KEYS


# --- GET /api/dives/<id> ---------------------------------------------------------------


def test_get_dive_has_all_columns_site_and_gases(client, conn, make_site, make_dive):
    s = make_site(name="Spiegel Grove", kind="wreck")
    d = make_dive(site_id=s, gases_json=json.dumps([{"o2": 0.32, "he": 0.0}]), buddy="Ann")
    body = client.get(f"/api/dives/{d}").get_json()
    columns = {r[1] for r in conn.execute("PRAGMA table_info(dive)")}
    assert columns <= set(body)
    assert body["buddy"] == "Ann"
    assert body["gases"] == [{"o2": 0.32, "he": 0.0}]
    assert body["site"]["name"] == "Spiegel Grove"
    assert body["site"]["kind"] == "wreck"
    site_columns = {r[1] for r in conn.execute("PRAGMA table_info(site)")} - {"created_by"}
    assert site_columns | {"wishlist", "notes", "mine", "editable"} == set(body["site"])
    assert "created_by" not in body["site"]  # who added a site isn't shown (ADR 0055)


def test_get_dive_without_site(client, make_dive):
    body = client.get(f"/api/dives/{make_dive()}").get_json()
    assert body["site"] is None
    assert body["gases"] == []


def test_get_dive_missing_404(client):
    r = client.get("/api/dives/999")
    assert r.status_code == 404
    assert "error" in r.get_json()


# --- GET /api/dives/<id>/samples -------------------------------------------------------


def test_samples_in_time_order(client, conn, make_dive):
    d = make_dive()
    conn.executemany(
        "INSERT INTO sample (user_id, dive_id, t_s, depth_m, temp_c, ndl_s) VALUES (1, ?, ?, ?, ?, ?)",
        [(d, 20, 5.0, 27.0, 999), (d, 0, 0.0, 28.0, None), (d, 10, 2.5, 27.5, None)],
    )
    conn.commit()
    body = client.get(f"/api/dives/{d}/samples").get_json()
    assert [s["t_s"] for s in body] == [0, 10, 20]
    assert set(body[0]) == {
        "t_s",
        "depth_m",
        "temp_c",
        "pressure_bar",
        "ppo2",
        "cns",
        "ndl_s",
        "deco_stop_m",
        "tts_s",
    }
    assert body[2]["depth_m"] == 5.0 and body[2]["ndl_s"] == 999


def test_samples_empty_and_missing(client, make_dive):
    assert client.get(f"/api/dives/{make_dive()}/samples").get_json() == []
    assert client.get("/api/dives/999/samples").status_code == 404


# --- PATCH /api/dives/<id> -------------------------------------------------------------


def test_patch_updates_fields_and_updated_at(client, conn, make_dive):
    d = make_dive(updated_at="2000-01-01T00:00:00Z")
    trip = conn.execute("INSERT INTO trip (user_id, name) VALUES (1, 'Keys')").lastrowid
    conn.commit()
    r = client.patch(
        f"/api/dives/{d}",
        json={
            "buddy": "Bob",
            "divemaster": "Cy",
            "rating": 5,
            "visibility_m": 20,
            "weight_kg": 4.5,
            "suit": "3mm",
            "tank": "AL80",
            "start_pressure_bar": 207,
            "end_pressure_bar": 50.5,
            "entry": "boat",
            "tags": "reef,turtle",
            "journal": "# Great",
            "trip_id": trip,
        },
    )
    assert r.status_code == 200
    body = r.get_json()
    assert body["buddy"] == "Bob" and body["rating"] == 5 and body["trip_id"] == trip
    assert body["weight_kg"] == 4.5 and body["journal"] == "# Great"
    assert body["updated_at"] != "2000-01-01T00:00:00Z"
    assert body["updated_at"].endswith("Z")
    assert "gases" in body and "site" in body


def test_patch_allows_null_for_nullable_numbers(client, make_dive):
    d = make_dive(rating=3, visibility_m=10)
    body = client.patch(f"/api/dives/{d}", json={"rating": None, "visibility_m": None}).get_json()
    assert body["rating"] is None and body["visibility_m"] is None


def test_patch_rating_zero_is_valid(client, make_dive):
    body = client.patch(f"/api/dives/{make_dive()}", json={"rating": 0}).get_json()
    assert body["rating"] == 0


@pytest.mark.parametrize(
    "payload",
    [
        {"site_id": 1},  # not user-editable through PATCH
        {"max_depth_m": 30},
        {"nonsense": 1},
        {"rating": 6},
        {"rating": -1},
        {"rating": 2.5},
        {"rating": True},
        {"rating": "5"},
        {"visibility_m": -1},
        {"visibility_m": float("inf")},
        {"weight_kg": float("nan")},
        {"weight_kg": "heavy"},
        {"start_pressure_bar": False},
        {"buddy": 3},
        {"buddy": None},
        {"title": 3},
        {"title": None},
        {"trip_id": 999},
        {"trip_id": "1"},
        {},
    ],
)
def test_patch_rejects_bad_payloads(client, make_dive, payload):
    d = make_dive(updated_at="2000-01-01T00:00:00Z", buddy="Orig")
    r = client.patch(f"/api/dives/{d}", json=payload)
    assert r.status_code == 400
    assert "error" in r.get_json()
    after = client.get(f"/api/dives/{d}").get_json()
    assert after["updated_at"] == "2000-01-01T00:00:00Z"
    assert after["buddy"] == "Orig"


def test_patch_title(client, make_dive):
    d = make_dive()
    assert client.get(f"/api/dives/{d}").get_json()["title"] == ""
    body = client.patch(f"/api/dives/{d}", json={"title": "AOW 2: navigation"}).get_json()
    assert body["title"] == "AOW 2: navigation"
    assert client.get(f"/api/dives/{d}").get_json()["title"] == "AOW 2: navigation"


def test_title_is_not_a_batch_field(client, make_dive):
    r = client.post(
        "/api/dives/edit-bulk", json={"dive_ids": [make_dive()], "changes": {"title": "x"}}
    )
    assert r.status_code == 400


def test_patch_rejects_non_object_body(client, make_dive):
    d = make_dive()
    assert client.patch(f"/api/dives/{d}", json=[1]).status_code == 400
    r = client.patch(f"/api/dives/{d}", data="not json", content_type="application/json")
    assert r.status_code == 400
    assert "error" in r.get_json()


def test_patch_missing_dive_404(client):
    r = client.patch("/api/dives/999", json={"buddy": "x"})
    assert r.status_code == 404
    assert "error" in r.get_json()


# --- POST /api/dives/edit-bulk (batch edit from the logbook) -----------------------------


def test_bulk_edit_sets_fields_on_every_listed_dive(client, make_dive):
    a, b, c = make_dive(updated_at="2000-01-01T00:00:00Z"), make_dive(), make_dive(suit="3mm")
    r = client.post(
        "/api/dives/edit-bulk",
        json={
            "dive_ids": [a, b],
            "changes": {"buddy": "Sam", "suit": "5mm", "weight_kg": 4.5, "entry": "boat"},
        },
    )
    assert r.status_code == 200 and r.get_json() == {"updated": 2}
    for d in (a, b):
        dive = client.get(f"/api/dives/{d}").get_json()
        assert (dive["buddy"], dive["suit"], dive["weight_kg"], dive["entry"]) == (
            "Sam",
            "5mm",
            4.5,
            "boat",
        )
    assert client.get(f"/api/dives/{a}").get_json()["updated_at"] != "2000-01-01T00:00:00Z"
    assert client.get(f"/api/dives/{c}").get_json()["suit"] == "3mm"  # not listed: untouched


def test_bulk_edit_adds_tags_without_dropping_existing(client, make_dive):
    a, b = make_dive(tags="boat, night"), make_dive()
    client.post(
        "/api/dives/edit-bulk", json={"dive_ids": [a, b], "changes": {"add_tags": "Boat, wreck"}}
    )
    assert client.get(f"/api/dives/{a}").get_json()["tags"] == "boat, night, wreck"
    assert client.get(f"/api/dives/{b}").get_json()["tags"] == "Boat, wreck"


def test_bulk_edit_unknown_dive_changes_nothing(client, make_dive):
    a = make_dive(buddy="Ana")
    r = client.post(
        "/api/dives/edit-bulk", json={"dive_ids": [a, 999], "changes": {"buddy": "Sam"}}
    )
    assert r.status_code == 400 and r.get_json()["missing"] == [999]
    assert client.get(f"/api/dives/{a}").get_json()["buddy"] == "Ana"


@pytest.mark.parametrize(
    "body",
    [
        {"dive_ids": [], "changes": {"buddy": "x"}},
        {"dive_ids": ["1"], "changes": {"buddy": "x"}},
        {"dive_ids": [1], "changes": {}},
        {"dive_ids": [1], "changes": {"journal": "per-dive only"}},
        {"dive_ids": [1], "changes": {"rating": 5}},
        {"dive_ids": [1], "changes": {"weight_kg": -1}},
        {"dive_ids": [1], "changes": {"buddy": 3}},
        {"dive_ids": [1], "changes": {"add_tags": ["a"]}},
        {"dive_ids": [1]},
    ],
)
def test_bulk_edit_rejects_bad_payloads(client, make_dive, body):
    make_dive(buddy="Ana")
    r = client.post("/api/dives/edit-bulk", json=body)
    assert r.status_code == 400 and "error" in r.get_json()
    assert client.get("/api/dives/1").get_json()["buddy"] == "Ana"

"""Site routes and dive-site assignment owned by thermocline.api (docs/api.md)."""

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

# 0.001 degree of latitude is about 111 m; 0.002 about 222 m.
BASE_LAT, BASE_LON = 25.0, -80.3


@pytest.fixture
def poi(conn):
    cur = conn.execute(
        "INSERT INTO poi (kind, name, lat, lon, source, source_ref) "
        "VALUES ('wreck', 'Duane', 24.99, -80.38, 'osm', 'node/1')"
    )
    conn.commit()
    return cur.lastrowid


# --- GET /api/sites --------------------------------------------------------------------


# The Site shape (docs/api.md): the site's columns except who added it (never shown, ADR 0055),
# plus the account's own wishlist and notes, and whether it is theirs and theirs to change.
SITE_EXTRA = {"wishlist", "notes", "mine", "editable"}


def site_shape(conn) -> set[str]:
    return ({r[1] for r in conn.execute("PRAGMA table_info(site)")} - {"created_by"}) | SITE_EXTRA


def test_list_sites_all_columns(client, conn, make_site):
    make_site(name="B")
    make_site(name="A", lat=1, lon=2)
    body = client.get("/api/sites").get_json()
    assert sorted(s["name"] for s in body) == ["A", "B"]
    assert all(site_shape(conn) == set(s) for s in body)


def test_list_sites_empty(client):
    assert client.get("/api/sites").get_json() == []


# --- POST /api/sites -------------------------------------------------------------------


def test_create_site_minimal(client):
    r = client.post("/api/sites", json={"name": "Blue Hole", "lat": 17.3, "lon": -87.5})
    assert r.status_code == 201
    s = r.get_json()
    assert s["id"] and s["name"] == "Blue Hole" and s["lat"] == 17.3 and s["lon"] == -87.5
    assert s["kind"] == "other" and s["wishlist"] == 0 and s["source"] == "manual"
    assert client.get("/api/sites").get_json()[0]["id"] == s["id"]


def test_create_site_full(client, poi):
    r = client.post(
        "/api/sites",
        json={
            "name": "Duane",
            "lat": 24.99,
            "lon": -80.38,
            "kind": "wreck",
            "wishlist": True,
            "poi_id": poi,
            "notes": "USCG cutter",
        },
    )
    assert r.status_code == 201
    s = r.get_json()
    assert s["kind"] == "wreck" and s["wishlist"] == 1 and s["poi_id"] == poi
    assert s["source"] == "poi" and s["notes"] == "USCG cutter"


def test_create_site_does_not_apply_nearby_rule(client, make_site):
    make_site(lat=BASE_LAT, lon=BASE_LON)
    r = client.post("/api/sites", json={"name": "Twin", "lat": BASE_LAT, "lon": BASE_LON})
    assert r.status_code == 201


@pytest.mark.parametrize(
    "payload",
    [
        {"lat": 1, "lon": 1},
        {"name": "", "lat": 1, "lon": 1},
        {"name": "x", "lat": 91, "lon": 1},
        {"name": "x", "lat": 1, "lon": -181},
        {"name": "x", "lat": float("nan"), "lon": 1},
        {"name": "x", "lat": "1", "lon": 1},
        {"name": "x", "lat": 1},
        {"name": "x", "lat": 1, "lon": 1, "kind": "cave-ish"},
        {"name": "x", "lat": 1, "lon": 1, "wishlist": "yes"},
        {"name": "x", "lat": 1, "lon": 1, "poi_id": 999},
        {"name": "x", "lat": 1, "lon": 1, "notes": 5},
        {"name": "x", "lat": 1, "lon": 1, "source": "poi"},
        {"name": "x", "lat": 1, "lon": 1, "id": 7},
    ],
)
def test_create_site_rejects_bad_payloads(client, payload):
    r = client.post("/api/sites", json=payload)
    assert r.status_code == 400
    assert "error" in r.get_json()
    assert client.get("/api/sites").get_json() == []


def test_spring_is_a_site_kind(client, make_site):
    r = client.post(
        "/api/sites",
        json={"name": "Blue Grotto", "lat": 29.3879, "lon": -82.4857, "kind": "spring"},
    )
    assert r.status_code == 201, r.get_json()
    assert r.get_json()["kind"] == "spring"
    crater = make_site(name="Homestead Crater", lat=40.5, lon=-111.4)
    r = client.patch(f"/api/sites/{crater}", json={"kind": "spring"})
    assert r.status_code == 200 and r.get_json()["kind"] == "spring"


def test_site_kinds_are_the_schema_s_list_in_the_api_and_the_map():
    from thermocline.api import sites

    schema = (REPO_ROOT / "src/thermocline/schema.sql").read_text()
    declared = re.search(r"kind\s+TEXT NOT NULL DEFAULT 'other',\s*--\s*(.+)", schema).group(1)
    kinds = [k.strip() for k in declared.split("|")]
    assert "spring" in kinds
    assert set(kinds) == sites.SITE_KINDS
    js = (REPO_ROOT / "src/thermocline/static/js/map/format.js").read_text()
    listed = re.search(r"export const SITE_KINDS = \[(.*?)\];", js).group(1)
    assert re.findall(r'"([a-z]+)"', listed) == kinds  # the edit forms offer them in this order


# --- PATCH / DELETE /api/sites/<id> ----------------------------------------------------


def test_patch_site(client, make_site):
    s = make_site(name="Old")
    r = client.patch(f"/api/sites/{s}", json={"name": "New", "wishlist": 1, "kind": "reef"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["name"] == "New" and body["wishlist"] == 1 and body["kind"] == "reef"
    assert body["lat"] == BASE_LAT


@pytest.mark.parametrize(
    "payload", [{}, {"name": ""}, {"lat": 100}, {"bogus": 1}, {"created_at": "x"}]
)
def test_patch_site_rejects_bad(client, make_site, payload):
    s = make_site(name="Keep")
    r = client.patch(f"/api/sites/{s}", json=payload)
    assert r.status_code == 400
    assert "error" in r.get_json()


def test_patch_site_missing_404(client):
    r = client.patch("/api/sites/999", json={"name": "x"})
    assert r.status_code == 404
    assert "error" in r.get_json()


def test_delete_site_keeps_dives(client, make_site, make_dive):
    s = make_site()
    d = make_dive(site_id=s)
    r = client.delete(f"/api/sites/{s}")
    assert r.status_code == 204
    assert client.get("/api/sites").get_json() == []
    assert client.get(f"/api/dives/{d}").get_json()["site_id"] is None


def test_delete_site_missing_404(client):
    r = client.delete("/api/sites/999")
    assert r.status_code == 404
    assert "error" in r.get_json()


# --- GET /api/sites.geojson ------------------------------------------------------------


def test_geojson_lon_lat_order_and_dive_stats(client, make_site, make_dive):
    dived = make_site(name="Dived", lat=25.1, lon=-80.2, kind="reef")
    wish = make_site(name="Wish", lat=-8.5, lon=115.5, wishlist=1)
    make_dive(site_id=dived, start_local="2025-01-01T09:00:00")
    make_dive(site_id=dived, start_local="2025-02-03T14:30:00")
    make_dive()

    r = client.get("/api/sites.geojson")
    assert r.status_code == 200
    fc = r.get_json()
    assert fc["type"] == "FeatureCollection"
    by_id = {f["properties"]["id"]: f for f in fc["features"]}
    f = by_id[dived]
    assert f["type"] == "Feature"
    assert f["geometry"] == {"type": "Point", "coordinates": [-80.2, 25.1]}
    assert f["properties"] == {
        "id": dived,
        "name": "Dived",
        "kind": "reef",
        "wishlist": 0,
        "dive_count": 2,
        "last_dived": "2025-02-03T14:30:00",
    }
    w = by_id[wish]["properties"]
    assert w["dive_count"] == 0 and w["last_dived"] is None and w["wishlist"] == 1


def test_geojson_empty(client):
    assert client.get("/api/sites.geojson").get_json() == {
        "type": "FeatureCollection",
        "features": [],
    }


# --- GET /api/sites/nearby -------------------------------------------------------------


def test_nearby_sorted_with_distance(client, make_site):
    far = make_site(name="Far", lat=BASE_LAT + 0.004, lon=BASE_LON)  # ~445 m
    near = make_site(name="Near", lat=BASE_LAT + 0.001, lon=BASE_LON)  # ~111 m
    make_site(name="Out", lat=BASE_LAT + 0.01, lon=BASE_LON)  # ~1.1 km
    body = client.get(f"/api/sites/nearby?lat={BASE_LAT}&lon={BASE_LON}").get_json()
    assert [s["id"] for s in body] == [near, far]
    assert body[0]["distance_m"] == pytest.approx(111.2, abs=0.5)
    assert body[1]["distance_m"] == pytest.approx(444.8, abs=1)
    assert body[0]["name"] == "Near" and "created_at" in body[0]


def test_nearby_radius(client, make_site):
    make_site(lat=BASE_LAT + 0.01, lon=BASE_LON)
    url = f"/api/sites/nearby?lat={BASE_LAT}&lon={BASE_LON}&radius_m=2000"
    assert len(client.get(url).get_json()) == 1


def test_nearby_across_antimeridian(client, make_site):
    s = make_site(lat=0, lon=179.9995)
    body = client.get("/api/sites/nearby?lat=0&lon=-179.9995").get_json()
    assert [x["id"] for x in body] == [s]
    assert body[0]["distance_m"] == pytest.approx(111.2, abs=0.5)


@pytest.mark.parametrize(
    "qs",
    [
        "",
        "lat=1",
        "lat=x&lon=1",
        "lat=95&lon=1",
        "lat=1&lon=1&radius_m=-5",
        "lat=1&lon=1&radius_m=nan",
    ],
)
def test_nearby_bad_params(client, qs):
    r = client.get(f"/api/sites/nearby?{qs}")
    assert r.status_code == 400
    assert "error" in r.get_json()


# --- POST /api/dives/<id>/site ---------------------------------------------------------


def test_assign_existing_site(client, make_site, make_dive):
    s = make_site(name="Pick")
    d = make_dive()
    r = client.post(f"/api/dives/{d}/site", json={"site_id": s})
    assert r.status_code == 200
    body = r.get_json()
    assert body["site_id"] == s and body["site"]["name"] == "Pick"
    assert body["id"] == d and "gases" in body


def test_assign_missing_dive_or_site(client, make_site, make_dive):
    s = make_site()
    assert client.post("/api/dives/999/site", json={"site_id": s}).status_code == 404
    r = client.post(f"/api/dives/{make_dive()}/site", json={"site_id": 999})
    assert r.status_code == 404
    assert "error" in r.get_json()


def test_assign_new_site_far_from_others(client, make_site, make_dive, poi):
    make_site(lat=BASE_LAT, lon=BASE_LON)
    d = make_dive()
    r = client.post(
        f"/api/dives/{d}/site",
        json={
            "new_site": {
                "name": "Fresh",
                "lat": BASE_LAT + 0.002,
                "lon": BASE_LON,
                "kind": "wreck",
                "poi_id": poi,
            }
        },
    )
    assert r.status_code == 200
    site = r.get_json()["site"]
    assert site["name"] == "Fresh" and site["kind"] == "wreck"
    assert site["poi_id"] == poi and site["source"] == "poi"
    assert len(client.get("/api/sites").get_json()) == 2


def test_assign_new_site_nearby_conflict(client, make_site, make_dive):
    close = make_site(name="Close", lat=BASE_LAT, lon=BASE_LON)
    make_site(name="Further", lat=BASE_LAT + 0.004, lon=BASE_LON)
    d = make_dive()
    r = client.post(
        f"/api/dives/{d}/site",
        json={
            "new_site": {"name": "Dup", "lat": BASE_LAT + 0.001, "lon": BASE_LON},
            "force": False,
        },
    )
    assert r.status_code == 409
    body = r.get_json()
    assert body["error"] == "nearby"
    assert [s["id"] for s in body["nearby"]] == [close]
    assert body["nearby"][0]["name"] == "Close"
    assert body["nearby"][0]["distance_m"] == pytest.approx(111.2, abs=0.5)
    # nothing written
    assert len(client.get("/api/sites").get_json()) == 2
    assert client.get(f"/api/dives/{d}").get_json()["site_id"] is None


def test_assign_new_site_nearby_force(client, make_site, make_dive):
    make_site(lat=BASE_LAT, lon=BASE_LON)
    d = make_dive()
    r = client.post(
        f"/api/dives/{d}/site",
        json={"new_site": {"name": "Dup", "lat": BASE_LAT, "lon": BASE_LON}, "force": True},
    )
    assert r.status_code == 200
    assert r.get_json()["site"]["name"] == "Dup"
    assert len(client.get("/api/sites").get_json()) == 2


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"site_id": "1"},
        {"site_id": None},
        {"site_id": 1, "new_site": {"name": "x", "lat": 1, "lon": 1}},
        {"new_site": {"name": "x", "lat": 1}},
        {"new_site": {"name": "x", "lat": 1, "lon": 1, "wishlist": 1}},
        {"new_site": "Reef"},
        {"new_site": {"name": "x", "lat": 1, "lon": 1}, "force": "yes"},
        {"site_id": 1, "extra": True},
    ],
)
def test_assign_rejects_bad_payloads(client, make_site, make_dive, payload):
    make_site()
    d = make_dive()
    r = client.post(f"/api/dives/{d}/site", json=payload)
    assert r.status_code == 400
    assert "error" in r.get_json()
    assert client.get(f"/api/dives/{d}").get_json()["site_id"] is None


def test_assign_updates_updated_at(client, make_site, make_dive):
    s = make_site()
    d = make_dive(updated_at="2000-01-01T00:00:00Z")
    body = client.post(f"/api/dives/{d}/site", json={"site_id": s}).get_json()
    assert body["updated_at"] != "2000-01-01T00:00:00Z"


# --- POST /api/dives/site-bulk ---------------------------------------------------------


def test_bulk_assign(client, make_site, make_dive):
    s = make_site()
    a, b, c = make_dive(), make_dive(), make_dive()
    r = client.post("/api/dives/site-bulk", json={"dive_ids": [a, b, a], "site_id": s})
    assert r.status_code == 200
    assert r.get_json() == {"updated": 2}
    assert client.get(f"/api/dives/{a}").get_json()["site_id"] == s
    assert client.get(f"/api/dives/{c}").get_json()["site_id"] is None


def test_bulk_missing_dive_no_partial_update(client, make_site, make_dive):
    s = make_site()
    a = make_dive()
    r = client.post("/api/dives/site-bulk", json={"dive_ids": [a, 999], "site_id": s})
    assert r.status_code == 400
    body = r.get_json()
    assert "error" in body and "999" in body["error"]
    assert client.get(f"/api/dives/{a}").get_json()["site_id"] is None


@pytest.mark.parametrize(
    "payload_fn",
    [
        lambda d, s: {"dive_ids": [d], "site_id": 999},
        lambda d, s: {"dive_ids": [], "site_id": s},
        lambda d, s: {"dive_ids": d, "site_id": s},
        lambda d, s: {"dive_ids": [str(d)], "site_id": s},
        lambda d, s: {"dive_ids": [d]},
        lambda d, s: {"dive_ids": [d], "site_id": s, "force": True},
    ],
)
def test_bulk_rejects_bad_payloads(client, make_site, make_dive, payload_fn):
    s = make_site()
    d = make_dive()
    r = client.post("/api/dives/site-bulk", json=payload_fn(d, s))
    assert r.status_code == 400
    assert "error" in r.get_json()
    assert client.get(f"/api/dives/{d}").get_json()["site_id"] is None


# --- moving a dive drops the conditions snapshot of the old place (ADR 0021) ------------


def add_snapshot(conn, dive_id):
    conn.execute(
        "INSERT INTO conditions_snapshot (user_id, dive_id, sst_c) VALUES (1, ?, 27.0)", (dive_id,)
    )
    conn.commit()


def has_snapshot(conn, dive_id):
    row = conn.execute("SELECT 1 FROM conditions_snapshot WHERE dive_id = ?", (dive_id,))
    return row.fetchone() is not None


def test_moving_a_dive_drops_its_conditions_snapshot(client, conn, make_site, make_dive):
    reef, quarry = make_site(name="Reef"), make_site(name="Quarry", lat=39.9, lon=-75.0)
    d = make_dive(site_id=reef)
    add_snapshot(conn, d)
    r = client.post(f"/api/dives/{d}/site", json={"site_id": quarry})
    assert r.status_code == 200 and r.get_json()["site_id"] == quarry
    assert not has_snapshot(conn, d)


def test_reassigning_the_same_site_keeps_the_snapshot(client, conn, make_site, make_dive):
    reef = make_site()
    d = make_dive(site_id=reef)
    add_snapshot(conn, d)
    assert client.post(f"/api/dives/{d}/site", json={"site_id": reef}).status_code == 200
    assert has_snapshot(conn, d)


def test_moving_a_dive_to_a_new_site_drops_its_snapshot(client, conn, make_site, make_dive):
    reef = make_site()
    d = make_dive(site_id=reef)
    add_snapshot(conn, d)
    new = {"name": "Dutch Springs", "lat": 40.7, "lon": -75.3, "kind": "quarry"}
    assert client.post(f"/api/dives/{d}/site", json={"new_site": new}).status_code == 200
    assert not has_snapshot(conn, d)


def test_refused_nearby_move_keeps_the_snapshot(client, conn, make_site, make_dive):
    reef = make_site(lat=BASE_LAT, lon=BASE_LON)
    d = make_dive(site_id=reef)
    add_snapshot(conn, d)
    close = {"name": "Almost Reef", "lat": BASE_LAT + 0.0005, "lon": BASE_LON}
    assert client.post(f"/api/dives/{d}/site", json={"new_site": close}).status_code == 409
    assert has_snapshot(conn, d)


def test_bulk_move_drops_snapshots_only_for_dives_that_moved(client, conn, make_site, make_dive):
    reef, quarry = make_site(name="Reef"), make_site(name="Quarry", lat=39.9, lon=-75.0)
    moved, stayed = make_dive(site_id=reef), make_dive(site_id=quarry)
    add_snapshot(conn, moved)
    add_snapshot(conn, stayed)
    r = client.post("/api/dives/site-bulk", json={"dive_ids": [moved, stayed], "site_id": quarry})
    assert r.get_json() == {"updated": 2}
    assert not has_snapshot(conn, moved)
    assert has_snapshot(conn, stayed)


# --- moving a site far drops its dives' snapshots (ADR 0024) -----------------------------


def test_moving_a_site_far_drops_its_dives_snapshots(client, conn, make_site, make_dive):
    reef = make_site(name="Molasses Reef", lat=25.01, lon=-80.37)
    a, b = make_dive(site_id=reef), make_dive(site_id=reef)
    other = make_dive(site_id=make_site(name="Elsewhere", lat=10.0, lon=10.0))
    for d in (a, b, other):
        add_snapshot(conn, d)
    r = client.patch(
        f"/api/sites/{reef}", json={"name": "Dutch Springs", "lat": 40.7, "lon": -75.3}
    )
    assert r.status_code == 200 and r.get_json()["lat"] == 40.7
    assert not has_snapshot(conn, a) and not has_snapshot(conn, b)
    assert has_snapshot(conn, other)


def test_nudging_or_renaming_a_site_keeps_snapshots(client, conn, make_site, make_dive):
    reef = make_site(lat=BASE_LAT, lon=BASE_LON)
    d = make_dive(site_id=reef)
    add_snapshot(conn, d)
    nudge = {"lat": BASE_LAT + 0.002, "lon": BASE_LON}  # ~222 m
    assert client.patch(f"/api/sites/{reef}", json=nudge).status_code == 200
    assert client.patch(f"/api/sites/{reef}", json={"name": "New name"}).status_code == 200
    assert has_snapshot(conn, d)


def test_refused_site_patch_keeps_snapshots(client, conn, make_site, make_dive):
    reef = make_site()
    d = make_dive(site_id=reef)
    add_snapshot(conn, d)
    assert client.patch(f"/api/sites/{reef}", json={"lat": 40.7, "lon": 999}).status_code == 400
    assert has_snapshot(conn, d)


def test_deleting_a_site_drops_its_dives_snapshots(client, conn, make_site, make_dive):
    reef = make_site()
    d = make_dive(site_id=reef)
    add_snapshot(conn, d)
    assert client.delete(f"/api/sites/{reef}").status_code == 204
    assert client.get(f"/api/dives/{d}").get_json()["site_id"] is None
    assert not has_snapshot(conn, d)


def test_geojson_counts_a_combined_dive_once(client, make_site, make_dive):
    # Frank, 2026-12-02: "count combos once". Two logs of one dive (ADR 0051) are one dive on
    # the map; a third, separate dive at the same site still counts.
    reef = make_site(name="Reef", lat=19.3, lon=-81.4)
    first = make_dive(site_id=reef, start_local="2025-03-01T09:00:00", duration_s=1800)
    second = make_dive(site_id=reef, start_local="2025-03-01T09:33:00", duration_s=1200)
    make_dive(site_id=reef, start_local="2025-03-01T14:00:00", duration_s=2400)
    assert client.post("/api/combinations", json={"dive_ids": [first, second]}).status_code == 201

    props = client.get("/api/sites.geojson").get_json()["features"][0]["properties"]
    assert props["dive_count"] == 2
    assert props["last_dived"] == "2025-03-01T14:00:00"

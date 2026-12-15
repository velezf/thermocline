"""GET /api/suggest-view and GET/PUT /api/settings (docs/api.md, owner thermocline.api)."""

import pytest

# --- GET /api/suggest-view -------------------------------------------------------------


def test_suggest_trip_uses_closest_dive_in_time(client, make_site, make_dive):
    a = make_site(name="A", lat=24.5, lon=-81.8)
    b = make_site(name="B", lat=25.1, lon=-80.4)
    make_dive(start_local="2025-06-08T10:00:00", site_id=a)  # 2.0 days before
    make_dive(start_local="2025-06-12T12:00:00", site_id=b)  # 2.08 days after
    make_dive(start_local="2025-06-10T09:00:00", site_id=b)  # 1 hour before: the closest
    target = make_dive(start_local="2025-06-10T10:00:00")
    body = client.get(f"/api/suggest-view?dive_id={target}").get_json()
    assert body == {"lat": 25.1, "lon": -80.4, "zoom": 11, "reason": "trip"}


def test_suggest_trip_prefers_nearest_neighbour(client, make_site, make_dive):
    a = make_site(name="A", lat=24.5, lon=-81.8)
    b = make_site(name="B", lat=25.1, lon=-80.4)
    make_dive(start_local="2025-06-08T10:00:00", site_id=a)  # 2.0 days before
    make_dive(start_local="2025-06-12T12:00:00", site_id=b)  # 2.08 days after
    target = make_dive(start_local="2025-06-10T10:00:00")
    body = client.get(f"/api/suggest-view?dive_id={target}").get_json()
    assert body == {"lat": 24.5, "lon": -81.8, "zoom": 11, "reason": "trip"}


def test_suggest_trip_window_is_three_days(client, make_site, make_dive):
    a = make_site(name="A", lat=24.5, lon=-81.8)
    make_dive(start_local="2025-06-13T10:00:00", site_id=a)  # exactly 3 days after
    target = make_dive(start_local="2025-06-10T10:00:00")
    assert client.get(f"/api/suggest-view?dive_id={target}").get_json()["reason"] == "trip"


def test_suggest_dive_with_own_site_opens_there(client, make_site, make_dive):
    s = make_site(lat=-8.27, lon=115.59)
    target = make_dive(site_id=s)
    body = client.get(f"/api/suggest-view?dive_id={target}").get_json()
    assert body == {"lat": -8.27, "lon": 115.59, "zoom": 11, "reason": "trip"}


def test_suggest_last_site_prefers_most_recently_dived(client, make_site, make_dive):
    old = make_site(name="Old", lat=10, lon=10)
    recent = make_site(name="Recent", lat=20, lon=20)
    make_site(name="Wishlist only, created last", lat=30, lon=30, wishlist=1)
    make_dive(start_local="2025-01-01T10:00:00", site_id=recent)
    make_dive(start_local="2024-01-01T10:00:00", site_id=old)
    target = make_dive(start_local="2025-06-01T10:00:00")  # > 3 days from both
    body = client.get(f"/api/suggest-view?dive_id={target}").get_json()
    assert body == {"lat": 20, "lon": 20, "zoom": 9, "reason": "last_site"}


def test_suggest_last_site_falls_back_to_newest_created(client, make_site, make_dive):
    make_site(name="First", lat=10, lon=10, created_at="2025-01-01T00:00:00Z")
    make_site(name="Newest", lat=40, lon=-70, created_at="2025-05-01T00:00:00Z")
    make_site(name="Middle", lat=11, lon=11, created_at="2025-03-01T00:00:00Z")
    target = make_dive()
    body = client.get(f"/api/suggest-view?dive_id={target}").get_json()
    assert body == {"lat": 40, "lon": -70, "zoom": 9, "reason": "last_site"}


def test_suggest_world_when_no_sites(client, make_dive):
    target = make_dive()
    body = client.get(f"/api/suggest-view?dive_id={target}").get_json()
    assert body == {"lat": 20, "lon": -40, "zoom": 2, "reason": "world"}


def test_suggest_opens_at_the_dives_own_gps_fix(client, make_site, make_dive):
    """A position the watch recorded on this dive beats a neighbour's site."""
    make_dive(start_local="2025-06-10T09:00:00", site_id=make_site(lat=24.5, lon=-81.8))
    target = make_dive(start_local="2025-06-10T11:00:00", gps_lat=12.1, gps_lon=-68.2)
    body = client.get(f"/api/suggest-view?dive_id={target}").get_json()
    assert body == {"lat": 12.1, "lon": -68.2, "zoom": 15, "reason": "gps"}


def test_suggest_a_placed_dive_opens_at_its_site_not_its_gps_fix(client, make_site, make_dive):
    target = make_dive(site_id=make_site(lat=12.0, lon=-68.0), gps_lat=12.1, gps_lon=-68.2)
    body = client.get(f"/api/suggest-view?dive_id={target}").get_json()
    assert body == {"lat": 12.0, "lon": -68.0, "zoom": 11, "reason": "trip"}


def test_suggest_errors(client):
    r = client.get("/api/suggest-view")
    assert r.status_code == 400 and "error" in r.get_json()
    assert client.get("/api/suggest-view?dive_id=x").status_code == 400
    r = client.get("/api/suggest-view?dive_id=999")
    assert r.status_code == 404 and "error" in r.get_json()


# --- /api/settings ---------------------------------------------------------------------


def test_settings_default_imperial(client):
    r = client.get("/api/settings")
    assert r.status_code == 200
    assert r.get_json() == {"units": "imperial"}


def test_settings_put_and_persist(client, conn):
    r = client.put("/api/settings", json={"units": "metric"})
    assert r.status_code == 200
    assert r.get_json() == {"units": "metric"}
    assert client.get("/api/settings").get_json() == {"units": "metric"}
    row = conn.execute("SELECT value FROM setting WHERE key = 'units'").fetchone()
    assert row[0] == "metric"
    client.put("/api/settings", json={"units": "imperial"})
    assert client.get("/api/settings").get_json() == {"units": "imperial"}


@pytest.mark.parametrize(
    "payload",
    [{}, {"units": "kelvin"}, {"units": None}, {"units": "metric", "theme": "dark"}, ["metric"]],
)
def test_settings_put_rejects_bad(client, payload):
    r = client.put("/api/settings", json=payload)
    assert r.status_code == 400
    assert "error" in r.get_json()
    assert client.get("/api/settings").get_json() == {"units": "imperial"}


def test_settings_ignores_corrupt_stored_value(client, conn):
    conn.execute("INSERT INTO setting (user_id, key, value) VALUES (1, 'units', 'furlongs')")
    conn.commit()
    assert client.get("/api/settings").get_json() == {"units": "imperial"}

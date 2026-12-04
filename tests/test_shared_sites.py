"""Sites are shared places (ADR 0055): one catalog, a creator and a visibility per site, and each
person's own wishlist flag and notes in ``site_note``.

Signed in as account 1 (conftest); account 2 is someone else.
"""

from __future__ import annotations

import sqlite3

import pytest

ME, THEM = 1, 2


@pytest.fixture
def them(conn):
    conn.execute("INSERT INTO user (id, name) VALUES (2, 'Them')")
    conn.commit()
    return THEM


def site(conn, name="Reef", by=ME, visibility="shared", lat=12.1, lon=-68.3, **kw) -> int:
    cols = {"name": name, "lat": lat, "lon": lon, "created_by": by, "visibility": visibility, **kw}
    cur = conn.execute(
        f"INSERT INTO site ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
        tuple(cols.values()),
    )
    conn.commit()
    return cur.lastrowid


def dive(conn, owner, site_id, n=1) -> int:
    cur = conn.execute(
        "INSERT INTO dive (user_id, fingerprint, start_local, site_id) VALUES (?, ?, ?, ?)",
        (owner, f"t:{owner}:{n}", f"2025-06-0{n}T10:00", site_id),
    )
    conn.commit()
    return cur.lastrowid


def note(conn, owner, site_id, wishlist=0, notes=""):
    conn.execute(
        "INSERT INTO site_note (user_id, site_id, wishlist, notes) VALUES (?, ?, ?, ?)",
        (owner, site_id, wishlist, notes),
    )
    conn.commit()


# ---------------------------------------------------------------- what the database refuses


def test_a_dive_may_use_a_shared_site_or_its_owners_private_one(conn, them):
    shared, mine, theirs = (
        site(conn, "S"),
        site(conn, "P", visibility="private"),
        site(conn, "T", by=THEM, visibility="private"),
    )
    dive(conn, THEM, shared, 1)
    dive(conn, ME, mine, 1)
    with pytest.raises(sqlite3.IntegrityError, match="shared site"):
        dive(conn, ME, theirs, 2)
    d = dive(conn, ME, shared, 3)
    with pytest.raises(sqlite3.IntegrityError, match="shared site"):
        conn.execute("UPDATE dive SET site_id = ? WHERE id = ?", (theirs, d))


def test_a_site_stays_shared_while_someone_else_uses_it(conn, them):
    used, noted, alone = site(conn, "U"), site(conn, "N"), site(conn, "A")
    dive(conn, THEM, used)
    note(conn, THEM, noted, wishlist=1)
    dive(conn, ME, alone)
    for s in (used, noted):
        with pytest.raises(sqlite3.IntegrityError, match="stays shared"):
            conn.execute("UPDATE site SET visibility = 'private' WHERE id = ?", (s,))
    conn.execute("UPDATE site SET visibility = 'private' WHERE id = ?", (alone,))


def test_a_note_cannot_go_on_someone_elses_private_site(conn, them):
    theirs = site(conn, "T", by=THEM, visibility="private")
    with pytest.raises(sqlite3.IntegrityError, match="shared site"):
        note(conn, ME, theirs, wishlist=1)


def test_visibility_is_shared_or_private(conn):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        site(conn, visibility="friends")


# ---------------------------------------------------------------- the catalog


def test_a_new_site_is_shared_and_mine_unless_kept_private(client, conn):
    shared = client.post("/api/sites", json={"name": "Salt Pier", "lat": 12.08, "lon": -68.28})
    private = client.post(
        "/api/sites",
        json={"name": "Secret quarry", "lat": 29.5, "lon": -82.6, "visibility": "private"},
    )
    assert shared.status_code == private.status_code == 201
    assert shared.get_json()["visibility"] == "shared"
    assert private.get_json()["visibility"] == "private"
    assert shared.get_json()["mine"] is shared.get_json()["editable"] is True
    rows = conn.execute("SELECT created_by, visibility FROM site ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [(ME, "shared"), (ME, "private")]


def test_wishlist_and_notes_on_a_new_site_are_my_own_note(client, conn):
    body = {"name": "Salt Pier", "lat": 12.08, "lon": -68.28, "wishlist": True, "notes": "Dawn"}
    created = client.post("/api/sites", json=body).get_json()
    assert (created["wishlist"], created["notes"]) == (1, "Dawn")
    row = conn.execute("SELECT user_id, wishlist, notes FROM site_note").fetchone()
    assert tuple(row) == (ME, 1, "Dawn")


def test_the_catalog_has_shared_sites_and_only_my_private_ones(client, conn, them):
    site(conn, "Mine shared")
    site(conn, "Mine private", visibility="private")
    theirs = site(conn, "Theirs shared", by=THEM)
    site(conn, "Theirs private", by=THEM, visibility="private")
    note(conn, THEM, theirs, wishlist=1, notes="their note")
    rows = client.get("/api/sites").get_json()
    assert sorted(r["name"] for r in rows) == ["Mine private", "Mine shared", "Theirs shared"]
    row = next(r for r in rows if r["name"] == "Theirs shared")
    assert (row["wishlist"], row["notes"], row["mine"], row["editable"]) == (0, "", False, False)
    assert all("created_by" not in r for r in rows)  # who added a site isn't shown


def test_someone_elses_private_site_is_missing_everywhere(client, conn, them):
    theirs = site(conn, "Theirs private", by=THEM, visibility="private")
    missing = 987654
    for method, path, body in [
        ("PATCH", "/api/sites/{}", {"notes": "x"}),
        ("DELETE", "/api/sites/{}", None),
        ("GET", "/api/outlook/sites/{}", None),
    ]:
        mine = client.open(path.format(theirs), method=method, json=body)
        gone = client.open(path.format(missing), method=method, json=body)
        assert mine.status_code == gone.status_code == 404, path
    d = dive(conn, ME, None)
    r = client.post(f"/api/dives/{d}/site", json={"site_id": theirs})
    assert r.status_code == 404
    near = client.get("/api/sites/nearby", query_string={"lat": 12.1, "lon": -68.3}).get_json()
    assert near == []


# ---------------------------------------------------------------- who may change a site


def test_anyone_keeps_their_own_notes_on_a_shared_site(client, conn, them):
    theirs = site(conn, "Theirs", by=THEM)
    r = client.patch(f"/api/sites/{theirs}", json={"wishlist": True, "notes": "go at dawn"})
    assert r.status_code == 200
    assert (r.get_json()["wishlist"], r.get_json()["notes"]) == (1, "go at dawn")
    assert conn.execute("SELECT name FROM site WHERE id = ?", (theirs,)).fetchone()[0] == "Theirs"


def test_only_the_creator_or_an_admin_changes_a_shared_sites_place(client, conn, them):
    theirs = site(conn, "Theirs", by=THEM)
    r = client.patch(f"/api/sites/{theirs}", json={"name": "Renamed", "wishlist": True})
    assert r.status_code == 403
    assert conn.execute("SELECT name FROM site WHERE id = ?", (theirs,)).fetchone()[0] == "Theirs"
    assert conn.execute("SELECT count(*) FROM site_note").fetchone()[0] == 0  # all or nothing
    conn.execute("UPDATE user SET is_admin = 1 WHERE id = 1")
    conn.commit()
    r = client.patch(f"/api/sites/{theirs}", json={"name": "Renamed"})
    assert r.status_code == 200 and r.get_json()["editable"] is True


def test_only_the_creator_changes_visibility(client, conn, them):
    theirs = site(conn, "Theirs", by=THEM)
    conn.execute("UPDATE user SET is_admin = 1 WHERE id = 1")
    conn.commit()
    assert client.patch(f"/api/sites/{theirs}", json={"visibility": "private"}).status_code == 403


def test_my_site_stays_shared_while_someone_else_dives_it(client, conn, them):
    mine = site(conn, "Mine")
    dive(conn, THEM, mine)
    r = client.patch(f"/api/sites/{mine}", json={"visibility": "private"})
    assert r.status_code == 409 and "shared" in r.get_json()["error"]
    lone = site(conn, "Lone")
    assert client.patch(f"/api/sites/{lone}", json={"visibility": "private"}).status_code == 200


def test_deleting_a_site(client, conn, them):
    theirs, used, lone = site(conn, "Theirs", by=THEM), site(conn, "Used"), site(conn, "Lone")
    dive(conn, THEM, used)
    my_dive = dive(conn, ME, lone)
    assert client.delete(f"/api/sites/{theirs}").status_code == 403
    r = client.delete(f"/api/sites/{used}")
    assert r.status_code == 409 and "someone else" in r.get_json()["error"]
    assert client.delete(f"/api/sites/{lone}").status_code == 204
    assert conn.execute("SELECT site_id FROM dive WHERE id = ?", (my_dive,)).fetchone()[0] is None


def test_set_area_needs_every_site_to_be_mine(client, conn, them):
    mine, theirs = site(conn, "Mine"), site(conn, "Theirs", by=THEM)
    r = client.post("/api/sites/area", json={"site_ids": [mine, theirs], "area": "Bonaire"})
    assert r.status_code == 403
    areas = [r[0] for r in conn.execute("SELECT area FROM site ORDER BY id")]
    assert areas == ["", ""]


def test_fill_areas_touches_only_sites_i_may_change(client, conn, them):
    site(conn, "Named", area="Bonaire", country="Bonaire", lat=12.1, lon=-68.3)
    mine = site(conn, "Mine", lat=12.11, lon=-68.31)
    theirs = site(conn, "Theirs", by=THEM, lat=12.12, lon=-68.32)
    client.post("/api/sites/fill-areas")
    got = dict(conn.execute("SELECT id, area FROM site").fetchall())
    assert (got[mine], got[theirs]) == ("Bonaire", "")


def test_a_private_site_lends_its_area_to_nobody_else(client, conn, them):
    site(conn, "Their hideout", by=THEM, visibility="private", area="Hidden Bay", country="X")
    made = client.post("/api/sites", json={"name": "Mine", "lat": 12.1001, "lon": -68.3001})
    assert made.get_json()["area"] != "Hidden Bay"


# ---------------------------------------------------------------- my sites


def test_the_sites_page_and_the_map_show_my_sites(client, conn, them):
    dived, wished, added = (
        site(conn, "Dived", by=THEM),
        site(conn, "Wished", by=THEM),
        site(conn, "Added"),
    )
    site(conn, "Untouched", by=THEM)
    dive(conn, ME, dived)
    note(conn, ME, wished, wishlist=1)
    page = client.get("/sites").get_data(as_text=True)
    assert "Dived" in page and "Wished" in page and "Added" in page and "Untouched" not in page
    features = client.get("/api/sites.geojson").get_json()["features"]
    props = {f["properties"]["name"]: f["properties"] for f in features}
    assert set(props) == {"Dived", "Wished", "Added"}
    assert props["Wished"]["wishlist"] == 1 and props["Dived"]["dive_count"] == 1
    assert added  # created by me: on the map even with no dive or note


def test_the_export_carries_my_wishlisted_sites_without_dives(client, conn, them):
    wished = site(conn, "Wished", by=THEM)
    note(conn, ME, wished, wishlist=1, notes="next trip")
    site(conn, "Untouched", by=THEM)
    xml = client.get("/export/subsurface.ssrf").get_data(as_text=True)
    assert 'name="Wished"' in xml and "next trip" in xml and "Untouched" not in xml


def test_my_data_keeps_my_sites_and_only_my_notes(client, conn, them, tmp_path):
    shared = site(conn, "Shared", by=THEM)
    note(conn, ME, shared, wishlist=1, notes="mine")
    note(conn, THEM, shared, notes="theirs-7c1d")
    site(conn, "Their private", by=THEM, visibility="private")
    path = tmp_path / "mine.sqlite3"
    path.write_bytes(client.get("/data/thermocline.sqlite3").data)
    copy = sqlite3.connect(path)
    assert copy.execute("SELECT name, created_by FROM site").fetchall() == [("Shared", None)]
    assert copy.execute("SELECT user_id, notes FROM site_note").fetchall() == [(ME, "mine")]
    assert copy.execute("PRAGMA foreign_key_check").fetchall() == []
    assert b"theirs-7c1d" not in path.read_bytes()


def test_suggest_view_falls_back_to_my_newest_site(client, conn, them):
    site(conn, "Mine", lat=10.0, lon=-60.0)
    site(conn, "Theirs, newer", by=THEM, lat=40.0, lon=-30.0)
    d = dive(conn, ME, None)
    view = client.get("/api/suggest-view", query_string={"dive_id": d}).get_json()
    assert (view["lat"], view["reason"]) == (10.0, "last_site")

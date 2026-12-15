"""Isolation between accounts (ADR 0055): every route, called as B with A's ids.

A owns a full log, its text marked with ``SECRET``. B is signed in. For every route in the
app (``CASES`` must cover them all, or ``test_every_route_is_covered`` fails):

- A's rows are exactly as they were afterwards;
- no response carries A's text;
- a route naming A's dive, trip, course or combination answers exactly as it does for one
  that does not exist (404, never 403, which would confirm the id).

Sites are a shared catalog (ADR 0055): here a site write is checked only for what it does to
A's own rows; who may change a shared site is the shared-site rules' to decide.
"""

from __future__ import annotations

import io

import pytest

SECRET = "A-SECRET-91ce"
A, B = 1, 2
MISSING = 987654
# Tables of a person's own rows, compared before and after each request.
OWNED = (
    "setting",
    "import_source",
    "trip",
    "dive",
    "course",
    "course_dive",
    "combination",
    "combination_dive",
    "sample",
    "raw_log",
    "conditions_snapshot",
    "photo",
    "site_note",
    "passkey",
    "session",
)


@pytest.fixture
def world(app, conn):
    """A's log (account 1), B's one dive (account 2), and B signed in."""
    conn.executescript(
        f"""
        UPDATE user SET name = '{SECRET} name' WHERE id = 1;
        INSERT INTO user (id, name) VALUES (2, 'B');
        INSERT INTO site (id, name, lat, lon, created_by) VALUES (1, 'Shared reef', 12.1, -68.3, 1);
        INSERT INTO site (id, name, lat, lon, created_by, visibility, area)
            VALUES (2, '{SECRET} hideout', 12.2, -68.2, 1, 'private', '{SECRET} bay');
        INSERT INTO site_note (user_id, site_id, wishlist, notes) VALUES (1, 1, 1, '{SECRET} note'),
                                                                        (1, 2, 1, '');
        INSERT INTO import_source (id, user_id, sha256, filename, importer)
            VALUES (1, 1, 'h', '{SECRET}.db', 'x');
        INSERT INTO trip (id, user_id, name, journal) VALUES (1, 1, '{SECRET} trip', '{SECRET}');
        INSERT INTO course (id, user_id, name, instructor) VALUES (1, 1, '{SECRET} course', '{SECRET}');
        INSERT INTO dive (id, user_id, fingerprint, start_local, duration_s, max_depth_m, site_id,
                          trip_id, import_source_id, title, journal, buddy, tags)
            VALUES (1, 1, 'a:1', '2025-06-01T10:00:00', 1800, 18, 1, 1, 1, '{SECRET} title',
                    '{SECRET} journal', '{SECRET} buddy', '{SECRET}'),
                   (2, 1, 'a:2', '2025-06-01T10:35:00', 1200, 12, 1, 1, 1, '{SECRET} two', '', '', ''),
                   (3, 1, 'a:3', '2025-06-02T10:00:00', 1500, 15, NULL, NULL, 1, '{SECRET} inbox', '', '', ''),
                   (10, 2, 'b:1', '2025-07-01T10:00:00', 1500, 10, 1, NULL, NULL, 'B dive', '', '', '');
        INSERT INTO sample (dive_id, user_id, t_s, depth_m) VALUES (1, 1, 0, 0), (1, 1, 60, 18);
        INSERT INTO raw_log (dive_id, user_id, format, data) VALUES (1, 1, 'x', X'00');
        INSERT INTO conditions_snapshot (dive_id, user_id, wave_height_m, sources_json)
            VALUES (1, 1, 2.5, '{{"{SECRET}": 1}}');
        INSERT INTO course_dive (dive_id, user_id, course_id) VALUES (1, 1, 1);
        INSERT INTO combination (id, user_id) VALUES (1, 1);
        INSERT INTO combination_dive (dive_id, user_id, combination_id) VALUES (1, 1, 1), (2, 1, 1);
        INSERT INTO setting (user_id, key, value) VALUES (1, 'units', 'metric');
        INSERT INTO photo (id, user_id, dive_id, path, caption) VALUES (1, 1, 1, 'p.jpg', '{SECRET}');
        INSERT INTO passkey (id, user_id, credential_id, public_key, name)
            VALUES (1, 1, X'0102', X'0304', '{SECRET} phone');
        INSERT INTO session (token_hash, user_id, passkey_id, expires_at)
            VALUES ('{SECRET}-hash', 1, 1, '2999-01-01T00:00:00Z');
        """
    )
    conn.commit()
    app.config["LOCAL_ACCOUNT"] = B
    return conn


def owned_by_a(conn) -> dict:
    rows = {
        t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} WHERE user_id = 1")] for t in OWNED
    }
    rows["user"] = [tuple(r) for r in conn.execute("SELECT * FROM user WHERE id = 1")]
    rows["site"] = [tuple(r) for r in conn.execute("SELECT * FROM site WHERE created_by = 1")]
    return rows


# A's private site stands for site ids: it must answer as a missing one. The shared reef, which
# A added, has its own tests below.
A_IDS = {
    "dive_id": 1,
    "trip_id": 1,
    "course_id": 1,
    "combination_id": 1,
    "site_id": 2,
    "passkey_id": 1,
    "user_id": 1,
}
NEW_DIVE = {"start_local": "2025-08-01T10:00", "duration_s": 600, "max_depth_m": 5}

# (method, rule) -> request: "json" body, "query", "file" upload; "a_ids" for routes that
# name A's rows in the path (compared with a missing id). A's ids appear in bodies too.
CASES: dict[tuple[str, str], dict] = {
    ("GET", "/"): {},
    ("GET", "/api/ais/status"): {},
    ("GET", "/api/ais/stream"): {"skip_body": True},
    ("GET", "/api/ais/vessels"): {},
    ("POST", "/api/ais/watch"): {"json": {"bbox": [-69, 12, -68, 13]}},
    ("POST", "/api/combinations"): {"json": {"dive_ids": [1, 2, 10]}},
    ("GET", "/api/combinations/<int:combination_id>"): {"a_ids": True},
    ("DELETE", "/api/combinations/<int:combination_id>"): {"a_ids": True},
    ("GET", "/api/conditions"): {"query": {"lat": 12.1, "lon": -68.3, "date": "2025-06-01"}},
    ("GET", "/api/courses"): {},
    ("POST", "/api/courses"): {"json": {"name": "B course", "dive_ids": [1, 10]}},
    ("GET", "/api/courses/<int:course_id>"): {"a_ids": True},
    ("PATCH", "/api/courses/<int:course_id>"): {"a_ids": True, "json": {"name": "x"}},
    ("DELETE", "/api/courses/<int:course_id>"): {"a_ids": True},
    ("GET", "/api/dives"): {"query": {"site_id": 1}},
    ("POST", "/api/dives"): {"json": {**NEW_DIVE, "trip_id": 1}},
    ("GET", "/api/dives/<int:dive_id>"): {"a_ids": True},
    ("PATCH", "/api/dives/<int:dive_id>"): {"a_ids": True, "json": {"title": "x"}},
    ("DELETE", "/api/dives/<int:dive_id>"): {"a_ids": True},
    ("POST", "/api/dives/<int:dive_id>/conditions"): {"a_ids": True},
    ("GET", "/api/dives/<int:dive_id>/conditions"): {"a_ids": True},
    ("GET", "/api/dives/<int:dive_id>/samples"): {"a_ids": True},
    ("POST", "/api/dives/<int:dive_id>/site"): {"a_ids": True, "json": {"site_id": 1}},
    ("POST", "/api/dives/edit-bulk"): {"json": {"dive_ids": [1, 10], "changes": {"buddy": "x"}}},
    ("GET", "/api/dives/inbox"): {},
    ("POST", "/api/dives/site-bulk"): {"json": {"dive_ids": [10], "site_id": 2}},
    ("GET", "/api/geocode"): {"query": {"q": "Bonaire"}},
    ("GET", "/api/layers"): {},
    ("GET", "/api/outlook/sites/<int:site_id>"): {"a_ids": True},
    ("GET", "/api/particles/<field>"): {"path": "/api/particles/currents"},
    ("GET", "/api/pois"): {"query": {"bbox": "-69,12,-68,13"}},
    ("POST", "/api/pois/fetch"): {"json": {"bbox": [-69, 12, -68, 13]}},
    ("GET", "/api/reverse"): {"query": {"lat": 12.1, "lon": -68.3}},
    ("GET", "/api/settings"): {},
    ("PUT", "/api/settings"): {"json": {"units": "imperial"}},
    ("GET", "/api/sites"): {},
    ("POST", "/api/sites"): {"json": {"name": "B's new site", "lat": 12.2001, "lon": -68.2001}},
    ("GET", "/api/sites.geojson"): {},
    ("PATCH", "/api/sites/<int:site_id>"): {"a_ids": True, "json": {"notes": "x"}},
    ("DELETE", "/api/sites/<int:site_id>"): {"a_ids": True},
    ("POST", "/api/sites/area"): {"json": {"site_ids": [1, 2], "area": "Bonaire", "country": "BQ"}},
    ("POST", "/api/sites/fill-areas"): {},
    ("GET", "/api/sites/nearby"): {"query": {"lat": 12.2, "lon": -68.2, "radius_m": 50000}},
    ("GET", "/api/suggest-view"): {"query": {"dive_id": 1}, "expect": 404},
    ("GET", "/api/trips"): {},
    ("POST", "/api/trips"): {"json": {"name": "B trip", "dive_ids": [1, 10]}},
    ("GET", "/api/trips/<int:trip_id>"): {"a_ids": True},
    ("PATCH", "/api/trips/<int:trip_id>"): {"a_ids": True, "json": {"name": "x"}},
    ("DELETE", "/api/trips/<int:trip_id>"): {"a_ids": True},
    # Buddies (ADR 0057). A and B are not buddies here; tests/test_buddies.py covers what a
    # buddy sees. Accounts see each other's names ("names"), and nothing else.
    ("GET", "/buddies"): {"names": True},
    ("GET", "/api/buddies"): {"names": True},
    ("POST", "/api/buddies"): {"json": {"user_id": 1}},
    ("POST", "/api/buddies/<int:user_id>/accept"): {"a_ids": True},
    ("POST", "/api/buddies/<int:user_id>/decline"): {"a_ids": True},
    ("DELETE", "/api/buddies/<int:user_id>"): {"a_ids": True},
    ("GET", "/buddies/<int:user_id>"): {"a_ids": True},
    ("GET", "/buddies/<int:user_id>/dives/<int:dive_id>"): {"a_ids": True},
    ("GET", "/buddies/<int:user_id>/trips/<int:trip_id>"): {"a_ids": True},
    ("GET", "/api/dives/<int:dive_id>/together"): {"a_ids": True},
    ("POST", "/api/dives/<int:dive_id>/together"): {
        "a_ids": True,
        "json": {"dive_id": 10, "together": True},
    },
    ("GET", "/api/sharing"): {},
    ("PUT", "/api/sharing"): {"json": {"new_dives": "private"}},
    ("POST", "/api/sharing/all-dives"): {"json": {"audience": "buddies"}},
    ("GET", "/combinations/<int:combination_id>"): {"a_ids": True},
    ("GET", "/courses"): {},
    ("GET", "/courses/<int:course_id>"): {"a_ids": True},
    ("GET", "/data"): {},
    ("GET", "/data/thermocline.sqlite3"): {},
    ("GET", "/dives/<int:dive_id>"): {"a_ids": True},
    ("GET", "/dives/new"): {},
    ("GET", "/export/subsurface.ssrf"): {},
    ("GET", "/import"): {},
    ("POST", "/import"): {"file": True},
    ("GET", "/inbox"): {},
    ("GET", "/logbook"): {},
    ("GET", "/sites"): {},
    ("GET", "/trips"): {},
    ("GET", "/trips/<int:trip_id>"): {"a_ids": True},
    # signing in (public) and your account (ADR 0056)
    ("POST", "/api/auth/signin/options"): {},
    ("POST", "/api/auth/signin/verify"): {
        "json": {"challenge_id": "x", "credential": {"rawId": "AQI"}}
    },
    ("POST", "/api/auth/link/options"): {"json": {"token": "x" * 43, "name": "B"}},
    ("POST", "/api/auth/link/verify"): {"json": {"token": "x" * 43, "challenge_id": "x"}},
    ("POST", "/api/auth/signout"): {},
    ("GET", "/api/account"): {},
    ("POST", "/api/account/passkeys/options"): {},
    ("POST", "/api/account/passkeys/verify"): {"json": {"challenge_id": "x", "credential": {}}},
    ("PATCH", "/api/account/passkeys/<int:passkey_id>"): {"a_ids": True, "json": {"name": "x"}},
    ("DELETE", "/api/account/passkeys/<int:passkey_id>"): {"a_ids": True},
    ("GET", "/signin"): {},
    ("GET", "/invite"): {},
    ("GET", "/recover"): {},
    ("GET", "/account"): {},
    ("GET", "/welcome"): {},  # the public front page (ADR 0062)
}
PUBLIC = {"static", "healthz", "favicon"}


def test_b_cannot_sign_in_with_as_passkey_or_session(app, world):
    """A's session cookie (if B had its hash, not its token) and A's passkey do nothing for B."""
    stranger = app.test_client()
    stranger.set_cookie("thermocline_session", f"{SECRET}-hash")
    app.config["LOCAL_ACCOUNT"] = None
    assert stranger.get("/api/account").status_code == 401


def routes(app):
    for rule in app.url_map.iter_rules():
        if rule.endpoint in PUBLIC:
            continue
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            yield method, rule.rule


def test_every_route_is_covered(app):
    found = set(routes(app))
    assert found - set(CASES) == set(), "add each new route to CASES (and check what it shows)"
    assert set(CASES) - found == set(), "CASES names a route the app no longer has"


def _path(rule: str, ids: dict) -> str:
    path = rule
    for name, value in ids.items():
        path = path.replace(f"<int:{name}>", str(value))
    return path


def _call(client, method: str, path: str, case: dict):
    kwargs: dict = {"query_string": case.get("query")}
    if "json" in case:
        kwargs["json"] = case["json"]
    if case.get("file"):
        kwargs["data"] = {"file": (io.BytesIO(b"not a shearwater export"), "x.db")}
        kwargs["content_type"] = "multipart/form-data"
    return client.open(path, method=method, **kwargs)


@pytest.mark.parametrize("method, rule", sorted(CASES))
def test_b_cannot_see_or_change_as_data(client, world, method, rule):
    case = CASES[(method, rule)]
    before = owned_by_a(world)
    path = case.get("path") or _path(rule, A_IDS)
    response = _call(client, method, path, case)
    assert owned_by_a(world) == before, f"{method} {path} changed A's rows"
    if not case.get("skip_body"):
        shown = response.get_data()
        if case.get("names"):
            shown = shown.replace(f"{SECRET} name".encode(), b"")
        assert SECRET.encode() not in shown, f"{method} {path} showed A's data"
    if case.get("a_ids"):
        missing = _call(client, method, _path(rule, dict.fromkeys(A_IDS, MISSING)), case)
        assert response.status_code == missing.status_code == 404, (method, path)
        assert response.get_data() == missing.get_data(), "A's id answered unlike a missing one"
    if "expect" in case:
        assert response.status_code == case["expect"]


def test_b_sees_none_of_as_dives_counted_at_a_shared_site(client, world):
    features = client.get("/api/sites.geojson").get_json()["features"]
    (reef,) = [f for f in features if f["properties"]["id"] == 1]
    assert reef["properties"]["dive_count"] == 1  # B's own dive only, not A's three
    page = client.get("/sites").get_data(as_text=True)
    assert "Shared reef" in page


def test_b_lists_only_bs_own_dives(client, world):
    assert [d["id"] for d in client.get("/api/dives").get_json()] == [10]
    assert client.get("/api/dives/inbox").get_json() == []
    assert client.get("/api/trips").get_json() == []
    assert client.get("/api/courses").get_json() == []
    assert client.get("/api/settings").get_json() == {"units": "imperial"}  # not A's metric


def test_bs_bulk_change_naming_as_dive_changes_nothing_at_all(client, world):
    """All or nothing: naming one of A's dives fails the whole request, B's dive included."""
    r = client.post("/api/dives/edit-bulk", json={"dive_ids": [1, 10], "changes": {"buddy": "x"}})
    assert r.status_code == 400 and r.get_json()["missing"] == [1]
    assert world.execute("SELECT buddy FROM dive WHERE id = 10").fetchone()[0] == ""


def test_b_keeps_bs_own_note_on_as_shared_site_and_cannot_move_it(client, world):
    before = owned_by_a(world)
    r = client.patch("/api/sites/1", json={"wishlist": True, "notes": "B's note"})
    assert r.status_code == 200 and r.get_json()["notes"] == "B's note"
    assert SECRET.encode() not in r.get_data()  # A's note on the same site stays A's
    for change in ({"name": "Renamed"}, {"lat": 13.5}, {"visibility": "private"}):
        assert client.patch("/api/sites/1", json=change).status_code == 403, change
    assert client.delete("/api/sites/1").status_code == 403
    assert owned_by_a(world) == before


def test_b_cannot_log_a_dive_at_as_private_site(client, world):
    for body in ({"site_id": 2},):
        assert client.post("/api/dives/10/site", json=body).status_code == 404
    r = client.post("/api/dives/site-bulk", json={"dive_ids": [10], "site_id": 2})
    assert r.status_code == 400
    r = client.patch("/api/dives/10", json={"title": "x"})
    assert r.status_code == 200
    made = client.post("/api/dives", json={**NEW_DIVE, "site_id": 2})
    assert made.status_code == 400
    assert world.execute("SELECT site_id FROM dive WHERE id = 10").fetchone()[0] == 1


def test_as_private_site_lends_b_no_area(client, world):
    made = client.post("/api/sites", json={"name": "Near", "lat": 12.2001, "lon": -68.2001})
    assert made.status_code == 201 and SECRET not in made.get_json()["area"]

import xml.etree.ElementTree as ET

import pytest

from thermocline import FEATURES


def test_healthz(client):
    assert client.get("/healthz").get_json() == {"ok": True}


def test_schema_creates_every_table(conn):
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    expected = {
        "setting",
        "import_source",
        "trip",
        "site",
        "dive",
        "sample",
        "raw_log",
        "conditions_snapshot",
        "poi",
        "photo",
        "course",
        "course_dive",
    }
    assert expected <= names


def _log_from_before_migrations(path):
    """A real log from before migrations: the baseline schema at version 0 (ADR 0055)."""
    from importlib import resources

    from thermocline import migrations
    from thermocline.db import connect

    conn = connect(str(path))
    conn.executescript(resources.files(migrations).joinpath("0001_baseline.sql").read_text())
    return conn


def test_init_db_adds_course_tables_to_an_existing_database(tmp_path):
    """A log made before courses existed gains them at startup, keeping its dives."""
    from thermocline.db import init_db

    conn = _log_from_before_migrations(tmp_path / "old.sqlite3")
    conn.executescript(
        "DROP TABLE course_dive; DROP TABLE course;"
        "INSERT INTO dive (id, fingerprint, start_local) VALUES (7, 'x:7', '2025-06-01T10:00');"
    )
    init_db(conn, backup=lambda label: None)
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"course", "course_dive"} <= names
    assert conn.execute("SELECT id FROM dive").fetchone()[0] == 7


def test_init_db_is_idempotent(runner):
    assert runner.invoke(args=["init-db"]).exit_code == 0
    assert runner.invoke(args=["init-db"]).exit_code == 0


def test_dive_fingerprint_is_unique(make_dive, conn):
    import sqlite3

    import pytest

    make_dive(fingerprint="x:1")
    with pytest.raises(sqlite3.IntegrityError):
        make_dive(fingerprint="x:1")


def test_site_rejects_out_of_range_lat(make_site):
    import sqlite3

    import pytest

    with pytest.raises(sqlite3.IntegrityError):
        make_site(lat=91)


def test_features_are_all_namespaced():
    assert all(f.startswith("thermocline.") for f in FEATURES)


def test_unknown_api_route_returns_json_404(client):
    r = client.get("/api/dives/not-a-number")
    assert r.status_code == 404
    assert r.is_json and "error" in r.get_json()


def test_wrong_method_on_api_returns_json_405(client):
    r = client.delete("/api/settings")
    assert r.status_code == 405
    assert r.is_json and "error" in r.get_json()


def test_unknown_page_stays_html(client):
    r = client.get("/no-such-page")
    assert r.status_code == 404
    assert not r.is_json


def test_instance_folder_is_at_the_repo_root(app):
    """Frank's database lives in <repo>/instance (README, ADR 0011), not src/instance."""
    from conftest import REPO_ROOT

    assert app.instance_path == str(REPO_ROOT / "instance")


def test_init_db_adds_a_column_schema_sql_declares_to_an_existing_database(tmp_path):
    """A log made before dive titles existed gains the column at startup; rows keep their data."""
    from thermocline.db import init_db

    conn = _log_from_before_migrations(tmp_path / "old.sqlite3")
    conn.executescript(
        "ALTER TABLE dive DROP COLUMN title;"
        "INSERT INTO dive (id, fingerprint, start_local, buddy) VALUES (7, 'x:7', '2025-06-01', 'Sam');"
    )
    init_db(conn, backup=lambda label: None)
    row = conn.execute("SELECT title, buddy FROM dive WHERE id = 7").fetchone()
    assert tuple(row) == ("", "Sam")


def test_add_missing_columns_adds_only_what_is_missing():
    import sqlite3

    from thermocline.db import add_missing_columns

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE t (a INTEGER PRIMARY KEY, b TEXT)")
    conn.execute("INSERT INTO t (b) VALUES ('kept')")
    schema = "CREATE TABLE IF NOT EXISTS t (a INTEGER PRIMARY KEY, b TEXT, c TEXT NOT NULL DEFAULT 'x', d REAL);"
    assert add_missing_columns(conn, schema) == ["t.c", "t.d"]
    assert conn.execute("SELECT b, c, d FROM t").fetchone() == ("kept", "x", None)
    assert add_missing_columns(conn, schema) == []


def test_add_missing_columns_refuses_a_column_sqlite_cannot_add():
    import sqlite3

    import pytest

    from thermocline.db import add_missing_columns

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE t (a INTEGER PRIMARY KEY)")
    schema = "CREATE TABLE IF NOT EXISTS t (a INTEGER PRIMARY KEY, c TEXT NOT NULL);"
    with pytest.raises(RuntimeError, match="t.c"):
        add_missing_columns(conn, schema)


# ---------------------------------------------------------------- the browser icon


def _png_size(body: bytes) -> tuple[int, int]:
    """A PNG's width and height from its IHDR chunk."""
    assert body[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    return int.from_bytes(body[16:20], "big"), int.from_bytes(body[20:24], "big")


@pytest.mark.parametrize("path", ["/", "/logbook", "/import", "/trips", "/welcome"])
def test_every_page_links_the_icon(client, path):
    """Pages extend base.html, so each names the SVG icon, the PNG fallback and the
    home-screen icon."""
    body = client.get(path).get_data(as_text=True)
    assert '<link rel="icon" href="/favicon.ico" sizes="32x32">' in body
    assert '<link rel="icon" href="/static/icons/thermocline.svg" type="image/svg+xml">' in body
    assert '<link rel="apple-touch-icon" href="/static/icons/apple-touch-icon.png">' in body


def test_the_svg_icon_is_served(client):
    resp = client.get("/static/icons/thermocline.svg")
    assert resp.status_code == 200 and resp.mimetype == "image/svg+xml"
    # a standalone SVG is XML: browsers show nothing for one that does not parse
    root = ET.fromstring(resp.data)
    assert root.tag == "{http://www.w3.org/2000/svg}svg" and root.get("viewBox") == "0 0 64 64"


def test_favicon_ico_is_a_32_pixel_png(client):
    """Browsers ask for /favicon.ico on their own (an API page has no <link>); it was a 404."""
    resp = client.get("/favicon.ico")
    assert resp.status_code == 200 and resp.mimetype == "image/png"
    assert _png_size(resp.data) == (32, 32)
    assert "max-age" in resp.headers.get("Cache-Control", "")


def test_the_home_screen_icon_is_180_pixels(client):
    resp = client.get("/static/icons/apple-touch-icon.png")
    assert resp.status_code == 200 and _png_size(resp.data) == (180, 180)


def test_api_paths_still_404_as_json_beside_the_icon(client):
    resp = client.get("/api/favicon.ico")
    assert resp.status_code == 404 and resp.is_json


# --- Headers on every response (docs/api.md) ------------------------------------------------

BROWSER_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


@pytest.mark.parametrize(
    "path",
    ["/", "/signin", "/welcome", "/healthz", "/api/dives", "/api/no-such-route", "/no-such-page",
     "/static/js/units.js", "/favicon.ico"],
)  # fmt: skip
def test_every_response_tells_the_browser_not_to_sniff_frame_or_leak_the_path(client, path):
    response = client.get(path)
    for name, value in BROWSER_HEADERS.items():
        assert response.headers.get(name) == value, (path, response.status_code, name)


def test_a_signed_out_answer_carries_the_headers_too(app):
    app.config["LOCAL_ACCOUNT"] = None
    response = app.test_client().get("/api/dives")
    assert response.status_code == 401
    assert response.headers["X-Frame-Options"] == "DENY"


def test_a_route_s_own_header_is_kept(app):
    @app.get("/healthz/own-policy")
    def own_policy():
        return {"ok": True}, 200, {"Referrer-Policy": "no-referrer"}

    response = app.test_client().get("/healthz/own-policy")
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Content-Type-Options"] == "nosniff"

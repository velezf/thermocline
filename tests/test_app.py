from thermocline import FEATURES


def test_healthz(client):
    assert client.get("/healthz").get_json() == {"ok": True}


def test_schema_creates_every_table(conn):
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    expected = {
        "setting", "import_source", "trip", "site", "dive", "sample",
        "raw_log", "conditions_snapshot", "poi", "photo", "course", "course_dive",
    }
    assert expected <= names


def test_init_db_adds_course_tables_to_an_existing_database(app, conn, make_dive):
    """A log made before courses existed gains them at startup, keeping its dives."""
    from thermocline.db import init_db

    dive = make_dive()
    conn.executescript("DROP TABLE course_dive; DROP TABLE course;")
    init_db(conn)
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"course", "course_dive"} <= names
    assert conn.execute("SELECT id FROM dive").fetchone()[0] == dive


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


def test_init_db_adds_a_column_schema_sql_declares_to_an_existing_database(app, conn, make_dive):
    """A log made before dive titles existed gains the column at startup; rows keep their data."""
    from thermocline.db import init_db

    dive = make_dive(buddy="Sam")
    conn.execute("ALTER TABLE dive DROP COLUMN title")
    conn.commit()
    init_db(conn)
    row = conn.execute("SELECT title, buddy FROM dive WHERE id = ?", (dive,)).fetchone()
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

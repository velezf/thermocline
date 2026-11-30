from thermocline import FEATURES


def test_healthz(client):
    assert client.get("/healthz").get_json() == {"ok": True}


def test_schema_creates_every_table(conn):
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    expected = {
        "setting", "import_source", "trip", "site", "dive", "sample",
        "raw_log", "conditions_snapshot", "poi", "photo",
    }
    assert expected <= names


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

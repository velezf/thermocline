import os
from pathlib import Path

import pytest

from thermocline import create_app
from thermocline.db import connect

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def app(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "test.sqlite3"),
            "NETWORK_ENABLED": False,
            "AISSTREAM_API_KEY": None,
            "RAPIDAPI_KEY": None,
            "COPERNICUSMARINE_SERVICE_USERNAME": None,
            "COPERNICUSMARINE_SERVICE_PASSWORD": None,
            "LIBDC_PATH": os.environ.get("THERMOCLINE_LIBDC") or None,
        }
    )
    yield app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def runner(app):
    return app.test_cli_runner()


@pytest.fixture
def conn(app):
    c = connect(app.config["DATABASE"])
    yield c
    c.close()


@pytest.fixture
def make_site(conn):
    def _make(name="Test Reef", lat=25.0, lon=-80.3, **kw):
        cols = {"name": name, "lat": lat, "lon": lon, **kw}
        cur = conn.execute(
            f"INSERT INTO site ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            tuple(cols.values()),
        )
        conn.commit()
        return cur.lastrowid

    return _make


@pytest.fixture
def make_dive(conn):
    counter = {"n": 0}

    def _make(**kw):
        counter["n"] += 1
        cols = {
            "fingerprint": f"test:{counter['n']:08x}",
            "start_local": f"2025-06-{counter['n']:02d}T10:00:00",
            "dive_number": counter["n"],
            "duration_s": 2400,
            "max_depth_m": 18.0,
            **kw,
        }
        cur = conn.execute(
            f"INSERT INTO dive ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            tuple(cols.values()),
        )
        conn.commit()
        return cur.lastrowid

    return _make

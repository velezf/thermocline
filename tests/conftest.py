import os
from pathlib import Path

import pytest

from thermocline import create_app
from thermocline.db import connect, get_db

REPO_ROOT = Path(__file__).resolve().parents[1]


def signed_in(app, user_id: int = 1, name: str = "Test diver"):
    """Give ``app`` an account and sign its test client in as it (ADR 0058's local account)."""
    with app.app_context():
        get_db().execute("INSERT INTO user (id, name) VALUES (?, ?)", (user_id, name))
        get_db().commit()
    app.config["LOCAL_ACCOUNT"] = user_id
    return app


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
            # Signed in as account 1 (ADR 0058: the test client's requests come from 127.0.0.1).
            "LOCAL_ACCOUNT": 1,
            # Where the app is served, for passkeys (ADR 0056); tests/softauthn.py answers it.
            "ORIGIN": "http://localhost:8787",
        }
    )
    yield signed_in(app)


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
    def _make(name="Test Reef", lat=25.0, lon=-80.3, wishlist=None, notes=None, **kw):
        """A site added by account 1; ``wishlist`` and ``notes`` become its note (ADR 0055)."""
        cols = {"name": name, "lat": lat, "lon": lon, "created_by": 1, **kw}
        cur = conn.execute(
            f"INSERT INTO site ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            tuple(cols.values()),
        )
        if wishlist or notes:
            conn.execute(
                "INSERT INTO site_note (user_id, site_id, wishlist, notes) VALUES (1, ?, ?, ?)",
                (cur.lastrowid, int(bool(wishlist)), notes or ""),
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
            "user_id": 1,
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

"""The Data page and the backup download (thermocline.backup, docs/api.md "Backups", ADR 0034)."""

import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from thermocline.backup import core

NOON = datetime(2026, 11, 30, 12, 0, 0)
DOWNLOAD = "/data/thermocline.sqlite3"


def page(client, url, status=200):
    r = client.get(url)
    assert r.status_code == status, url
    return r.get_data(as_text=True)


def table_counts(path):
    with closing(sqlite3.connect(path)) as c:
        tables = [
            r[0]
            for r in c.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        return {t: c.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}


def test_download_is_a_verified_copy_of_the_whole_log(app, client, make_site, make_dive, tmp_path):
    site = make_site(name="Molasses Reef", area="Key Largo", country="United States")
    dive = make_dive(site_id=site, title="Navigation adventure dive", tags="navigation, issue")
    make_dive()
    r = client.get(DOWNLOAD)
    assert r.status_code == 200
    assert r.mimetype == "application/vnd.sqlite3"
    assert re.fullmatch(
        r'attachment; filename="?thermocline-\d{8}-\d{6}-export\.sqlite3"?',
        r.headers["Content-Disposition"],
    )
    assert "no-store" in r.headers["Cache-Control"]
    out = tmp_path / "downloaded.sqlite3"
    out.write_bytes(r.data)
    with closing(sqlite3.connect(out)) as c:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c.execute("SELECT title, tags FROM dive WHERE id = ?", (dive,)).fetchone() == (
            "Navigation adventure dive",
            "navigation, issue",
        )
        assert c.execute("SELECT area FROM site WHERE id = ?", (site,)).fetchone()[0] == "Key Largo"
    assert table_counts(out) == table_counts(app.config["DATABASE"])


def test_download_carries_an_edit_made_just_before(client, make_dive):
    dive = make_dive()
    assert client.patch(f"/api/dives/{dive}", json={"title": "Night dive"}).status_code == 200
    r = client.get(DOWNLOAD)
    assert r.status_code == 200
    with tempfile.NamedTemporaryFile(suffix=".sqlite3") as f:
        f.write(r.data)
        f.flush()
        with closing(sqlite3.connect(f.name)) as c:
            assert c.execute("SELECT title FROM dive").fetchone()[0] == "Night dive"


def test_download_leaves_no_file_behind(app, client, make_dive, tmp_path, monkeypatch):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    make_dive()
    assert client.get(DOWNLOAD).status_code == 200
    assert list(scratch.iterdir()) == []
    # not a local backup either: it must not push an older backup out of the rotation
    assert not Path(app.config["BACKUP_DIR"]).exists() or not any(
        Path(app.config["BACKUP_DIR"]).iterdir()
    )


def test_download_that_fails_verification_sends_no_file(client, make_dive, monkeypatch):
    make_dive()
    real = core._row_counts
    calls = []

    def lying(conn):
        calls.append(1)
        found = real(conn)
        return found if len(calls) == 1 else {**found, "dive": found["dive"] + 1}

    monkeypatch.setattr(core, "_row_counts", lying)
    r = client.get(DOWNLOAD)
    assert r.status_code == 500
    assert "Content-Disposition" not in r.headers
    assert "row counts" in r.get_data(as_text=True)


@pytest.fixture
def as_admin(conn):
    """The whole-database backups and where they live are shown to admins only (ADR 0055)."""
    conn.execute("UPDATE user SET is_admin = 1 WHERE id = 1")
    conn.commit()


def test_data_page_offers_the_backup_and_the_subsurface_export(app, client, make_dive, as_admin):
    make_dive()
    make_dive()
    body = page(client, "/data")
    assert f'href="{DOWNLOAD}"' in body
    assert 'href="/export/subsurface.ssrf"' in body
    assert "2 dives" in body
    assert app.config["DATABASE"] in body  # where to copy a backup back to


def test_data_page_lists_local_backups_newest_first(app, client, make_dive, as_admin):
    make_dive()
    db, dest = app.config["DATABASE"], app.config["BACKUP_DIR"]
    core.make_backup(db, dest, label="auto", keep=14, now=NOON)
    core.make_backup(db, dest, label="pre-import", keep=14, now=NOON + timedelta(hours=2))
    body = page(client, "/data")
    rows = re.findall(r'<tr class="backup-row".*?</tr>', body, re.DOTALL)
    assert len(rows) == 2
    assert "30 Nov 2026" in rows[0] and "14:00" in rows[0] and "Before an import" in rows[0]
    assert "12:00" in rows[1] and "Daily" in rows[1]
    assert dest in body


def test_data_page_with_no_backups_yet(client, as_admin):
    body = page(client, "/data")
    assert "No backups yet" in body
    assert 'class="backup-row"' not in body


def test_data_page_is_the_current_logbook_tab(client):
    assert re.search(r'<a href="/data"[^>]*aria-current="page"', page(client, "/data"))


def test_data_page_counts_a_combined_dive_once(client, make_site, make_dive):
    # Frank, 2026-12-02: "count combos once" (ADR 0051): three logs, two of them one dive.
    reef = make_site(name="Reef", lat=19.3, lon=-81.4)
    first = make_dive(site_id=reef, start_local="2025-03-01T09:00:00", duration_s=1800)
    second = make_dive(site_id=reef, start_local="2025-03-01T09:33:00", duration_s=1200)
    make_dive(site_id=reef, start_local="2025-03-01T14:00:00", duration_s=2400)
    assert client.post("/api/combinations", json={"dive_ids": [first, second]}).status_code == 201

    page = client.get("/data").get_data(as_text=True)
    assert "2 dives ·" in page

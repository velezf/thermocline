"""The Data tab's download is "my data" (ADR 0055): the account's own rows and the sites its
dives use, never a copy of the shared database. Whole-database backups are the operator's.
"""

from __future__ import annotations

import sqlite3

import pytest

SECRET = "A-ONLY-7f3c"  # written into A's rows; must not appear anywhere in B's file


@pytest.fixture
def two_logs(app, conn):
    """Account 1 (the signed-in test diver, B here) and account 2 (A), each with a log."""
    conn.execute("INSERT INTO user (id, name) VALUES (2, ?)", (f"{SECRET} account",))
    conn.executescript(
        f"""
        INSERT INTO site (id, name, lat, lon) VALUES (1, 'Mine', 12.0, -68.0),
                                                     (2, '{SECRET} spot', 13.0, -69.0),
                                                     (3, 'Nobody dived here', 14.0, -70.0);
        INSERT INTO trip (id, user_id, name, journal) VALUES (1, 1, 'B trip', ''),
                                                            (2, 2, '{SECRET} trip', '{SECRET}');
        INSERT INTO dive (id, user_id, fingerprint, start_local, site_id, trip_id, journal)
            VALUES (1, 1, 'b:1', '2025-06-01T10:00', 1, 1, 'mine'),
                   (2, 2, 'a:1', '2025-06-02T10:00', 2, 2, '{SECRET} journal');
        INSERT INTO sample (dive_id, user_id, t_s, depth_m) VALUES (1, 1, 0, 1.0), (2, 2, 0, 2.0);
        INSERT INTO raw_log (dive_id, user_id, format, data) VALUES (2, 2, 'x', X'00');
        INSERT INTO conditions_snapshot (dive_id, user_id, sources_json)
            VALUES (2, 2, '{{"{SECRET}": 1}}');
        INSERT INTO course (id, user_id, name) VALUES (1, 2, '{SECRET} course');
        INSERT INTO setting (user_id, key, value) VALUES (2, 'units', '{SECRET}');
        """
    )
    conn.commit()


def download(client, tmp_path):
    r = client.get("/data/thermocline.sqlite3")
    assert r.status_code == 200, r.data[:200]
    path = tmp_path / "mine.sqlite3"
    path.write_bytes(r.data)
    return path, r.data


def test_my_data_holds_only_my_rows(client, two_logs, tmp_path):
    path, _ = download(client, tmp_path)
    copy = sqlite3.connect(path)
    assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert copy.execute("SELECT id FROM user").fetchall() == [(1,)]
    assert copy.execute("SELECT id, user_id FROM dive").fetchall() == [(1, 1)]
    assert copy.execute("SELECT name FROM trip").fetchall() == [("B trip",)]
    assert copy.execute("SELECT dive_id FROM sample").fetchall() == [(1,)]
    for table in ("raw_log", "conditions_snapshot", "course", "setting"):
        assert copy.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table


def test_my_data_keeps_only_the_sites_my_dives_use(client, two_logs, tmp_path):
    path, _ = download(client, tmp_path)
    copy = sqlite3.connect(path)
    assert copy.execute("SELECT name FROM site").fetchall() == [("Mine",)]


def test_nothing_of_anyone_else_is_left_in_the_file(client, two_logs, tmp_path):
    """Deleted rows can linger in a SQLite file's free pages; the copy is rebuilt (VACUUM)."""
    _, data = download(client, tmp_path)
    assert SECRET.encode() not in data


def test_the_data_page_counts_only_my_log(client, two_logs):
    page = client.get("/data").get_data(as_text=True)
    assert "1 dive ·" in page and "1 trip ·" in page and "0 courses" in page


def test_only_an_admin_sees_the_servers_backups_and_paths(app, client, conn, two_logs):
    page = client.get("/data").get_data(as_text=True)
    assert app.config["BACKUP_DIR"] not in page and app.config["DATABASE"] not in page
    conn.execute("UPDATE user SET is_admin = 1 WHERE id = 1")
    conn.commit()
    page = client.get("/data").get_data(as_text=True)
    assert app.config["BACKUP_DIR"] in page and app.config["DATABASE"] in page


def test_my_data_carries_no_sign_in_records_but_my_own_passkeys(client, conn, two_logs, tmp_path):
    """Sessions, links, challenges and the audit log are the server's (ADR 0056)."""
    conn.executescript(
        """
        INSERT INTO passkey (id, user_id, credential_id, public_key, name)
            VALUES (1, 1, X'01', X'02', 'mine'), (2, 2, X'03', X'04', 'theirs');
        INSERT INTO session (token_hash, user_id, passkey_id, expires_at)
            VALUES ('h1', 1, 1, '2999-01-01'), ('h2', 2, 2, '2999-01-01');
        INSERT INTO invite (token_hash, kind, email, expires_at)
            VALUES ('t1', 'invite', 'friend@example.com', '2999-01-01');
        INSERT INTO auth_challenge (id, challenge, purpose, expires_at)
            VALUES ('c1', X'05', 'signin', '2999-01-01');
        INSERT INTO auth_event (kind, user_id, ip) VALUES ('signin', 2, '203.0.113.9');
        """
    )
    conn.commit()
    path, data = download(client, tmp_path)
    copy = sqlite3.connect(path)
    assert copy.execute("SELECT name FROM passkey").fetchall() == [("mine",)]
    for table in ("session", "invite", "auth_challenge", "auth_event"):
        assert copy.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table
    assert b"friend@example.com" not in data and b"203.0.113.9" not in data

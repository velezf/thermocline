"""Who is signed in (ADR 0055 "private by default", ADR 0058 the local account until passkeys).

The test client's requests come from 127.0.0.1, so the local account applies unless a test
changes the address, adds a proxy header, or switches the setting off.
"""

from __future__ import annotations

import pytest
from flask import g

from thermocline import create_app
from thermocline.auth import PUBLIC_ENDPOINTS, cli_owner, current_owner
from thermocline.db import get_db

PRIVATE_API = "/api/settings"
PRIVATE_PAGE = "/logbook"


def test_the_local_account_is_signed_in_on_this_machine(client):
    assert client.get(PRIVATE_API).status_code == 200
    assert client.get(PRIVATE_PAGE).status_code == 200


def test_current_owner_is_the_signed_in_account(app, client):
    with app.test_request_context("/", environ_base={"REMOTE_ADDR": "127.0.0.1"}):
        app.preprocess_request()
        assert current_owner() == 1 == g.account["id"]


def test_without_the_setting_nobody_is_signed_in(app, client):
    app.config["LOCAL_ACCOUNT"] = None
    r = client.get(PRIVATE_API)
    assert r.status_code == 401 and r.is_json and "error" in r.get_json()
    page = client.get(PRIVATE_PAGE)  # a page goes to sign-in and comes back (ADR 0056)
    assert page.status_code == 302 and page.headers["Location"].startswith("/signin?next=")
    form_post = client.post("/import")
    assert form_post.status_code == 401 and not form_post.is_json


@pytest.mark.parametrize("addr", ["10.0.0.5", "172.18.0.3", "192.168.1.20", "2001:db8::1"])
def test_a_request_from_another_machine_is_not_the_local_account(client, addr):
    assert client.get(PRIVATE_API, environ_base={"REMOTE_ADDR": addr}).status_code == 401


@pytest.mark.parametrize(
    "header", ["X-Forwarded-For", "X-Forwarded-Host", "Forwarded", "X-Real-IP"]
)
def test_a_request_through_a_proxy_is_not_the_local_account(client, header):
    """Caddy, on the same machine, adds X-Forwarded-For to every request it passes on."""
    assert client.get(PRIVATE_API, headers={header: "203.0.113.9"}).status_code == 401


def test_a_missing_account_is_nobody(app, client):
    app.config["LOCAL_ACCOUNT"] = 99
    assert client.get(PRIVATE_API).status_code == 401


def test_a_disabled_account_is_nobody(app, client, conn):
    conn.execute("UPDATE user SET disabled_at = '2026-12-04T00:00:00Z' WHERE id = 1")
    conn.commit()
    assert client.get(PRIVATE_API).status_code == 401


def test_the_public_allowlist_needs_nobody(app, client):
    app.config["LOCAL_ACCOUNT"] = None
    signing_in = {
        "auth.signin_options",
        "auth.signin_verify",
        "auth.link_options",
        "auth.link_verify",
    }
    pages = {"auth.signin_page", "auth.invite_page", "auth.recover_page"}
    front_page = {"web.welcome_page"}  # ADR 0062
    assert PUBLIC_ENDPOINTS == {"static", "healthz", "favicon"} | signing_in | pages | front_page
    assert client.get("/welcome").status_code == 200
    assert client.get("/healthz").status_code == 200
    assert client.get("/favicon.ico").status_code == 200
    assert client.get("/static/icons/thermocline.svg").status_code == 200


def test_an_unknown_path_reveals_nothing_to_nobody(app, client):
    app.config["LOCAL_ACCOUNT"] = None
    assert client.get("/api/no-such-thing").status_code == 401


def test_the_setting_comes_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("THERMOCLINE_LOCAL_ACCOUNT", "7")
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3")})
    assert app.config["LOCAL_ACCOUNT"] == 7


def test_a_malformed_setting_stops_the_app(tmp_path, monkeypatch):
    monkeypatch.setenv("THERMOCLINE_LOCAL_ACCOUNT", "frank")
    with pytest.raises(ValueError, match="THERMOCLINE_LOCAL_ACCOUNT"):
        create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite3")})


# ---------------------------------------------------------------- flask users


def test_users_create_list_and_rename(runner, app):
    out = runner.invoke(args=["users", "create", "Sam", "--admin"])
    assert out.exit_code == 0, out.output
    assert "account 2" in out.output
    assert runner.invoke(args=["users", "rename", "2", "Samantha"]).exit_code == 0
    listing = runner.invoke(args=["users", "list"]).output
    assert "Samantha" in listing and "admin" in listing
    with app.app_context():
        row = get_db().execute("SELECT name, is_admin FROM user WHERE id = 2").fetchone()
    assert tuple(row) == ("Samantha", 1)


def test_users_rename_of_a_missing_account_fails(runner):
    out = runner.invoke(args=["users", "rename", "42", "Nobody"])
    assert out.exit_code != 0 and "42" in out.output


# ---------------------------------------------------------------- whose data a command uses


def test_a_command_uses_the_named_account(app, conn):
    conn.execute("INSERT INTO user (id, name) VALUES (2, 'B')")
    conn.commit()
    with app.app_context():
        assert cli_owner(2) == 2


def test_a_command_defaults_to_the_local_account_then_the_only_one(app, conn):
    with app.app_context():
        assert cli_owner(None) == 1  # LOCAL_ACCOUNT
        app.config["LOCAL_ACCOUNT"] = None
        assert cli_owner(None) == 1  # the only account
        conn.execute("INSERT INTO user (id, name) VALUES (2, 'B')")
        conn.commit()
        with pytest.raises(Exception, match="--user"):
            cli_owner(None)


def test_a_command_refuses_a_missing_or_disabled_account(app, conn):
    conn.execute("INSERT INTO user (id, name, disabled_at) VALUES (2, 'B', 'x')")
    conn.commit()
    with app.app_context():
        for bad in (2, 42):
            with pytest.raises(Exception, match=str(bad)):
                cli_owner(bad)

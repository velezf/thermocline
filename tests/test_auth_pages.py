"""The sign-in pages (ADR 0056): sign in, open an invitation or a recovery link, your account.

The ceremonies themselves run in the browser (static/js/auth/, tests/js/auth/) against the
JSON routes that tests/test_passkeys.py drives with a software passkey.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from thermocline.auth import PUBLIC_ENDPOINTS


@pytest.fixture
def signed_out(app):
    app.config["LOCAL_ACCOUNT"] = None
    return app


def test_the_pages_are_public(signed_out, client):
    assert {"auth.signin_page", "auth.invite_page", "auth.recover_page"} <= PUBLIC_ENDPOINTS
    for path in ("/signin", "/invite", "/recover"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert r.headers["Cache-Control"] == "no-store"
        assert 'src="/static/js/auth/pages.js"' in r.get_data(as_text=True)


def test_a_signed_out_page_request_goes_to_sign_in_and_comes_back(signed_out, client):
    r = client.get("/logbook?trip=3")
    assert r.status_code == 302
    target = urlsplit(r.headers["Location"])
    assert target.path == "/signin"
    assert parse_qs(target.query) == {"next": ["/logbook?trip=3"]}


def test_signed_out_api_and_form_posts_still_answer_401(signed_out, client):
    assert client.get("/api/dives").status_code == 401
    assert client.post("/import").status_code == 401


def test_the_sign_in_page_asks_for_nothing_but_a_passkey(signed_out, client):
    page = client.get("/signin").get_data(as_text=True)
    assert 'id="signin-button"' in page and "Sign in with a passkey" in page
    assert "<input" not in page  # no username, no password
    assert 'id="firefox-windows"' in page  # Edge or Chrome suggested there (ADR 0056)


def test_signed_in_the_sign_in_page_goes_home(client):
    r = client.get("/signin")
    assert r.status_code == 302 and urlsplit(r.headers["Location"]).path == "/"


def test_the_invitation_page_asks_for_a_name(signed_out, client):
    page = client.get("/invite").get_data(as_text=True)
    assert 'id="link-form"' in page and 'name="name"' in page and 'data-kind="invite"' in page


def test_the_recovery_page_asks_for_no_name(signed_out, client):
    page = client.get("/recover").get_data(as_text=True)
    assert 'id="link-form"' in page and 'name="name"' not in page and 'data-kind="recovery"' in page


def test_the_account_page_lists_my_passkeys(app, client, conn):
    conn.execute(
        "INSERT INTO passkey (user_id, credential_id, public_key, name, backed_up) "
        "VALUES (1, X'01', X'02', 'MacBook', 1)"
    )
    conn.commit()
    r = client.get("/account")
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
    page = r.get_data(as_text=True)
    assert "Test diver" in page and "MacBook" in page
    assert 'id="add-passkey"' in page and 'id="signout"' in page


def test_the_account_page_needs_an_account(signed_out, client):
    r = client.get("/account")
    assert r.status_code == 302 and urlsplit(r.headers["Location"]).path == "/signin"


def test_the_top_bar_names_the_account(client):
    page = client.get("/logbook").get_data(as_text=True)
    assert '<a class="account" href="/account">Test diver</a>' in page


def test_the_top_bar_names_nobody_when_signed_out(signed_out, client):
    page = client.get("/signin").get_data(as_text=True)
    assert 'class="account"' not in page

"""Passkeys, by invitation (ADR 0056), driven by a software passkey through the real
verification code. Nobody is signed in through the local account here (ADR 0058): every
request gets its account from a session cookie, or none.
"""

from __future__ import annotations

import hashlib
import re

import pytest
from softauthn import ORIGIN, RP_ID, SoftPasskey, b64url, unb64url

from thermocline.db import get_db


@pytest.fixture
def app(app):
    app.config["LOCAL_ACCOUNT"] = None  # sessions only
    return app


def db(app):
    with app.app_context():
        return get_db()


def rows(app, sql, *params):
    with app.app_context():
        return [tuple(r) for r in get_db().execute(sql, params).fetchall()]


def link(runner, *args) -> str:
    """Run ``flask users invite|recover ...`` and return the token after the link's ``#``."""
    out = runner.invoke(args=["users", *args])
    assert out.exit_code == 0, out.output
    match = re.search(r"(https?://\S+/(?:invite|recover))#(\S+)", out.output)
    assert match, out.output
    return match.group(2)


def join(client, token, passkey, name="Sam", **verify_kw):
    """Open an invite: name the account, register the passkey. Returns the verify response."""
    opts = client.post("/api/auth/link/options", json={"token": token, "name": name})
    assert opts.status_code == 200, opts.get_json()
    body = opts.get_json()
    credential = passkey.register(body["options"], **verify_kw)
    return client.post(
        "/api/auth/link/verify",
        json={"token": token, "challenge_id": body["challenge_id"], "credential": credential},
    )


def sign_in(client, passkey, **kw):
    opts = client.post("/api/auth/signin/options").get_json()
    credential = passkey.sign_in(opts["options"], **kw)
    return client.post(
        "/api/auth/signin/verify",
        json={"challenge_id": opts["challenge_id"], "credential": credential},
    )


def events(app) -> list[str]:
    return [r[0] for r in rows(app, "SELECT kind FROM auth_event ORDER BY id")]


@pytest.fixture
def member(app, client, runner):
    """Sam, who joined by invite with one passkey; ``client`` holds Sam's session."""
    passkey = SoftPasskey()
    r = join(client, link(runner, "invite", "sam@example.com"), passkey)
    assert r.status_code == 201, r.get_json()
    return passkey


# ---------------------------------------------------------------- invitations


def test_an_invite_link_keeps_its_token_out_of_the_url_path_and_the_database(app, runner):
    out = runner.invoke(args=["users", "invite", "sam@example.com"])
    assert f"{ORIGIN}/invite#" in out.output and "7 days" in out.output
    token = re.search(r"/invite#(\S+)", out.output).group(1)
    assert len(unb64url(token)) == 32  # 256 random bits
    stored = rows(app, "SELECT token_hash, kind, email, used_at FROM invite")
    assert stored == [
        (hashlib.sha256(token.encode()).hexdigest(), "invite", "sam@example.com", None)
    ]
    assert events(app) == ["invite_created"]


def test_joining_makes_an_account_a_passkey_and_a_session(app, client, runner):
    token = link(runner, "invite", "sam@example.com")
    opts = client.post("/api/auth/link/options", json={"token": token, "name": "Sam"}).get_json()
    o = opts["options"]
    assert o["rp"]["id"] == RP_ID and o["user"]["name"] == "Sam"
    assert o["authenticatorSelection"]["residentKey"] == "required"
    assert o["authenticatorSelection"]["userVerification"] == "required"
    passkey = SoftPasskey()
    r = client.post(
        "/api/auth/link/verify",
        json={
            "token": token,
            "challenge_id": opts["challenge_id"],
            "credential": passkey.register(o),
        },
    )
    assert r.status_code == 201, r.get_json()
    me = client.get("/api/account").get_json()
    assert me["name"] == "Sam" and me["is_admin"] is False and len(me["passkeys"]) == 1
    assert rows(app, "SELECT name, is_admin FROM user WHERE id = ?", me["id"]) == [("Sam", 0)]
    (used,) = rows(app, "SELECT used_at IS NOT NULL, user_id FROM invite")
    assert used == (1, me["id"])
    assert events(app) == ["invite_created", "invite_used", "passkey_added", "signin"]


def test_an_invite_works_once(app, client, runner, member):
    token = link(runner, "invite", "other@example.com")
    assert join(client, token, SoftPasskey(), name="Other").status_code == 201
    again = client.post("/api/auth/link/options", json={"token": token, "name": "Again"})
    assert again.status_code == 404


def test_an_expired_or_made_up_link_is_refused_alike(app, client, runner):
    token = link(runner, "invite", "late@example.com")
    with app.app_context():
        get_db().execute("UPDATE invite SET expires_at = '2000-01-01T00:00:00Z'")
        get_db().commit()
    late = client.post("/api/auth/link/options", json={"token": token, "name": "Late"})
    made_up = client.post("/api/auth/link/options", json={"token": "x" * 43, "name": "Nobody"})
    assert late.status_code == made_up.status_code == 404
    assert late.get_json() == made_up.get_json()


def test_joining_needs_a_name(client, runner):
    token = link(runner, "invite", "sam@example.com")
    for name in ("", "   ", "x" * 61):
        r = client.post("/api/auth/link/options", json={"token": token, "name": name})
        assert r.status_code == 400, name


# ---------------------------------------------------------------- what the server refuses


@pytest.mark.parametrize(
    "spoof",
    [
        {"origin": "https://evil.example"},
        {"rp_id": "evil.example"},
        {"uv": False},  # no Face ID, Touch ID or PIN
        {"challenge": "AAAAAAAAAAAAAAAAAAAAAA"},
    ],
)
def test_a_registration_that_does_not_check_out_makes_nothing(app, client, runner, spoof):
    r = join(client, link(runner, "invite", "sam@example.com"), SoftPasskey(), **spoof)
    assert r.status_code == 400, r.get_json()
    assert rows(app, "SELECT count(*) FROM user WHERE name = 'Sam'") == [(0,)]
    assert rows(app, "SELECT count(*) FROM passkey") == [(0,)]
    assert client.get("/api/account").status_code == 401


def test_a_link_and_its_challenge_are_used_once(app, client, runner):
    token = link(runner, "invite", "sam@example.com")
    opts = client.post("/api/auth/link/options", json={"token": token, "name": "Sam"}).get_json()
    credential = SoftPasskey().register(opts["options"])
    body = {"token": token, "challenge_id": opts["challenge_id"], "credential": credential}
    assert client.post("/api/auth/link/verify", json=body).status_code == 201
    assert client.post("/api/auth/link/verify", json=body).status_code == 404  # the link is spent


def test_a_registration_challenge_is_used_once(app, client, member):
    opts = client.post("/api/account/passkeys/options").get_json()
    body = {
        "challenge_id": opts["challenge_id"],
        "credential": SoftPasskey().register(opts["options"]),
    }
    assert client.post("/api/account/passkeys/verify", json=body).status_code == 201
    body["credential"] = SoftPasskey().register(opts["options"])
    assert client.post("/api/account/passkeys/verify", json=body).status_code == 400


def test_a_challenge_expires_after_five_minutes(app, client, runner):
    token = link(runner, "invite", "sam@example.com")
    opts = client.post("/api/auth/link/options", json={"token": token, "name": "Sam"}).get_json()
    with app.app_context():
        get_db().execute("UPDATE auth_challenge SET expires_at = '2000-01-01T00:00:00Z'")
        get_db().commit()
    body = {
        "token": token,
        "challenge_id": opts["challenge_id"],
        "credential": SoftPasskey().register(opts["options"]),
    }
    assert client.post("/api/auth/link/verify", json=body).status_code == 400


def test_a_sign_in_challenge_cannot_register(client, runner):
    token = link(runner, "invite", "sam@example.com")
    signin = client.post("/api/auth/signin/options").get_json()
    opts = client.post("/api/auth/link/options", json={"token": token, "name": "Sam"}).get_json()
    body = {
        "token": token,
        "challenge_id": signin["challenge_id"],
        "credential": SoftPasskey().register(
            opts["options"], challenge=signin["options"]["challenge"]
        ),
    }
    assert client.post("/api/auth/link/verify", json=body).status_code == 400


# ---------------------------------------------------------------- signing in


def test_a_passkey_signs_in_without_a_username(app, client, member):
    client.post("/api/auth/signout")
    assert client.get("/api/account").status_code == 401
    opts = client.post("/api/auth/signin/options").get_json()["options"]
    assert opts["allowCredentials"] == [] and opts["userVerification"] == "required"
    assert opts["rpId"] == RP_ID
    r = sign_in(client, member)
    assert r.status_code == 200, r.get_json()
    assert client.get("/api/account").get_json()["name"] == "Sam"
    (count, used) = rows(app, "SELECT sign_count, last_used_at IS NOT NULL FROM passkey")[0]
    assert (count, used) == (member.sign_count, 1)
    assert events(app)[-1] == "signin"


@pytest.mark.parametrize(
    "spoof", [{"origin": "https://evil.example"}, {"rp_id": "evil.example"}, {"uv": False}]
)
def test_a_sign_in_that_does_not_check_out_is_refused(app, client, member, spoof):
    client.post("/api/auth/signout")
    r = sign_in(client, member, **spoof)
    assert r.status_code == 401
    assert client.get("/api/account").status_code == 401
    assert events(app)[-1] == "signin_failed"


def test_an_unknown_passkey_is_refused(app, client, member):
    client.post("/api/auth/signout")
    stranger = SoftPasskey()
    stranger.user_handle = member.user_handle
    assert sign_in(client, stranger).status_code == 401
    assert events(app)[-1] == "signin_failed"


def test_a_sign_in_challenge_is_used_once(client, member):
    client.post("/api/auth/signout")
    opts = client.post("/api/auth/signin/options").get_json()
    body = {"challenge_id": opts["challenge_id"], "credential": member.sign_in(opts["options"])}
    assert client.post("/api/auth/signin/verify", json=body).status_code == 200
    client.post("/api/auth/signout")
    body["credential"] = member.sign_in(opts["options"])
    assert client.post("/api/auth/signin/verify", json=body).status_code == 401


def test_a_disabled_account_cannot_sign_in_and_its_sessions_end(app, client, runner, member):
    sam = client.get("/api/account").get_json()["id"]
    assert runner.invoke(args=["users", "disable", str(sam)]).exit_code == 0
    assert client.get("/api/account").status_code == 401  # the session ended
    assert sign_in(client, member).status_code == 401
    assert runner.invoke(args=["users", "enable", str(sam)]).exit_code == 0
    assert sign_in(client, member).status_code == 200
    assert {"account_disabled", "account_enabled"} <= set(events(app))


# ---------------------------------------------------------------- sessions


def _session_cookie(response) -> str:
    (cookie,) = [
        c for c in response.headers.getlist("Set-Cookie") if "session" in c.lower() or "__Host" in c
    ]
    return cookie


def test_the_session_cookie_is_httponly_and_lax_and_only_its_hash_is_stored(app, client, runner):
    r = join(client, link(runner, "invite", "sam@example.com"), SoftPasskey())
    cookie = _session_cookie(r)
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Path=/" in cookie
    token = cookie.split(";", 1)[0].split("=", 1)[1]
    (stored,) = rows(app, "SELECT token_hash FROM session")
    assert stored == (hashlib.sha256(token.encode()).hexdigest(),)


def test_over_https_the_cookie_is_a_secure_host_cookie(app, runner):
    app.config["ORIGIN"] = "https://thermocline.blue"
    https = app.test_client()
    passkey = SoftPasskey(origin="https://thermocline.blue", rp_id="thermocline.blue")
    token = link(runner, "invite", "sam@example.com")
    opts = https.post(
        "/api/auth/link/options",
        json={"token": token, "name": "Sam"},
        base_url="https://thermocline.blue",
    ).get_json()
    assert opts["options"]["rp"]["id"] == "thermocline.blue"
    r = https.post(
        "/api/auth/link/verify",
        json={
            "token": token,
            "challenge_id": opts["challenge_id"],
            "credential": passkey.register(opts["options"]),
        },
        base_url="https://thermocline.blue",
    )
    assert r.status_code == 201, r.get_json()
    cookie = _session_cookie(r)
    assert (
        cookie.startswith("__Host-thermocline=") and "Secure" in cookie and "Domain" not in cookie
    )


def test_a_session_lasts_thirty_days(app, client, member):
    (days,) = rows(app, "SELECT julianday(expires_at) - julianday(created_at) FROM session")[0]
    assert round(days) == 30
    with app.app_context():
        get_db().execute("UPDATE session SET expires_at = '2000-01-01T00:00:00Z'")
        get_db().commit()
    assert client.get("/api/account").status_code == 401


def test_signing_out_ends_the_session(app, client, member):
    r = client.post("/api/auth/signout")
    assert r.status_code == 204
    assert rows(app, "SELECT count(*) FROM session") == [(0,)]
    assert client.get("/api/account").status_code == 401
    assert events(app)[-1] == "signout"


def test_each_sign_in_starts_a_fresh_session(app, client, member):
    first = rows(app, "SELECT token_hash FROM session")
    assert sign_in(client, member).status_code == 200
    second = rows(app, "SELECT token_hash FROM session")
    assert len(second) == 2 and first[0] in second


# ---------------------------------------------------------------- your passkeys


def _add_passkey(client, passkey, name="Phone"):
    opts = client.post("/api/account/passkeys/options").get_json()
    return opts, client.post(
        "/api/account/passkeys/verify",
        json={
            "challenge_id": opts["challenge_id"],
            "credential": passkey.register(opts["options"]),
            "name": name,
        },
    )


def test_adding_a_second_passkey(app, client, member):
    phone = SoftPasskey(synced=True)
    opts, r = _add_passkey(client, phone)
    assert [c["id"] for c in opts["options"]["excludeCredentials"]] == [
        b64url(member.credential_id)
    ]
    assert (
        r.status_code == 201
        and r.get_json()["name"] == "Phone"
        and r.get_json()["backed_up"] is True
    )
    names = [p["name"] for p in client.get("/api/account").get_json()["passkeys"]]
    assert len(names) == 2 and "Phone" in names
    other = app.test_client()
    assert sign_in(other, phone).status_code == 200


def test_renaming_a_passkey(client, member):
    (pk,) = client.get("/api/account").get_json()["passkeys"]
    r = client.patch(f"/api/account/passkeys/{pk['id']}", json={"name": "MacBook"})
    assert r.status_code == 200 and r.get_json()["name"] == "MacBook"
    assert client.patch(f"/api/account/passkeys/{pk['id']}", json={"name": " "}).status_code == 400


def test_the_last_passkey_stays(client, member):
    (pk,) = client.get("/api/account").get_json()["passkeys"]
    r = client.delete(f"/api/account/passkeys/{pk['id']}")
    assert r.status_code == 409 and "last" in r.get_json()["error"]


def test_removing_a_passkey_ends_the_sessions_it_started(app, client, member):
    phone = SoftPasskey()
    _add_passkey(client, phone)
    on_phone = app.test_client()
    assert sign_in(on_phone, phone).status_code == 200
    pk = next(p for p in client.get("/api/account").get_json()["passkeys"] if p["name"] == "Phone")
    assert client.delete(f"/api/account/passkeys/{pk['id']}").status_code == 204
    assert on_phone.get("/api/account").status_code == 401
    assert client.get("/api/account").status_code == 200  # started with the other passkey
    assert events(app)[-1] == "passkey_removed"
    assert sign_in(app.test_client(), phone).status_code == 401


# ---------------------------------------------------------------- recovery


def test_a_recovery_link_adds_a_passkey_to_the_account(app, client, runner, member):
    sam = client.get("/api/account").get_json()["id"]
    client.post("/api/auth/signout")
    token = link(runner, "recover", str(sam))
    opts = client.post("/api/auth/link/options", json={"token": token}).get_json()
    assert opts["kind"] == "recovery" and opts["options"]["user"]["name"] == "Sam"
    assert len(opts["options"]["excludeCredentials"]) == 1
    new = SoftPasskey()
    r = client.post(
        "/api/auth/link/verify",
        json={
            "token": token,
            "challenge_id": opts["challenge_id"],
            "credential": new.register(opts["options"]),
        },
    )
    assert r.status_code == 201, r.get_json()
    me = client.get("/api/account").get_json()
    assert me["id"] == sam and len(me["passkeys"]) == 2
    assert rows(app, "SELECT count(*) FROM user") == [(2,)]  # the test diver and Sam
    assert "recovery_used" in events(app)
    assert client.post("/api/auth/link/options", json={"token": token}).status_code == 404


def test_a_disabled_account_gets_no_recovery(app, client, runner, member):
    sam = client.get("/api/account").get_json()["id"]
    token = link(runner, "recover", str(sam))
    runner.invoke(args=["users", "disable", str(sam)])
    assert client.post("/api/auth/link/options", json={"token": token}).status_code == 404


def test_recovering_a_missing_account_fails(runner):
    out = runner.invoke(args=["users", "recover", "42"])
    assert out.exit_code != 0 and "42" in out.output


# ---------------------------------------------------------------- other sites, many tries


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ],
)
def test_a_state_change_from_another_site_is_refused(client, member, headers):
    assert client.post("/api/auth/signout", headers=headers).status_code == 403
    assert client.get("/api/account").status_code == 200  # still signed in
    assert client.post("/api/auth/signin/options", headers=headers).status_code == 403


def test_the_same_site_and_plain_reads_pass(client, member):
    assert client.get("/api/account", headers={"Origin": "https://evil.example"}).status_code == 200
    same = {"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"}
    assert client.post("/api/auth/signin/options", headers=same).status_code == 200


def test_sign_in_attempts_are_limited_per_address(app, client):
    app.config["AUTH_RATE_LIMIT"] = (3, 60)
    for _ in range(3):
        assert client.post("/api/auth/signin/options").status_code == 200
    r = client.post("/api/auth/signin/options")
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    other = client.post("/api/auth/signin/options", environ_base={"REMOTE_ADDR": "10.0.0.7"})
    assert other.status_code == 200


def test_behind_the_proxy_the_limit_follows_the_visitors_address(tmp_path):
    from conftest import signed_in

    from thermocline import create_app

    app = signed_in(
        create_app(
            {
                "TESTING": True,
                "DATABASE": str(tmp_path / "t.sqlite3"),
                "TRUST_PROXY": 1,
                "AUTH_RATE_LIMIT": (1, 60),
            }
        )
    )
    c = app.test_client()
    first = {"X-Forwarded-For": "198.51.100.1"}
    assert c.post("/api/auth/signin/options", headers=first).status_code == 200
    assert c.post("/api/auth/signin/options", headers=first).status_code == 429
    assert (
        c.post("/api/auth/signin/options", headers={"X-Forwarded-For": "198.51.100.2"}).status_code
        == 200
    )

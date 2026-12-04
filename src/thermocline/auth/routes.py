"""Sign-in, invitation and recovery links, sign-out, and your passkeys (docs/api.md "Accounts").

The sign-in and link routes are public (``PUBLIC_ENDPOINTS``) and rate-limited per address;
the rest need a signed-in account. Every write here is one transaction.
"""

from __future__ import annotations

import sqlite3

from flask import Blueprint, g, jsonify, make_response, redirect, render_template, request

from ..db import get_db
from . import audit, ceremonies, links, sessions
from .ceremonies import CeremonyFailed

bp = Blueprint("auth", __name__)

NAME_MAX = 60


class AuthError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@bp.errorhandler(AuthError)
def _auth_error(err: AuthError):
    return jsonify({"error": str(err)}), err.status


def _body() -> dict:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise AuthError("expected a JSON object")
    return body


def _name(value, what: str = "name") -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > NAME_MAX:
        raise AuthError(f"{what} must be 1 to {NAME_MAX} characters")
    return value.strip()


def _passkey_json(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "created_at": row["created_at"],
        "last_used_at": row["last_used_at"],
        "backed_up": bool(row["backed_up"]),
        "transports": [t for t in row["transports"].split(",") if t],
    }


def _signed_in(account_id: int, passkey_id: int, status: int = 200):
    """Start a session for the account (in the open transaction), commit, set the cookie."""
    db = get_db()
    token = sessions.start(db, account_id, passkey_id)
    audit.record(db, "signin", account_id)
    db.commit()
    name = db.execute("SELECT name FROM user WHERE id = ?", (account_id,)).fetchone()["name"]
    response = make_response(jsonify({"account": {"id": account_id, "name": name}}), status)
    sessions.set_cookie(response, token)
    return response


def _default_passkey_name(db: sqlite3.Connection, user_id: int) -> str:
    n = db.execute("SELECT count(*) FROM passkey WHERE user_id = ?", (user_id,)).fetchone()[0]
    return f"Passkey {n + 1}"


# ---------------------------------------------------------------- sign in


@bp.post("/api/auth/signin/options")
def signin_options():
    db = get_db()
    options = ceremonies.signin_options(db)
    db.commit()
    return jsonify(options)


@bp.post("/api/auth/signin/verify")
def signin_verify():
    body = _body()
    db = get_db()
    try:
        challenge = ceremonies.take_challenge(db, body.get("challenge_id"), "signin")
        passkey = ceremonies.verify_signin(db, challenge, body.get("credential"))
    except CeremonyFailed as exc:
        audit.record(db, "signin_failed", getattr(exc, "user_id", None), str(exc))
        db.commit()  # the challenge stays used, and the attempt stays recorded
        raise AuthError("sign-in failed; try again", 401) from None
    return _signed_in(passkey["user_id"], passkey["id"])


# ---------------------------------------------------------------- invitation and recovery links


def _link(db: sqlite3.Connection, token) -> sqlite3.Row:
    found = links.find_valid(db, token)
    if found is None:  # unknown, used, expired, or for a disabled account: all alike
        raise AuthError(
            "this link is not valid (it may be used or expired); ask for a new one", 404
        )
    return found


@bp.post("/api/auth/link/options")
def link_options():
    body = _body()
    db = get_db()
    invite = _link(db, body.get("token"))
    if invite["kind"] == "invite":
        name = _name(body.get("name"))
        options = ceremonies.registration_options(
            db,
            user_name=name,
            user_handle=ceremonies.generate_user_handle(),
            invite_id=invite["id"],
            name=name,
        )
    else:
        account = db.execute("SELECT * FROM user WHERE id = ?", (invite["user_id"],)).fetchone()
        name = account["name"]
        exclude = [
            r[0]
            for r in db.execute(
                "SELECT credential_id FROM passkey WHERE user_id = ?", (account["id"],)
            )
        ]
        options = ceremonies.registration_options(
            db,
            user_name=name,
            user_handle=ceremonies.user_handle_of(db, account["id"]),
            exclude=exclude,
            user_id=account["id"],
            invite_id=invite["id"],
        )
    db.commit()
    return jsonify({**options, "kind": invite["kind"], "name": name})


def _passkey_name(body: dict) -> str | None:
    """The name the request gives the new passkey, checked before anything is written."""
    value = body.get("name")
    return None if value is None else _name(value, "passkey name")


@bp.post("/api/auth/link/verify")
def link_verify():
    body = _body()
    db = get_db()
    invite = _link(db, body.get("token"))
    passkey_name = _passkey_name(body)
    try:
        challenge = ceremonies.take_challenge(db, body.get("challenge_id"), "register")
        if challenge["invite_id"] != invite["id"]:
            raise CeremonyFailed("the challenge is for another link")
        verified = ceremonies.verify_registration(challenge, body.get("credential"))
    except CeremonyFailed as exc:
        db.commit()
        raise AuthError(f"the passkey could not be registered: {exc}") from None
    if invite["kind"] == "invite":
        account_id = db.execute(
            "INSERT INTO user (name, webauthn_handle) VALUES (?, ?)",
            (challenge["name"], challenge["user_handle"]),
        ).lastrowid
        used = "invite_used"
    else:
        account_id = invite["user_id"]
        used = "recovery_used"
    links.mark_used(db, invite["id"], account_id)
    audit.record(db, used, account_id)
    passkey_id = _save(db, account_id, challenge, verified, body["credential"], passkey_name)
    return _signed_in(account_id, passkey_id, 201)


def _save(db, account_id: int, challenge, verified, credential: dict, name: str | None) -> int:
    name = name or _default_passkey_name(db, account_id)
    try:
        passkey_id = ceremonies.save_passkey(
            db, account_id, challenge["user_handle"], verified, credential, name
        )
    except sqlite3.IntegrityError:  # the credential is registered already
        db.rollback()
        db.execute("DELETE FROM auth_challenge WHERE id = ?", (challenge["id"],))
        db.commit()  # the challenge stays used
        raise AuthError("this passkey is already registered", 409) from None
    audit.record(db, "passkey_added", account_id, name)
    return passkey_id


# ---------------------------------------------------------------- sign out, and your account


@bp.post("/api/auth/signout")
def signout():
    db = get_db()
    hashed = g.get("session_hash")
    if hashed:
        sessions.end(db, hashed)
        audit.record(db, "signout", g.account["id"])
        db.commit()
    response = make_response("", 204)
    sessions.clear_cookie(response)
    return response


@bp.get("/api/account")
def account():
    me = g.account
    rows = get_db().execute(
        "SELECT * FROM passkey WHERE user_id = ? ORDER BY created_at, id", (me["id"],)
    )
    return jsonify(
        {
            "id": me["id"],
            "name": me["name"],
            "is_admin": bool(me["is_admin"]),
            "passkeys": [_passkey_json(r) for r in rows],
        }
    )


def _my_passkey(db: sqlite3.Connection, passkey_id: int) -> sqlite3.Row:
    row = db.execute(
        "SELECT * FROM passkey WHERE id = ? AND user_id = ?", (passkey_id, g.account["id"])
    ).fetchone()
    if row is None:
        raise AuthError("passkey not found", 404)
    return row


@bp.post("/api/account/passkeys/options")
def add_passkey_options():
    db = get_db()
    me = g.account
    exclude = [
        r[0] for r in db.execute("SELECT credential_id FROM passkey WHERE user_id = ?", (me["id"],))
    ]
    options = ceremonies.registration_options(
        db,
        user_name=me["name"],
        user_handle=ceremonies.user_handle_of(db, me["id"]),
        exclude=exclude,
        user_id=me["id"],
    )
    db.commit()
    return jsonify(options)


@bp.post("/api/account/passkeys/verify")
def add_passkey_verify():
    body = _body()
    db = get_db()
    passkey_name = _passkey_name(body)
    try:
        challenge = ceremonies.take_challenge(db, body.get("challenge_id"), "register")
        if challenge["user_id"] != g.account["id"] or challenge["invite_id"] is not None:
            raise CeremonyFailed("the challenge is for another account")
        verified = ceremonies.verify_registration(challenge, body.get("credential"))
    except CeremonyFailed as exc:
        db.commit()
        raise AuthError(f"the passkey could not be registered: {exc}") from None
    passkey_id = _save(db, g.account["id"], challenge, verified, body["credential"], passkey_name)
    db.commit()
    return jsonify(_passkey_json(_my_passkey(db, passkey_id))), 201


@bp.patch("/api/account/passkeys/<int:passkey_id>")
def rename_passkey(passkey_id: int):
    db = get_db()
    _my_passkey(db, passkey_id)
    name = _name(_body().get("name"), "passkey name")
    db.execute("UPDATE passkey SET name = ? WHERE id = ?", (name, passkey_id))
    db.commit()
    return jsonify(_passkey_json(_my_passkey(db, passkey_id)))


@bp.delete("/api/account/passkeys/<int:passkey_id>")
def remove_passkey(passkey_id: int):
    """Never the last one; the sessions it started end with it (``session.passkey_id``)."""
    db = get_db()
    passkey = _my_passkey(db, passkey_id)
    count = db.execute(
        "SELECT count(*) FROM passkey WHERE user_id = ?", (g.account["id"],)
    ).fetchone()[0]
    if count <= 1:
        raise AuthError("this is your last passkey; add another before removing it", 409)
    db.execute("DELETE FROM passkey WHERE id = ?", (passkey_id,))
    audit.record(db, "passkey_removed", g.account["id"], passkey["name"])
    db.commit()
    return "", 204


# ---------------------------------------------------------------- pages


def _page(template: str, **context):
    response = make_response(render_template(template, **context))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.get("/signin")
def signin_page():
    if g.account is not None:
        return redirect("/")
    return _page("auth/signin.html")


@bp.get("/invite")
def invite_page():
    """The token is after "#" in the link (``links.url``): this page never sees it."""
    return _page("auth/link.html", kind="invite")


@bp.get("/recover")
def recover_page():
    return _page("auth/link.html", kind="recovery")


@bp.get("/account")
def account_page():
    rows = get_db().execute(
        "SELECT * FROM passkey WHERE user_id = ? ORDER BY created_at, id", (g.account["id"],)
    )
    return _page(
        "auth/account.html",
        account=g.account,
        passkeys=[dict(r) for r in rows],
        local=g.get("session_hash") is None,
    )

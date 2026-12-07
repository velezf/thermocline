"""Who is signed in: the one package that knows (ADR 0056). Owner of the ``users`` commands.

Every request, in order:

1. **Other sites are refused.** A state-changing request (POST, PUT, PATCH, DELETE) whose
   ``Sec-Fetch-Site`` or ``Origin`` shows another site gets 403 (ADR 0056).
2. **Sign-in and link routes are rate-limited** per address (``AUTH_RATE_LIMIT``); behind the
   proxy the address is the visitor's (``TRUST_PROXY``, ADR 0054).
3. **The account** comes from the session cookie (``sessions``), else from the local account
   (ADR 0058: ``LOCAL_ACCOUNT``, for a request from this machine with no proxy header).
4. **Every route is private** (ADR 0055) unless its endpoint is in ``PUBLIC_ENDPOINTS``:
   anyone else gets 401 (JSON under ``/api/``), and a page request goes to ``/signin``,
   coming back afterwards. The bare home address goes to the public front page instead
   (ADR 0062).

Owned queries take the owner from ``current_owner()``, never from the request.
"""

from __future__ import annotations

import os
import sqlite3
from urllib.parse import urlsplit

import click
from flask import Flask, abort, current_app, g, redirect, request, url_for
from flask.cli import AppGroup
from werkzeug.middleware.proxy_fix import ProxyFix

from thermocline.db import get_db

from . import audit, links, sessions
from .config import check_origin, cookie_name
from .ratelimit import RateLimiter
from .routes import bp

# Sign-in and invitation links, before anyone is signed in; rate-limited per address.
RATE_LIMITED = frozenset(
    {"auth.signin_options", "auth.signin_verify", "auth.link_options", "auth.link_verify"}
)
PAGES = frozenset({"auth.signin_page", "auth.invite_page", "auth.recover_page"})
# The public front page (thermocline.web, ADR 0062). Someone not signed in who asks for the
# home address is sent here, to read what this is before being asked for a passkey.
FRONT_PAGE = "web.welcome_page"
PUBLIC_ENDPOINTS = frozenset({"static", "healthz", "favicon", FRONT_PAGE}) | RATE_LIMITED | PAGES
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
LOOPBACK = frozenset({"127.0.0.1", "::1"})
# Any of these means the request came through a proxy (Caddy adds X-Forwarded-For, ADR 0054).
PROXY_HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "Forwarded", "X-Real-IP")

UNAUTHORIZED_PAGE = """<!doctype html>
<meta charset="utf-8"><title>Sign in · thermocline</title>
<p>You need to <a href="/signin">sign in</a> to use thermocline.</p>
"""


def _account(account_id: int) -> sqlite3.Row | None:
    """The enabled account with this id, if any."""
    return (
        get_db()
        .execute("SELECT * FROM user WHERE id = ? AND disabled_at IS NULL", (account_id,))
        .fetchone()
    )


def _local_account() -> sqlite3.Row | None:
    account_id = current_app.config.get("LOCAL_ACCOUNT")
    if not account_id or request.remote_addr not in LOOPBACK:
        return None
    if any(header in request.headers for header in PROXY_HEADERS):
        return None
    return _account(account_id)


def current_account() -> sqlite3.Row | None:
    """The signed-in account's row, or None."""
    return g.get("account")


def current_owner() -> int:
    """The signed-in account's id: the owner every owned query filters by."""
    account = g.get("account")
    if account is None:
        abort(401)
    return account["id"]


def cli_owner(user_id: int | None) -> int:
    """Whose data a command works on: ``--user``, else the local account, else the only one."""
    if user_id is not None:
        if _account(user_id) is None:
            raise click.ClickException(f"no enabled account {user_id} (see flask users list)")
        return user_id
    local = current_app.config.get("LOCAL_ACCOUNT")
    if local and _account(local) is not None:
        return local
    rows = get_db().execute("SELECT id FROM user WHERE disabled_at IS NULL").fetchall()
    if len(rows) == 1:
        return rows[0]["id"]
    raise click.ClickException(
        "more than one account (or none): name one with --user (see flask users list)"
    )


def _cross_site() -> bool:
    """Does a header show the request came from another site? (Neither header: not a browser,
    so not a forged request from someone's signed-in browser.)"""
    fetch_site = request.headers.get("Sec-Fetch-Site")
    if fetch_site is not None:
        return fetch_site not in ("same-origin", "none")
    origin = request.headers.get("Origin")
    if origin is None:
        return False
    return origin == "null" or urlsplit(origin).netloc != request.host


def _session_account() -> sqlite3.Row | None:
    token = request.cookies.get(cookie_name())
    return sessions.find(get_db(), token) if token else None


def _front_door() -> bool:
    """The home address with nothing after it. With a query it is a link into the map
    (``/?site=...``), which goes through sign-in and comes back."""
    return (
        request.path == "/"
        and not request.query_string
        and FRONT_PAGE in current_app.view_functions
    )


def _sign_in():
    if request.method in UNSAFE_METHODS and _cross_site():
        if request.path.startswith("/api/"):
            return {"error": "a request from another site was refused"}, 403
        return "A request from another site was refused.", 403
    if request.endpoint in RATE_LIMITED:
        limit, window = current_app.config["AUTH_RATE_LIMIT"]
        wait = current_app.extensions["auth_rate"].hit(("auth", request.remote_addr), limit, window)
        if wait:
            retry = {"Retry-After": str(max(1, round(wait)))}
            return {"error": "too many attempts; wait a little and try again"}, 429, retry
    found = _session_account()
    g.session_hash = found["token_hash"] if found else None
    g.account = found or _local_account()
    if g.account is None and request.endpoint not in PUBLIC_ENDPOINTS:
        if request.path.startswith("/api/"):
            return {"error": "sign in first"}, 401
        if request.method == "GET":
            if _front_door():
                return redirect(url_for(FRONT_PAGE))
            # any other page: sign in, then come back to it
            return redirect(url_for("auth.signin_page", next=request.full_path.rstrip("?")))
        return UNAUTHORIZED_PAGE, 401, {"Content-Type": "text/html; charset=utf-8"}
    return None


users = AppGroup("users", help="Accounts, invitations and recovery links (ADRs 0055, 0056).")


@users.command("create")
@click.argument("name")
@click.option("--admin", is_flag=True, help="May invite and disable accounts (ADR 0055).")
def create_user(name: str, admin: bool) -> None:
    """Create an account."""
    db = get_db()
    cur = db.execute("INSERT INTO user (name, is_admin) VALUES (?, ?)", (name, int(admin)))
    db.commit()
    click.echo(f"created account {cur.lastrowid}: {name}{' (admin)' if admin else ''}")


@users.command("list")
def list_users() -> None:
    """List the accounts."""
    for row in get_db().execute("SELECT * FROM user ORDER BY id"):
        notes = [
            n for n, on in (("admin", row["is_admin"]), ("disabled", row["disabled_at"])) if on
        ]
        click.echo(
            f"{row['id']:>4}  {row['name']}{'  (' + ', '.join(notes) + ')' if notes else ''}"
        )


@users.command("rename")
@click.argument("user_id", type=int)
@click.argument("name")
def rename_user(user_id: int, name: str) -> None:
    """Rename an account."""
    db = get_db()
    if db.execute("UPDATE user SET name = ? WHERE id = ?", (name, user_id)).rowcount != 1:
        raise click.ClickException(f"no account {user_id}")
    db.commit()
    click.echo(f"account {user_id} is now {name}")


@users.command("invite")
@click.argument("email")
def invite_user(email: str) -> None:
    """Make an invitation link (single-use, for a week) for a new account."""
    db = get_db()
    token = links.create(db, "invite", email=email)
    audit.record(db, "invite_created", None, email)
    db.commit()
    days = current_app.config["INVITE_DAYS"]
    click.echo(f"Invitation for {email}, valid for {days} days, once:")
    click.echo(f"  {links.url('invite', token)}")


@users.command("recover")
@click.argument("user_id", type=int)
def recover_user(user_id: int) -> None:
    """Make a recovery link (single-use, for a week) that adds a passkey to an account."""
    db = get_db()
    if _account(user_id) is None:
        raise click.ClickException(f"no enabled account {user_id} (see flask users list)")
    token = links.create(db, "recovery", user_id=user_id)
    audit.record(db, "recovery_created", user_id)
    db.commit()
    days = current_app.config["INVITE_DAYS"]
    click.echo(f"Recovery link for account {user_id}, valid for {days} days, once:")
    click.echo(f"  {links.url('recovery', token)}")


def _set_disabled(user_id: int, disabled: bool) -> None:
    db = get_db()
    value = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')" if disabled else "NULL"
    if db.execute(f"UPDATE user SET disabled_at = {value} WHERE id = ?", (user_id,)).rowcount != 1:
        raise click.ClickException(f"no account {user_id}")
    ended = sessions.end_all(db, user_id) if disabled else 0
    audit.record(db, "account_disabled" if disabled else "account_enabled", user_id)
    db.commit()
    state = f"disabled ({ended} session(s) ended)" if disabled else "enabled"
    click.echo(f"account {user_id} {state}")


@users.command("disable")
@click.argument("user_id", type=int)
def disable_user(user_id: int) -> None:
    """Disable an account: it cannot sign in, and its sessions end."""
    _set_disabled(user_id, True)


@users.command("enable")
@click.argument("user_id", type=int)
def enable_user(user_id: int) -> None:
    """Enable a disabled account again."""
    _set_disabled(user_id, False)


def _local_setting(app: Flask) -> int | None:
    value = app.config.get("LOCAL_ACCOUNT", os.environ.get("THERMOCLINE_LOCAL_ACCOUNT"))
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(
            f"THERMOCLINE_LOCAL_ACCOUNT must be an account id (a number), not {value!r}"
        ) from None


def init_app(app: Flask) -> None:
    from thermocline import DEFAULT_PORT

    app.config["LOCAL_ACCOUNT"] = _local_setting(app)
    app.config["ORIGIN"] = check_origin(
        app.config.get("ORIGIN")
        or os.environ.get("THERMOCLINE_ORIGIN")
        or f"http://localhost:{DEFAULT_PORT}"
    )
    app.config.setdefault("SESSION_DAYS", 30)
    app.config.setdefault("CHALLENGE_S", 300)
    app.config.setdefault("INVITE_DAYS", 7)
    app.config.setdefault("AUTH_RATE_LIMIT", (20, 300))  # attempts per address per 5 minutes
    proxies = int(app.config.get("TRUST_PROXY", os.environ.get("THERMOCLINE_TRUST_PROXY") or 0))
    app.config["TRUST_PROXY"] = proxies
    if proxies:  # the visitor's address from X-Forwarded-For, set by that many proxies
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies)
    app.extensions["auth_rate"] = RateLimiter()
    app.before_request(_sign_in)
    app.context_processor(lambda: {"signed_in": g.get("account")})  # the top bar's name
    app.register_blueprint(bp)
    app.cli.add_command(users)

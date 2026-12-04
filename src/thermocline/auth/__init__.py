"""Who is signed in: the one package that knows (ADR 0056). Owner of the ``users`` commands.

Every route is private (ADR 0055): a request needs a signed-in account unless its endpoint
is in ``PUBLIC_ENDPOINTS``. Anyone else gets 401, JSON under ``/api/``. Owned queries take
the owner from ``current_owner()``, never from the request.

Until passkeys (ADR 0056), the only way in is the local account (ADR 0058):
``LOCAL_ACCOUNT`` (``THERMOCLINE_LOCAL_ACCOUNT``) names it, and it applies only to a request
from this machine that carries no proxy header, for an account that exists and is enabled.
"""

from __future__ import annotations

import os
import sqlite3

import click
from flask import Flask, abort, current_app, g, request
from flask.cli import AppGroup

from thermocline.db import get_db

PUBLIC_ENDPOINTS = frozenset({"static", "healthz", "favicon"})
LOOPBACK = frozenset({"127.0.0.1", "::1"})
# Any of these means the request came through a proxy (Caddy adds X-Forwarded-For, ADR 0054).
PROXY_HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "Forwarded", "X-Real-IP")

UNAUTHORIZED_PAGE = """<!doctype html>
<meta charset="utf-8"><title>Sign in · thermocline</title>
<p>You need to sign in to use thermocline.</p>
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


def _sign_in():
    g.account = _local_account()
    if g.account is None and request.endpoint not in PUBLIC_ENDPOINTS:
        if request.path.startswith("/api/"):
            return {"error": "sign in first"}, 401
        return UNAUTHORIZED_PAGE, 401, {"Content-Type": "text/html; charset=utf-8"}
    return None


users = AppGroup("users", help="Accounts (ADR 0055).")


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
    app.config["LOCAL_ACCOUNT"] = _local_setting(app)
    app.before_request(_sign_in)
    app.cli.add_command(users)

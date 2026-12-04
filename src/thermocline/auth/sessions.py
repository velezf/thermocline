"""Server-side sessions (ADR 0056): the cookie holds a random 256-bit token, and the database
keeps only its SHA-256. A session lasts ``SESSION_DAYS``, and starts afresh at each sign-in."""

from __future__ import annotations

import hashlib
import secrets
import sqlite3

from flask import Response, current_app

from .config import cookie_name, secure

NOW_SQL = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start(db: sqlite3.Connection, user_id: int, passkey_id: int | None) -> str:
    """A new session for the account (in the caller's transaction); returns the cookie token."""
    token = secrets.token_urlsafe(32)
    days = int(current_app.config["SESSION_DAYS"])
    db.execute(
        "INSERT INTO session (token_hash, user_id, passkey_id, expires_at) "
        f"VALUES (?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '+{days} days'))",
        (token_hash(token), user_id, passkey_id),
    )
    return token


def find(db: sqlite3.Connection, token: str) -> sqlite3.Row | None:
    """The live session's account (its ``user`` row with ``token_hash`` and ``passkey_id``)."""
    return db.execute(
        "SELECT user.*, session.token_hash, session.passkey_id FROM session "
        "JOIN user ON user.id = session.user_id "
        f"WHERE session.token_hash = ? AND session.expires_at > {NOW_SQL} "
        "AND user.disabled_at IS NULL",
        (token_hash(token),),
    ).fetchone()


def end(db: sqlite3.Connection, hashed: str) -> None:
    db.execute("DELETE FROM session WHERE token_hash = ?", (hashed,))


def end_all(db: sqlite3.Connection, user_id: int) -> int:
    return db.execute("DELETE FROM session WHERE user_id = ?", (user_id,)).rowcount


def tidy(db: sqlite3.Connection) -> None:
    """Forget expired sessions and challenges."""
    db.execute(f"DELETE FROM session WHERE expires_at <= {NOW_SQL}")
    db.execute(f"DELETE FROM auth_challenge WHERE expires_at <= {NOW_SQL}")


def set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        cookie_name(),
        token,
        max_age=int(current_app.config["SESSION_DAYS"]) * 86400,
        secure=secure(),
        httponly=True,
        samesite="Lax",
        path="/",
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(cookie_name(), secure=secure(), httponly=True, samesite="Lax", path="/")

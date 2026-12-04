"""Invitations and recovery links (ADR 0056): single-use, valid for ``INVITE_DAYS``; the database
keeps only the token's SHA-256. The link carries the token after ``#``, so it never reaches a
server log; the page posts it in the request body."""

from __future__ import annotations

import secrets
import sqlite3

from flask import current_app

from .config import origin
from .sessions import NOW_SQL, token_hash

PAGES = {"invite": "invite", "recovery": "recover"}


def create(
    db: sqlite3.Connection, kind: str, *, email: str = "", user_id: int | None = None
) -> str:
    """A new link's token (in the caller's transaction)."""
    token = secrets.token_urlsafe(32)
    days = int(current_app.config["INVITE_DAYS"])
    db.execute(
        "INSERT INTO invite (token_hash, kind, email, user_id, expires_at) "
        f"VALUES (?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '+{days} days'))",
        (token_hash(token), kind, email, user_id),
    )
    return token


def url(kind: str, token: str) -> str:
    return f"{origin()}/{PAGES[kind]}#{token}"


def find_valid(db: sqlite3.Connection, token: object) -> sqlite3.Row | None:
    """The unused, unexpired link with this token; a recovery link only for an enabled account."""
    if not isinstance(token, str) or not token:
        return None
    return db.execute(
        "SELECT invite.* FROM invite LEFT JOIN user ON user.id = invite.user_id "
        f"WHERE invite.token_hash = ? AND invite.used_at IS NULL AND invite.expires_at > {NOW_SQL} "
        "AND (invite.kind = 'invite' OR (user.id IS NOT NULL AND user.disabled_at IS NULL))",
        (token_hash(token),),
    ).fetchone()


def mark_used(db: sqlite3.Connection, invite_id: int, user_id: int) -> None:
    db.execute(
        f"UPDATE invite SET used_at = {NOW_SQL}, user_id = ? WHERE id = ? AND used_at IS NULL",
        (user_id, invite_id),
    )

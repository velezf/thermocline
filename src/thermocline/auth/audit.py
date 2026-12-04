"""The audit log (ADR 0056, ``auth_event``): who signed in or failed to, passkeys added and
removed, invitations and recovery links made and used, sessions ended, accounts disabled."""

from __future__ import annotations

import sqlite3

from flask import has_request_context, request

KINDS = frozenset(
    {
        "signin",
        "signin_failed",
        "signout",
        "passkey_added",
        "passkey_removed",
        "invite_created",
        "invite_used",
        "recovery_created",
        "recovery_used",
        "account_disabled",
        "account_enabled",
    }
)


def record(db: sqlite3.Connection, kind: str, user_id: int | None = None, detail: str = "") -> None:
    """Add an event (in the caller's transaction); the address is the request's, or "cli"."""
    if kind not in KINDS:
        raise ValueError(f"unknown audit event {kind!r}")
    ip = (request.remote_addr or "") if has_request_context() else "cli"
    db.execute(
        "INSERT INTO auth_event (kind, user_id, ip, detail) VALUES (?, ?, ?, ?)",
        (kind, user_id, ip, detail),
    )

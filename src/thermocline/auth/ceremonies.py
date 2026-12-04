"""The WebAuthn ceremonies (ADR 0056), with py_webauthn doing the cryptography.

- Passkeys are discoverable (``residentKey: required``) and user verification is required:
  the device's Face ID, Touch ID or PIN is the second factor.
- Every challenge is stored server-side, single-use (taken even when the answer fails) and
  valid for ``CHALLENGE_S`` seconds.
- Sign-in sends no ``allowCredentials``: the browser offers the passkeys it has for the site.
"""

from __future__ import annotations

import secrets
import sqlite3

from flask import current_app
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, generate_user_handle, options_to_json_dict
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from .config import RP_NAME, origin, rp_id
from .sessions import NOW_SQL, tidy


class CeremonyFailed(Exception):
    """The browser's answer did not check out (or its challenge was used, expired or wrong)."""


def _timeout_ms() -> int:
    return int(current_app.config["CHALLENGE_S"]) * 1000


def _store(db: sqlite3.Connection, purpose: str, challenge: bytes, **cols) -> str:
    tidy(db)
    challenge_id = secrets.token_urlsafe(16)
    seconds = int(current_app.config["CHALLENGE_S"])
    names = ["id", "challenge", "purpose", *cols]
    db.execute(
        f"INSERT INTO auth_challenge ({', '.join(names)}, expires_at) "
        f"VALUES ({', '.join('?' * len(names))}, "
        f"strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '+{seconds} seconds'))",
        (challenge_id, challenge, purpose, *cols.values()),
    )
    return challenge_id


def take_challenge(db: sqlite3.Connection, challenge_id: object, purpose: str) -> sqlite3.Row:
    """The live challenge for ``purpose``, removed as it is read (single use), or CeremonyFailed."""
    if not isinstance(challenge_id, str):
        raise CeremonyFailed("no challenge")
    row = db.execute(
        f"SELECT *, expires_at > {NOW_SQL} AS live FROM auth_challenge WHERE id = ?",
        (challenge_id,),
    ).fetchone()
    db.execute("DELETE FROM auth_challenge WHERE id = ?", (challenge_id,))
    if row is None or not row["live"] or row["purpose"] != purpose:
        raise CeremonyFailed("the challenge was used, has expired, or is for something else")
    return row


def user_handle_of(db: sqlite3.Connection, user_id: int) -> bytes:
    """The account's WebAuthn handle; a new random one if it has none yet (saved with its first
    passkey, ``save_passkey``)."""
    row = db.execute("SELECT webauthn_handle FROM user WHERE id = ?", (user_id,)).fetchone()
    return row["webauthn_handle"] if row and row["webauthn_handle"] else generate_user_handle()


def registration_options(
    db: sqlite3.Connection,
    *,
    user_name: str,
    user_handle: bytes,
    exclude: list[bytes] = (),
    user_id: int | None = None,
    invite_id: int | None = None,
    name: str | None = None,
) -> dict:
    """``{challenge_id, options}`` to create a passkey (PublicKeyCredentialCreationOptionsJSON)."""
    options = generate_registration_options(
        rp_id=rp_id(),
        rp_name=RP_NAME,
        user_name=user_name,
        user_id=user_handle,
        user_display_name=user_name,
        timeout=_timeout_ms(),
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=c) for c in exclude],
    )
    challenge_id = _store(
        db,
        "register",
        options.challenge,
        user_id=user_id,
        invite_id=invite_id,
        user_handle=user_handle,
        name=name,
    )
    return {"challenge_id": challenge_id, "options": options_to_json_dict(options)}


def verify_registration(challenge: sqlite3.Row, credential: object):
    """py_webauthn's ``VerifiedRegistration`` for the answer, or CeremonyFailed."""
    if not isinstance(credential, dict):
        raise CeremonyFailed("no credential")
    try:
        return verify_registration_response(
            credential=credential,
            expected_challenge=challenge["challenge"],
            expected_rp_id=rp_id(),
            expected_origin=origin(),
            require_user_verification=True,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError) as exc:
        raise CeremonyFailed(str(exc) or type(exc).__name__) from None


def save_passkey(
    db: sqlite3.Connection, user_id: int, user_handle: bytes, verified, credential: dict, name: str
) -> int:
    """Store a verified passkey for the account (and its handle, if this is its first)."""
    db.execute(
        "UPDATE user SET webauthn_handle = ? WHERE id = ? AND webauthn_handle IS NULL",
        (user_handle, user_id),
    )
    transports = (credential.get("response") or {}).get("transports") or []
    cur = db.execute(
        "INSERT INTO passkey (user_id, credential_id, public_key, sign_count, transports, "
        "backed_up, name) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            user_id,
            verified.credential_id,
            verified.credential_public_key,
            verified.sign_count,
            ",".join(t for t in transports if isinstance(t, str)),
            int(bool(verified.credential_backed_up)),
            name,
        ),
    )
    return cur.lastrowid


def signin_options(db: sqlite3.Connection) -> dict:
    """``{challenge_id, options}`` to sign in (PublicKeyCredentialRequestOptionsJSON)."""
    options = generate_authentication_options(
        rp_id=rp_id(),
        timeout=_timeout_ms(),
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    return {
        "challenge_id": _store(db, "signin", options.challenge),
        "options": options_to_json_dict(options),
    }


def verify_signin(
    db: sqlite3.Connection, challenge: sqlite3.Row, credential: object
) -> sqlite3.Row:
    """The enabled account's passkey that signed the answer (its sign count and last use
    updated), or CeremonyFailed with ``user_id`` set when the passkey was known."""
    if not isinstance(credential, dict) or not isinstance(credential.get("rawId"), str):
        raise CeremonyFailed("no credential")
    try:
        raw_id = base64url_to_bytes(credential["rawId"])
    except (ValueError, TypeError):
        raise CeremonyFailed("unreadable credential id") from None
    passkey = db.execute(
        "SELECT passkey.*, user.disabled_at FROM passkey JOIN user ON user.id = passkey.user_id "
        "WHERE passkey.credential_id = ?",
        (raw_id,),
    ).fetchone()
    if passkey is None:
        raise CeremonyFailed("unknown passkey")
    failed = CeremonyFailed("this passkey could not sign in")
    failed.user_id = passkey["user_id"]
    if passkey["disabled_at"]:
        raise failed
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=challenge["challenge"],
            expected_rp_id=rp_id(),
            expected_origin=origin(),
            credential_public_key=passkey["public_key"],
            credential_current_sign_count=passkey["sign_count"],
            require_user_verification=True,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError):
        raise failed from None
    db.execute(
        f"UPDATE passkey SET sign_count = ?, last_used_at = {NOW_SQL} WHERE id = ?",
        (verified.new_sign_count, passkey["id"]),
    )
    return passkey

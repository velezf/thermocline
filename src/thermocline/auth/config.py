"""Where the app is served, and what follows from it (ADR 0056): the WebAuthn origin and RP ID,
and the session cookie's name and Secure flag. Read from ``ORIGIN`` on every request, so the
one setting (``THERMOCLINE_ORIGIN``) decides them all."""

from __future__ import annotations

from urllib.parse import urlsplit

from flask import current_app

RP_NAME = "Thermocline"


def origin() -> str:
    """``https://thermocline.blue`` in production, ``http://localhost:<port>`` on the Mac."""
    return current_app.config["ORIGIN"]


def rp_id() -> str:
    return urlsplit(origin()).hostname


def secure() -> bool:
    return origin().startswith("https://")


def cookie_name() -> str:
    """``__Host-`` over HTTPS (Secure, host-only, Path=/); plain on http://localhost."""
    return "__Host-thermocline" if secure() else "thermocline_session"


def check_origin(value: str) -> str:
    """``value`` if it is an http(s) origin with a host name WebAuthn accepts, else ValueError."""
    parts = urlsplit(value)
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not host or parts.path not in ("", "/"):
        raise ValueError(f"THERMOCLINE_ORIGIN must look like https://example.org, not {value!r}")
    if host.replace(".", "").isdigit() or ":" in host:
        raise ValueError(
            f"THERMOCLINE_ORIGIN needs a host name, not an IP address ({value!r}): passkeys are "
            "tied to a name; on the Mac use http://localhost:<port>"
        )
    if parts.scheme == "http" and host != "localhost":
        raise ValueError(f"THERMOCLINE_ORIGIN must be https except for localhost, not {value!r}")
    return value.rstrip("/")

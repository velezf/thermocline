"""Shared by the RapidAPI sources from TheDiveAPI's developer: ``thediveapi`` (dive sites,
ADR 0041) and ``divecentres`` (dive operators, ADR 0043). Both take the one key
``RAPIDAPI_KEY`` and answer a bbox with at most ``PAGE_CAP`` rows, ``{"success", "data"}``.

Quota notes come from RapidAPI's rate-limit headers: requests left, the plan's limit and
whether it resets daily or monthly (``x-ratelimit-requests-reset``, seconds). A refused
key or a used-up quota becomes a ``SourceError`` that says so; the key is only ever sent as
a request header and never appears in a message.
"""

from __future__ import annotations

from flask import current_app, has_app_context

from .http import SourceError, request_json
from .store import Bbox

PAGE_CAP = 200
DAY_S = 86_400


class Records(list):
    """The fetched records, plus ``notes`` for the person who asked (fetch.run passes them on)."""

    notes: dict


def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def api_key(key: str | None, source: str) -> str:
    if key is None and has_app_context():
        key = current_app.config.get("RAPIDAPI_KEY")
    if not key:
        raise SourceError(f"{source}: set RAPIDAPI_KEY in .env")
    return key


def ask_bbox(session, key: str, *, host: str, path: str, source: str, bbox: Bbox):
    """One bbox request -> ``(payload, response headers)``."""
    w, s, e, n = bbox
    try:
        return request_json(
            session,
            "GET",
            f"https://{host}{path}",
            headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": host},
            params={"southWestLat": s, "southWestLng": w, "northEastLat": n, "northEastLng": e},
            timeout=30,
            return_headers=True,
        )
    except SourceError as exc:
        if exc.status == 429:
            raise SourceError(f"{source}: free requests are used up (HTTP 429)", 429) from exc
        if exc.status in (401, 403):
            raise SourceError(
                f"{source}: the key was refused (HTTP {exc.status}); check RAPIDAPI_KEY and the "
                "API subscription on RapidAPI",
                exc.status,
            ) from exc
        raise


def rows(payload, source: str) -> list:
    """The list of rows in a response, else ``SourceError``."""
    if not isinstance(payload, dict):
        raise SourceError(f"{source}: unexpected response")
    if payload.get("success") is False:
        raise SourceError(f"{source}: {payload.get('error') or 'request failed'}")
    data = payload.get("data")
    if not isinstance(data, list):
        raise SourceError(f"{source}: unexpected response (no list of results)")
    return data


def quota_notes(headers, *, capped: bool) -> dict:
    reset = _int(headers.get("x-ratelimit-requests-reset"))
    return {
        "remaining": _int(headers.get("x-ratelimit-requests-remaining")),
        "limit": _int(headers.get("x-ratelimit-requests-limit")),
        "capped": capped,
        "period": None if reset is None else ("day" if reset <= DAY_S else "month"),
    }

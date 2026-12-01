"""Outbound HTTP shared by the POI sources.

Every source takes an injectable ``requests.Session``-like object (anything with
``request(method, url, **kw)``) so tests run offline on fixtures.
"""

from __future__ import annotations

from urllib.parse import urlsplit

import requests

USER_AGENT = "thermocline/0.1 (personal dive log)"
DEFAULT_TIMEOUT = 90  # seconds; Overpass and SPARQL queries may take a while
MAX_ERROR_CHARS = 300


class SourceError(RuntimeError):
    """A POI source failed (HTTP error, bad response, service-reported error).

    ``status`` is the HTTP status when the service answered with an error code.
    """

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    return session


def request_json(
    session, method: str, url: str, *, headers: dict | None = None, return_headers=False, **kw
):
    """Send a request and decode JSON, turning every failure into ``SourceError``.

    With ``return_headers`` the result is ``(payload, response headers)``.
    """
    host = urlsplit(url).netloc
    try:
        resp = session.request(
            method,
            url,
            headers={"User-Agent": USER_AGENT, **(headers or {})},
            timeout=kw.pop("timeout", DEFAULT_TIMEOUT),
            **kw,
        )
    except requests.RequestException as exc:
        # requests' messages can embed the whole query URL; keep reports readable.
        message = str(exc)
        if len(message) > MAX_ERROR_CHARS:
            message = message[:MAX_ERROR_CHARS] + "..."
        raise SourceError(f"{host}: {type(exc).__name__}: {message}") from exc
    if resp.status_code >= 400:
        snippet = " ".join((resp.text or "").split())[:200]
        raise SourceError(f"{host}: HTTP {resp.status_code} {snippet}".rstrip(), resp.status_code)
    try:
        payload = resp.json()
    except ValueError as exc:
        raise SourceError(f"{host}: response was not JSON") from exc
    return (payload, resp.headers) if return_headers else payload

"""Nominatim (OpenStreetMap) geocoding client, used server-side only.

Follows the public instance's usage policy for a single-user app: an identifying
User-Agent, at most one request per second, and repeated lookups served from a small
in-memory cache. The session is injectable so tests run offline.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

import requests
from flask import current_app

EXTENSION_KEY = "thermocline.api.nominatim"
BASE_URL = "https://nominatim.openstreetmap.org"
USER_AGENT = "thermocline/0.1 (personal dive log)"
SEARCH_LIMIT = 8
# Reverse detail level: 13 is village/suburb; coarser address parts still come back.
REVERSE_ZOOM = 13
TIMEOUT_S = 10
# Address parts that name a site's area (ADR 0033), preferred first. Never county or state:
# Monroe County holds every Florida Key, too coarse to group dive sites by.
AREA_KEYS = ("municipality", "city", "town", "island", "village", "hamlet", "locality")
# Finest first: the first one present in the reverse result's address is the label.
LABEL_KEYS = (
    "locality",
    "hamlet",
    "village",
    "town",
    "city",
    "municipality",
    "county",
    "state_district",
    "state",
    "region",
    "country",
)


class NominatimError(Exception):
    """Nominatim could not be reached or answered with something unusable."""


class Nominatim:
    def __init__(
        self,
        session: Any = None,
        *,
        base_url: str = BASE_URL,
        min_interval: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        cache_size: int = 256,
    ):
        self.session = session if session is not None else requests.Session()
        self.base_url = base_url.rstrip("/")
        self.min_interval = min_interval
        self.clock = clock
        self.sleep = sleep
        self.cache_size = cache_size
        self._cache: OrderedDict[tuple, Any] = OrderedDict()
        self._lock = threading.Lock()
        self._last_request: float | None = None

    # -- public -------------------------------------------------------------------------

    def search(self, q: str) -> list[dict]:
        """``[{name, lat, lon, bbox}]``; ``bbox`` is ``[w, s, e, n]`` or null."""
        q = " ".join(q.split())
        key = ("search", q.casefold())
        params = {"q": q, "format": "jsonv2", "limit": SEARCH_LIMIT}
        return self._cached(key, lambda: _parse_search(self._get("/search", params)))

    def reverse(self, lat: float, lon: float) -> dict:
        """``{name}``: a short place label for the point, or null over open water."""
        lat, lon = round(lat, 5), round(lon, 5)
        params = {"lat": lat, "lon": lon, "format": "jsonv2", "zoom": REVERSE_ZOOM}
        return self._cached(
            ("reverse", lat, lon), lambda: {"name": _short_label(self._get("/reverse", params))}
        )

    def place(self, lat: float, lon: float) -> dict:
        """``{area, country}`` for a site at the point, in English; ``""`` where unknown.

        Over open water Nominatim often knows only the country (or nothing).
        """
        lat, lon = round(lat, 5), round(lon, 5)
        params = {
            "lat": lat,
            "lon": lon,
            "format": "jsonv2",
            "zoom": REVERSE_ZOOM,
            "accept-language": "en",
        }
        return self._cached(("place", lat, lon), lambda: _place(self._get("/reverse", params)))

    # -- internals ----------------------------------------------------------------------

    def _cached(self, key: tuple, fetch: Callable[[], Any]) -> Any:
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        value = fetch()
        with self._lock:
            self._cache[key] = value
            self._cache.move_to_end(key)
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)
        return value

    def _throttle(self) -> None:
        if self._last_request is not None:
            wait = self._last_request + self.min_interval - self.clock()
            if wait > 0:
                self.sleep(wait)
        self._last_request = self.clock()

    def _get(self, path: str, params: dict) -> Any:
        with self._lock:  # serialises requests so the 1/s limit holds across threads
            self._throttle()
            try:
                resp = self.session.get(
                    self.base_url + path,
                    params=params,
                    headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                    timeout=TIMEOUT_S,
                )
                resp.raise_for_status()
                return resp.json()
            except (requests.RequestException, ValueError) as exc:
                raise NominatimError(str(exc) or type(exc).__name__) from exc


def _parse_search(payload: Any) -> list[dict]:
    if not isinstance(payload, list):
        raise NominatimError("unexpected search response")
    out = []
    for item in payload:
        try:
            lat, lon = float(item["lat"]), float(item["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        bbox = None
        bb = item.get("boundingbox")
        if isinstance(bb, list) and len(bb) == 4:
            try:
                south, north, west, east = (float(v) for v in bb)
                bbox = [west, south, east, north]
            except (TypeError, ValueError):
                bbox = None
        name = item.get("display_name") or item.get("name") or f"{lat:.4f}, {lon:.4f}"
        out.append({"name": name, "lat": lat, "lon": lon, "bbox": bbox})
    return out


def _short_label(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        raise NominatimError("unexpected reverse response")
    if "error" in payload:  # e.g. {"error": "Unable to geocode"} over open water
        return None
    address = payload.get("address") or {}
    for key in LABEL_KEYS:
        if address.get(key):
            return address[key]
    if payload.get("name"):
        return payload["name"]
    display = payload.get("display_name") or ""
    return display.split(",")[0].strip() or None


def _place(payload: Any) -> dict:
    if not isinstance(payload, dict):
        raise NominatimError("unexpected reverse response")
    address = {} if "error" in payload else (payload.get("address") or {})
    area = next((address[k] for k in AREA_KEYS if address.get(k)), "")
    return {"area": area, "country": address.get("country") or ""}


def get_nominatim() -> Nominatim:
    """The app's client, created on first use (tests install their own first)."""
    ext = current_app.extensions
    if EXTENSION_KEY not in ext:
        ext[EXTENSION_KEY] = Nominatim()
    return ext[EXTENSION_KEY]

"""In-memory vessel store with expiry, bbox queries and per-client fan-out.

Nothing is persisted: vessels live only as long as they keep reporting.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from .messages import parse_message

DEFAULT_TTL_S = 30 * 60
DEFAULT_QUEUE_SIZE = 500
SWEEP_INTERVAL_S = 60

Bbox = tuple[float, float, float, float]  # west, south, east, north


def in_bbox(lon: float, lat: float, bbox: Bbox) -> bool:
    """Point-in-bbox; a west edge greater than the east edge crosses the antimeridian."""
    west, south, east, north = bbox
    if not south <= lat <= north:
        return False
    if west <= east:
        return west <= lon <= east
    return lon >= west or lon <= east


class Subscriber:
    """One client's bounded queue: when full, the oldest update is dropped."""

    def __init__(self, maxsize: int):
        self._items: deque = deque(maxlen=maxsize)
        self._cond = threading.Condition()
        self.dropped = 0

    def put(self, item) -> None:
        with self._cond:
            if len(self._items) == self._items.maxlen:
                self.dropped += 1
            self._items.append(item)
            self._cond.notify()

    def get(self, timeout: float | None = None):
        """Next update, or None if nothing arrived within ``timeout`` seconds."""
        with self._cond:
            if not self._items:
                self._cond.wait_for(lambda: self._items, timeout=timeout)
            return self._items.popleft() if self._items else None


class VesselStore:
    def __init__(
        self,
        *,
        ttl_s: float = DEFAULT_TTL_S,
        queue_size: int = DEFAULT_QUEUE_SIZE,
        clock: Callable[[], float] = time.time,
    ):
        self.ttl_s = ttl_s
        self.queue_size = queue_size
        self._clock = clock
        self._lock = threading.Lock()
        self._vessels: dict[int, dict[str, Any]] = {}
        self._subscribers: set[Subscriber] = set()
        self._last_sweep = clock()

    # -- updates ---------------------------------------------------------------

    def ingest(self, raw) -> dict | None:
        """Apply one aisstream.io message; returns the published Feature or None."""
        update = parse_message(raw)
        if update is None:
            return None
        return self.apply(update.mmsi, update.fields)

    def apply(self, mmsi: int, fields: dict[str, Any]) -> dict | None:
        now = self._clock()
        with self._lock:
            vessel = self._vessels.get(mmsi)
            if vessel is None or self._expired(vessel, now):
                vessel = {
                    "mmsi": mmsi,
                    "name": None,
                    "ship_type": None,
                    "lat": None,
                    "lon": None,
                    "sog_kn": None,
                    "cog_deg": None,
                    "heading_deg": None,
                }
                self._vessels[mmsi] = vessel
            vessel.update(fields)
            vessel["updated"] = now
            feature = _feature(vessel) if vessel["lat"] is not None else None
            subscribers = list(self._subscribers) if feature else []
            if now - self._last_sweep >= SWEEP_INTERVAL_S:
                self._sweep(now)
        for sub in subscribers:
            sub.put(feature)
        return feature

    # -- queries ---------------------------------------------------------------

    def query(self, bbox: Bbox | None = None) -> list[dict]:
        now = self._clock()
        with self._lock:
            self._sweep(now)
            return [
                _feature(v)
                for v in self._vessels.values()
                if v["lat"] is not None and (bbox is None or in_bbox(v["lon"], v["lat"], bbox))
            ]

    def feature_collection(self, bbox: Bbox | None = None) -> dict:
        return {"type": "FeatureCollection", "features": self.query(bbox)}

    def count(self) -> int:
        """Vessels with a known position that have not expired."""
        return len(self.query())

    def clear(self) -> None:
        with self._lock:
            self._vessels.clear()

    # -- fan-out ---------------------------------------------------------------

    def subscribe(self) -> Subscriber:
        sub = Subscriber(self.queue_size)
        with self._lock:
            self._subscribers.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        with self._lock:
            self._subscribers.discard(sub)

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    # -- internals (lock held) -------------------------------------------------

    def _expired(self, vessel: dict, now: float) -> bool:
        return now - vessel["updated"] > self.ttl_s

    def _sweep(self, now: float) -> None:
        self._last_sweep = now
        for mmsi in [m for m, v in self._vessels.items() if self._expired(v, now)]:
            del self._vessels[mmsi]


def _feature(vessel: dict) -> dict:
    updated = datetime.fromtimestamp(vessel["updated"], UTC)
    return {
        "type": "Feature",
        "id": vessel["mmsi"],
        "geometry": {"type": "Point", "coordinates": [vessel["lon"], vessel["lat"]]},
        "properties": {
            "mmsi": vessel["mmsi"],
            "name": vessel["name"],
            "sog_kn": vessel["sog_kn"],
            "cog_deg": vessel["cog_deg"],
            "heading_deg": vessel["heading_deg"],
            "ship_type": vessel["ship_type"],
            "updated": updated.isoformat(timespec="seconds").replace("+00:00", "Z"),
        },
    }

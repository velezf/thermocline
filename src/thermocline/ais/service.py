"""Glue between the routes, the vessel store and the (lazily started) relay."""

from __future__ import annotations

import atexit
import math
import threading
from collections.abc import Callable

from .relay import Relay
from .store import Bbox, VesselStore

# Largest watch area, in square degrees, before it is shrunk around its centre.
# Roughly 5 x 5 degrees: a dive region, not an ocean (keeps the upstream feed small).
DEFAULT_MAX_AREA_DEG2 = 25.0


def parse_bbox(value) -> Bbox:
    """``[w, s, e, n]`` (or ``"w,s,e,n"``) -> tuple. West > east crosses the antimeridian.
    Raises ValueError with a message naming the bbox."""
    if isinstance(value, str):
        value = value.split(",")
        try:
            value = [float(v) for v in value]
        except ValueError:
            raise ValueError("bbox must be four numbers: w,s,e,n") from None
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("bbox must be four numbers: [w, s, e, n]")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in value):
        raise ValueError("bbox must be four numbers: [w, s, e, n]")
    if not all(math.isfinite(v) for v in value):
        raise ValueError("bbox values must be finite")
    w, s, e, n = (float(v) for v in value)
    if not (-180 <= w <= 180 and -180 <= e <= 180):
        raise ValueError("bbox longitudes must be within -180..180")
    if not (-90 <= s <= 90 and -90 <= n <= 90):
        raise ValueError("bbox latitudes must be within -90..90")
    if s >= n:
        raise ValueError("bbox south must be below north")
    if w == e:
        raise ValueError("bbox west and east must differ")
    return (w, s, e, n)


def clamp_bbox(bbox: Bbox, max_area_deg2: float) -> Bbox:
    """Shrink ``bbox`` around its centre, keeping its aspect ratio, so its area in
    square degrees is at most ``max_area_deg2``."""
    w, s, e, n = bbox
    width = e - w if w <= e else e + 360 - w
    height = n - s
    area = width * height
    if area <= max_area_deg2:
        return bbox
    k = math.sqrt(max_area_deg2 / area)
    cx = _wrap(w + width / 2)
    cy = (s + n) / 2
    hw, hh = width * k / 2, height * k / 2
    return (
        round(_wrap(cx - hw), 6),
        round(cy - hh, 6),
        round(_wrap(cx + hw), 6),
        round(cy + hh, 6),
    )


def _wrap(lon: float) -> float:
    """Normalise a longitude to -180..180 (180 itself stays 180)."""
    if -180 <= lon <= 180:
        return lon
    return (lon + 180) % 360 - 180


class AisService:
    def __init__(
        self,
        store: VesselStore | None = None,
        relay_factory: Callable[[str, VesselStore], Relay] | None = None,
    ):
        self.store = store or VesselStore()
        self.relay_factory = relay_factory or (lambda api_key, store: Relay(api_key, store))
        self.relay = None
        self.bbox: Bbox | None = None
        self._lock = threading.Lock()

    def watch(self, bbox: Bbox, *, api_key: str | None, start_relay: bool) -> None:
        """Set the one area the relay subscribes to; start the relay on first use."""
        with self._lock:
            self.bbox = bbox
            if not start_relay:
                return
            if self.relay is None:
                self.relay = self.relay_factory(api_key, self.store)
                atexit.register(self.shutdown)
            self.relay.set_bbox(bbox)
            self.relay.start()  # no-op when already running

    def status(self, *, enabled: bool) -> dict:
        if not enabled:
            return {"enabled": False, "connected": False, "vessels": 0, "bbox": None}
        relay = self.relay
        return {
            "enabled": True,
            "connected": bool(relay is not None and relay.connected),
            "vessels": self.store.count(),
            "bbox": list(self.bbox) if self.bbox else None,
        }

    def shutdown(self) -> None:
        if self.relay is not None:
            self.relay.stop(timeout=2.0)

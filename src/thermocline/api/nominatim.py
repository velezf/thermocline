"""Nominatim (OpenStreetMap) geocoding client. Interface stub; implemented next."""

from __future__ import annotations

import time

EXTENSION_KEY = "thermocline.api.nominatim"


class NominatimError(Exception):
    pass


class Nominatim:
    def __init__(self, session=None, *, min_interval=1.0, clock=time.monotonic,
                 sleep=time.sleep, cache_size=256):
        self.session = session

    def search(self, q: str) -> list[dict]:
        raise NotImplementedError

    def reverse(self, lat: float, lon: float) -> dict:
        raise NotImplementedError

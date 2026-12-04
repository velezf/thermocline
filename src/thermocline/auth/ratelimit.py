"""Per-address limits on the sign-in and invitation routes (ADR 0056), kept in the process:
the app runs one worker (ADR 0054), so one process sees every request."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    """At most ``limit`` hits per ``window_s`` seconds per key, over a sliding window."""

    def __init__(self) -> None:
        self._hits: dict[object, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: object, limit: int, window_s: float, now: float | None = None) -> float:
        """Count a hit; return 0 if allowed, else the seconds until the next one would be."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - window_s:
                hits.popleft()
            if len(hits) >= limit:
                return max(hits[0] + window_s - now, 0.001)
            hits.append(now)
            if len(self._hits) > 10_000:  # forget keys with nothing recent
                for stale in [k for k, v in self._hits.items() if not v]:
                    del self._hits[stale]
            return 0.0

"""Outbound HTTP shared by the POI sources."""

from __future__ import annotations

USER_AGENT = "thermocline/0.1 (personal dive log)"


class SourceError(RuntimeError):
    """A POI source failed (HTTP error, bad response, service-reported error)."""

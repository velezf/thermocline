"""ERDDAP griddap point queries (stub)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


class FetchError(Exception):
    pass


class NoData(Exception):
    pass


@dataclass(frozen=True)
class GridSource:
    dataset: str
    variables: tuple[str, ...]
    server: str
    resolution: float
    start: date
    end: date | None = None
    cells: int = 2
    days: int = 1
    extra_dims: str = ""
    lon360: bool = False


def build_url(src, lat, lon, day, **kw):
    raise NotImplementedError


def point_value(session, src, lat, lon, day, **kw):
    raise NotImplementedError

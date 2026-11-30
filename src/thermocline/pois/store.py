"""Reading and writing the ``poi`` table (columns: ``src/thermocline/schema.sql``)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence

KINDS = ("divespot", "wreck", "obstruction", "dive_shop")
MAX_FEATURES = 2000
MAX_SEARCH_RESULTS = 20

Bbox = tuple[float, float, float, float]  # west, south, east, north

_COLUMNS = ("kind", "name", "lat", "lon", "depth_m", "description", "url", "source", "source_ref")

_UPSERT = f"""
INSERT INTO poi ({", ".join(_COLUMNS)}) VALUES ({", ".join("?" * len(_COLUMNS))})
ON CONFLICT (source, source_ref) DO UPDATE SET
    kind = excluded.kind,
    name = excluded.name,
    lat = excluded.lat,
    lon = excluded.lon,
    depth_m = excluded.depth_m,
    description = excluded.description,
    url = excluded.url,
    fetched_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
"""


def upsert(conn: sqlite3.Connection, records: Iterable[dict]) -> int:
    """Insert or update records keyed by (source, source_ref). Returns the count written."""
    rows = [
        tuple((rec.get(c) or "") if c == "description" else rec.get(c) for c in _COLUMNS)
        for rec in records
    ]
    conn.executemany(_UPSERT, rows)
    conn.commit()
    return len(rows)


def query(
    conn: sqlite3.Connection,
    bbox: Bbox | None = None,
    kinds: Sequence[str] = (),
    q: str | None = None,
) -> list[sqlite3.Row]:
    where: list[str] = []
    params: list = []
    if bbox is not None:
        west, south, east, north = bbox
        where.append("lat BETWEEN ? AND ?")
        params += [south, north]
        if west <= east:
            where.append("lon BETWEEN ? AND ?")
            params += [west, east]
        else:  # the box crosses the antimeridian
            where.append("(lon >= ? OR lon <= ?)")
            params += [west, east]
    if kinds:
        where.append(f"kind IN ({', '.join('?' * len(kinds))})")
        params += list(kinds)
    if q:
        # instr() rather than LIKE so '%' and '_' in the query match literally.
        where.append("instr(lower(name), lower(?)) > 0")
        params.append(q)
        order = "instr(lower(name), lower(?)) = 1 DESC, length(name), name, id"
        params.append(q)
        limit = MAX_SEARCH_RESULTS
    else:
        order = "(name IS NULL OR name = '') ASC, id"
        limit = MAX_FEATURES
    sql = "SELECT * FROM poi"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += f" ORDER BY {order} LIMIT {limit}"
    return conn.execute(sql, params).fetchall()


def to_feature(row: sqlite3.Row) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [row["lon"], row["lat"]]},
        "properties": {
            "id": row["id"],
            "kind": row["kind"],
            "name": row["name"],
            "depth_m": row["depth_m"],
            "description": row["description"],
            "url": row["url"],
            "source": row["source"],
        },
    }

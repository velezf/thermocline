"""Which way a site faces open water, and how far (ADR 0050).

From OpenStreetMap's water polygons in OpenFreeMap's keyless vector tiles (the TileJSON the
map's water mask uses, ``WATER_TILES`` in ``static/js/map/watermask.js``, ADR 0046), only
the ``ocean`` class: lakes, rivers and ponds are not sea. The polygons are drawn into two
grids centred on the site, fine near it and coarse out to the cap, and a ray goes out every
``BEARING_STEP_DEG`` until it meets land. The distances (the fetch per bearing) are what is
stored (``site_exposure`` in ``schema.sql``); how wind or waves meet the site and the verbose
text are worked out from them.

Positions inside a grid are metres east and north of the site (an equirectangular
projection, close enough within the cap).
"""

from __future__ import annotations

import math
from collections import defaultdict

import requests

from ..ocean.erddap import FetchError
from . import mvt

TILEJSON_URL = "https://tiles.openfreemap.org/planet"
WATER_LAYER = "water"
SEA_CLASS = "ocean"

BEARING_STEP_DEG = 10
FETCH_CAP_M = 50_000  # "50+ km"
SNAP_M = 2_000  # a pin on land measures from the nearest sea this close
MIN_LAND_M = 100  # land narrower than this (a pier, a rock) does not stop a ray
NEAR_ZOOM, NEAR_RADIUS_M, NEAR_CELL_M = 12, 6_000, 20
FAR_ZOOM, FAR_CELL_M = 8, 250
FAR_RADIUS_M = FETCH_CAP_M + SNAP_M
FAR_SEA_CHECK_M = SNAP_M + 3_000  # no sea this close on the coarse grid: inland
# How wind or waves meet the site: the mean fetch within SECTOR_DEG of where they come from.
SECTOR_DEG = 20
OPEN_M = 20_000  # at least this: open water ("onshore")
SHELTERED_M = 3_000  # under this: land ("offshore"); between: "partial"
LAND_TEXT_M = 2_000  # "Land within 2 km"
MOVED_M = 100  # a site moved farther than this gets its exposure worked out again
INLAND_KINDS = frozenset({"spring", "quarry"})
TRADES_MAX_LAT = 25  # the trade-wind belt, for the text's last sentence
TRADES_FROM = {"north": 67.5, "south": 112.5}  # ENE north of the equator, ESE south

INLAND_TEXT = "Inland water: no sea forecast applies."
KIND_SOURCE = "site kind"  # the source of an exposure decided by the site's kind alone
SOURCE = (
    f"OpenStreetMap water polygons (OpenFreeMap vector tiles): zoom {NEAR_ZOOM} within "
    f"{NEAR_RADIUS_M // 1000} km, zoom {FAR_ZOOM} to {FETCH_CAP_M // 1000} km"
)
M_PER_DEG = 111_320.0

COMPASS16 = (
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
)  # fmt: skip
NAMES8 = (
    "north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west",
)  # fmt: skip


def compass16(deg: float) -> str:
    return COMPASS16[int((deg % 360) / 22.5 + 0.5) % 16]


def name8(deg: float) -> str:
    return NAMES8[int((deg % 360) / 45 + 0.5) % 8]


def to_lonlat(lat0: float, lon0: float, east_m: float, north_m: float) -> tuple[float, float]:
    """(lon, lat) of a point ``east_m``, ``north_m`` from (lat0, lon0)."""
    return (
        lon0 + east_m / (M_PER_DEG * math.cos(math.radians(lat0))),
        lat0 + north_m / M_PER_DEG,
    )


def tile_lonlat(z: int, x: int, y: int, extent: int, px: float, py: float) -> tuple[float, float]:
    """(lon, lat) of a point in tile (z, x, y)'s own coordinates (0..extent)."""
    n = 2**z
    lon = (x + px / extent) / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + py / extent) / n))))
    return lon, lat


def tiles_for(lat: float, lon: float, radius_m: float, zoom: int) -> list[tuple[int, int, int]]:
    """The (z, x, y) tiles covering ``radius_m`` round the point. ``x`` is not wrapped, so a
    box across the antimeridian keeps its longitudes continuous; fetch tile ``x % 2**z``."""
    n = 2**zoom
    dlat = radius_m / M_PER_DEG
    dlon = radius_m / (M_PER_DEG * math.cos(math.radians(lat)))

    def tile_y(la: float) -> int:
        la = max(-85.0511, min(85.0511, la))
        merc = math.asinh(math.tan(math.radians(la)))
        return min(n - 1, max(0, int((1 - merc / math.pi) / 2 * n)))

    def tile_x(lo: float) -> int:
        return math.floor((lo + 180.0) / 360.0 * n)

    xs = range(tile_x(lon - dlon), tile_x(lon + dlon) + 1)
    ys = range(tile_y(lat + dlat), tile_y(lat - dlat) + 1)
    return [(zoom, x, y) for x in xs for y in ys]


class WaterGrid:
    """Sea or not, cell by cell, in a square of ``2 * radius_m`` centred on (lat, lon)."""

    def __init__(self, lat: float, lon: float, radius_m: float, cell_m: float):
        self.lat, self.lon = lat, lon
        self.radius, self.cell = radius_m, cell_m
        self.size = math.ceil(2 * radius_m / cell_m)
        self.cells = bytearray(self.size * self.size)  # row 0 is the south edge
        self._m_per_deg_lon = M_PER_DEG * math.cos(math.radians(lat))

    def _grid_xy(self, lon: float, lat: float) -> tuple[float, float]:
        east = (lon - self.lon) * self._m_per_deg_lon
        north = (lat - self.lat) * M_PER_DEG
        return (east + self.radius) / self.cell, (north + self.radius) / self.cell

    def add_polygon(self, rings) -> None:
        """Fill one polygon given as rings of (lon, lat), even-odd (holes are land)."""
        self._fill([[self._grid_xy(lon, lat) for lon, lat in ring] for ring in rings])

    def add_tile(self, z: int, x: int, y: int, layer: mvt.Layer) -> None:
        """Fill the tile's sea polygons."""
        for feature in layer.features:
            if feature.properties.get("class") != SEA_CLASS:
                continue
            self._fill(
                [
                    [self._grid_xy(*tile_lonlat(z, x, y, layer.extent, px, py)) for px, py in ring]
                    for ring in feature.rings
                ]
            )

    def _fill(self, rings) -> None:
        size = self.size
        crossings: dict[int, list[float]] = defaultdict(list)
        for ring in rings:
            for k in range(len(ring)):
                x1, y1 = ring[k]
                x2, y2 = ring[(k + 1) % len(ring)]
                if y1 == y2:
                    continue
                if y1 > y2:
                    x1, y1, x2, y2 = x2, y2, x1, y1
                r0 = max(0, math.ceil(y1 - 0.5))
                r1 = min(size - 1, math.ceil(y2 - 0.5) - 1)
                if r0 > r1:
                    continue
                slope = (x2 - x1) / (y2 - y1)
                for r in range(r0, r1 + 1):
                    crossings[r].append(x1 + (r + 0.5 - y1) * slope)
        for r, xs in crossings.items():
            xs.sort()
            base = r * size
            for a, b in zip(xs[0::2], xs[1::2], strict=False):
                c0 = max(0, math.ceil(a - 0.5))
                c1 = min(size - 1, math.ceil(b - 0.5) - 1)
                if c0 <= c1:
                    self.cells[base + c0 : base + c1 + 1] = b"\x01" * (c1 - c0 + 1)

    def _index(self, east: float, north: float) -> int | None:
        c = math.floor((east + self.radius) / self.cell)
        r = math.floor((north + self.radius) / self.cell)
        if 0 <= c < self.size and 0 <= r < self.size:
            return r * self.size + c
        return None

    def contains(self, east: float, north: float) -> bool:
        return self._index(east, north) is not None

    def is_water(self, east: float, north: float) -> bool:
        i = self._index(east, north)
        return i is not None and self.cells[i] == 1

    def nearest_water(self, within_m: float) -> tuple[float, float] | None:
        """The centre of the sea cell nearest the site within ``within_m``, or None."""
        if self.is_water(0.0, 0.0):
            return 0.0, 0.0
        k = math.ceil(within_m / self.cell)
        centre = self.size / 2
        c0, r0 = math.floor(centre), math.floor(centre)
        best = None
        for r in range(max(0, r0 - k), min(self.size, r0 + k + 1)):
            north = (r + 0.5) * self.cell - self.radius
            row = r * self.size
            for c in range(max(0, c0 - k), min(self.size, c0 + k + 1)):
                if not self.cells[row + c]:
                    continue
                east = (c + 0.5) * self.cell - self.radius
                d = east * east + north * north
                if d <= within_m * within_m and (best is None or d < best[0]):
                    best = (d, east, north)
        return None if best is None else (best[1], best[2])


def _ray(grids: list[WaterGrid], start: tuple[float, float], bearing: float) -> float:
    dx, dy = math.sin(math.radians(bearing)), math.cos(math.radians(bearing))
    dist, land_from = 0.0, None
    while dist < FETCH_CAP_M:
        px, py = start[0] + dx * dist, start[1] + dy * dist
        grid = next((g for g in grids if g.contains(px, py)), None)
        if grid is None:
            break
        if grid.is_water(px, py):
            land_from = None
        else:
            if land_from is None:
                land_from = dist
            if dist - land_from + grid.cell >= MIN_LAND_M:
                return land_from
        dist += grid.cell
    return float(FETCH_CAP_M)


def fetch_profile(lat: float, lon: float, grids: list[WaterGrid]) -> list[float] | None:
    """Metres of sea along each bearing (0, 10, ... 350 degrees true), from the site or the
    nearest sea within ``SNAP_M``; None when there is no sea that close (inland). ``grids``
    go finest first; a ray uses the finest grid that covers where it is."""
    start = None
    for grid in grids:
        start = grid.nearest_water(SNAP_M)
        if start is not None:
            break
    if start is None:
        return None
    return [_ray(grids, start, b) for b in range(0, 360, BEARING_STEP_DEG)]


def _angle(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return min(d, 360 - d)


def sector_fetch(fetch: list[float], from_deg: float) -> float:
    """The mean fetch of the bearings within ``SECTOR_DEG`` of ``from_deg``."""
    step = 360 / len(fetch)
    near = [f for i, f in enumerate(fetch) if _angle(i * step, from_deg) <= SECTOR_DEG]
    return sum(near) / len(near)


def relation(fetch: list[float] | None, from_deg: float) -> str:
    """How wind or waves coming from ``from_deg`` meet the site: ``onshore`` (over open
    water), ``partial``, ``offshore`` (from land), or ``unknown`` without a profile."""
    if not fetch:
        return "unknown"
    mean = sector_fetch(fetch, from_deg)
    if mean >= OPEN_M:
        return "onshore"
    if mean < SHELTERED_M:
        return "offshore"
    return "partial"


def _runs(fetch: list[float], keep) -> list[list[int]]:
    """Runs of neighbouring bearings (indexes into ``fetch``, clockwise) whose fetch passes
    ``keep``; one run of every index when all do."""
    n = len(fetch)
    flags = [keep(f) for f in fetch]
    if all(flags):
        return [list(range(n))]
    first_out = flags.index(False)
    runs: list[list[int]] = []
    run: list[int] = []
    for k in range(1, n + 1):  # ends on first_out, which closes any open run
        i = (first_out + k) % n
        if flags[i]:
            run.append(i)
        elif run:
            runs.append(run)
            run = []
    return runs


def _arc(run: list[int], step: float) -> tuple[float, float]:
    """A run as (first, last) bearing going clockwise; ``last`` may pass 360."""
    return run[0] * step, run[0] * step + (len(run) - 1) * step


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _facing(arc: tuple[float, float]) -> str:
    start, end = arc
    width = end - start
    if width < 67.5:
        return name8((start + end) / 2)
    a, b = name8(start + width / 4), name8(end - width / 4)
    return a if a == b else f"{a} to {b}"


def _spans(arcs: list[tuple[float, float]]) -> str:
    return _join(
        [
            f"to the {compass16(a)}" if a == b else f"from {compass16(a)} to {compass16(b)}"
            for a, b in arcs
        ]
    )


def _reach(metres: float) -> str:
    """The distance as text: "50+ km" at the cap, else rounded down to tens of km."""
    km = FETCH_CAP_M // 1000 if metres >= FETCH_CAP_M else int(metres // 10_000) * 10
    return f"{km}+ km"


def _open_sentence(fetch: list[float]) -> str:
    """Where the site faces open water (``OPEN_M`` or more, the limit that makes a wind
    onshore), else where it opens up most."""
    step = 360 / len(fetch)
    runs = _runs(fetch, lambda f: f >= OPEN_M)
    if len(runs) == 1 and len(runs[0]) == len(fetch):
        return f"Open water all round: {_reach(min(fetch))} in every direction."
    if runs:
        arcs = [_arc(r, step) for r in runs]
        widest = max(arcs, key=lambda a: a[1] - a[0])
        reach = min(fetch[i] for r in runs for i in r)
        return f"Faces {_facing(widest)}: open water for {_reach(reach)} {_spans(arcs)}."
    top = max(fetch)
    if top >= LAND_TEXT_M:
        arcs = [_arc(r, step) for r in _runs(fetch, lambda f: f >= 0.8 * top)]
        widest = max(arcs, key=lambda a: a[1] - a[0])
        return (
            f"Faces {_facing(widest)}: open water for up to {round(top / 1000)} km {_spans(arcs)}."
        )
    return f"Enclosed water: land within {LAND_TEXT_M // 1000} km all round."


def _land_clause(fetch: list[float]) -> str:
    """ "Land within 2 km to the ...", naming the eight-point directions it lies in."""
    if max(fetch) < LAND_TEXT_M:
        return ""  # enclosed: already said
    step = 360 / len(fetch)
    names: list[str] = []
    for run in _runs(fetch, lambda f: f < LAND_TEXT_M):
        start, end = _arc(run, step)
        inside = [d for d in range(0, 720, 45) if start <= d <= end]
        for d in inside or [(start + end) / 2]:
            if name8(d) not in names:
                names.append(name8(d))
    if not names:
        return ""
    km = LAND_TEXT_M // 1000
    if len(names) > 4:
        return f"Land within {km} km from the {names[0]} round to the {names[-1]}"
    return f"Land within {km} km to the {_join(names)}"


TRADES_VERBS = {
    "onshore": "blow onshore",
    "partial": "are partly sheltered",
    "offshore": "blow offshore",
}


def describe(fetch: list[float], lat: float) -> str:
    """The exposure in words: where the site faces open water, the land close by, and how
    the usual trade winds meet it (in the trade-wind belt)."""
    sentences = [_open_sentence(fetch)]
    land = _land_clause(fetch)
    trades = ""
    if abs(lat) <= TRADES_MAX_LAT:
        frm = TRADES_FROM["north" if lat >= 0 else "south"]
        rel = relation(fetch, frm)
        trades = f"the usual trade winds (from the {compass16(frm)}) {TRADES_VERBS[rel]} here"
        if land and rel == "offshore":  # the land is why
            land, trades = f"{land}, so {trades}", ""
    if land:
        sentences.append(land + ".")
    if trades:
        sentences.append(trades[0].upper() + trades[1:] + ".")
    return " ".join(sentences)


def _grid_from_tiles(lat, lon, radius_m, cell_m, zoom, get_tile) -> WaterGrid:
    grid = WaterGrid(lat, lon, radius_m, cell_m)
    for z, x, y in tiles_for(lat, lon, radius_m, zoom):
        data = get_tile(z, x % 2**z, y)
        try:
            layer = mvt.read_layer(data, WATER_LAYER)
        except ValueError as exc:
            raise FetchError(f"OpenFreeMap tile {z}/{x % 2**z}/{y}: {exc}") from exc
        grid.add_tile(z, x, y, layer)
    return grid


def compute(lat: float, lon: float, kind: str, get_tile) -> dict:
    """``{inland, fetch_m, source}`` for a site. ``get_tile(z, x, y)`` returns a tile's bytes
    or raises ``OceanDataError``. Springs and quarries are inland without asking for tiles;
    so is a site with no sea near it on the coarse tiles (the fine ones are then skipped)."""
    if kind in INLAND_KINDS:
        return {"inland": True, "fetch_m": [], "source": f"{KIND_SOURCE} '{kind}'"}
    far = _grid_from_tiles(lat, lon, FAR_RADIUS_M, FAR_CELL_M, FAR_ZOOM, get_tile)
    if far.nearest_water(FAR_SEA_CHECK_M) is None:
        return {"inland": True, "fetch_m": [], "source": SOURCE}
    near = _grid_from_tiles(lat, lon, NEAR_RADIUS_M, NEAR_CELL_M, NEAR_ZOOM, get_tile)
    fetch = fetch_profile(lat, lon, [near, far])
    if fetch is None:
        return {"inland": True, "fetch_m": [], "source": SOURCE}
    return {"inland": False, "fetch_m": [round(f) for f in fetch], "source": SOURCE}


def tile_reader(session, timeout: float = 30):
    """``get_tile(z, x, y)`` over HTTP: reads OpenFreeMap's TileJSON once for the tile URL."""
    template: list[str] = []

    def get(url: str):
        try:
            return session.get(url, timeout=timeout)
        except requests.RequestException as exc:
            raise FetchError(f"OpenFreeMap: {type(exc).__name__}", url) from exc

    def get_tile(z: int, x: int, y: int) -> bytes:
        if not template:
            resp = get(TILEJSON_URL)
            try:
                if resp.status_code != 200:
                    raise ValueError(f"HTTP {resp.status_code}")
                template.append(resp.json()["tiles"][0])
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise FetchError(f"OpenFreeMap TileJSON: {exc}", TILEJSON_URL) from exc
        url = template[0].replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))
        resp = get(url)
        if resp.status_code != 200:
            raise FetchError(f"OpenFreeMap tile {z}/{x}/{y}: HTTP {resp.status_code}", url)
        return resp.content

    return get_tile

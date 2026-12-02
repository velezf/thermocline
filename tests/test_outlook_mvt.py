"""The small Mapbox Vector Tile reader the outlook's exposure uses (ADR 0050)."""

from __future__ import annotations

from pathlib import Path

import pytest

from thermocline.outlook import mvt

TILES = Path(__file__).parent / "fixtures" / "outlook" / "tiles"


# --- a tiny encoder, enough to build test tiles (MVT 2.1: protobuf + geometry commands) ---


def varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def field(num: int, payload: bytes | int) -> bytes:
    if isinstance(payload, int):
        return varint(num << 3) + varint(payload)
    return varint(num << 3 | 2) + varint(len(payload)) + payload


def zigzag(n: int) -> int:
    return (n << 1) ^ (n >> 31)


def polygon(rings) -> bytes:
    ints, x, y = [], 0, 0
    for ring in rings:
        (x0, y0), rest = ring[0], ring[1:]
        ints += [1 | 1 << 3, zigzag(x0 - x), zigzag(y0 - y)]
        x, y = x0, y0
        ints.append(2 | len(rest) << 3)
        for px, py in rest:
            ints += [zigzag(px - x), zigzag(py - y)]
            x, y = px, py
        ints.append(7 | 1 << 3)
    return b"".join(varint(i) for i in ints)


def feature(rings, tags=(), kind=3) -> bytes:
    return field(2, b"".join(varint(t) for t in tags)) + field(3, kind) + field(4, polygon(rings))


def string_value(s: str) -> bytes:
    return field(1, s.encode())


def layer(name, features, keys=(), values=(), extent=4096) -> bytes:
    return (
        field(15, 2)
        + field(1, name.encode())
        + b"".join(field(2, f) for f in features)
        + b"".join(field(3, k.encode()) for k in keys)
        + b"".join(field(4, string_value(v)) for v in values)
        + field(5, extent)
    )


def tile(*layers) -> bytes:
    return b"".join(field(3, x) for x in layers)


SQUARE = [(0, 0), (100, 0), (100, 100), (0, 100)]
HOLE = [(40, 40), (40, 60), (60, 60), (60, 40)]


def test_reads_a_layers_polygons_with_their_properties():
    data = tile(
        layer("landuse", [feature([SQUARE])]),
        layer("water", [feature([SQUARE], tags=(0, 0))], keys=("class",), values=("ocean",)),
    )
    water = mvt.read_layer(data, "water")
    assert water.extent == 4096
    assert len(water.features) == 1
    f = water.features[0]
    assert f.properties == {"class": "ocean"}
    assert f.rings == [SQUARE]


def test_a_polygon_with_a_hole_has_both_rings():
    data = tile(layer("water", [feature([SQUARE, HOLE])]))
    (f,) = mvt.read_layer(data, "water").features
    assert f.rings == [SQUARE, HOLE]


def test_a_missing_layer_reads_as_empty():
    data = tile(layer("landuse", [feature([SQUARE])]))
    assert mvt.read_layer(data, "water").features == []
    assert mvt.read_layer(b"", "water").features == []


def test_lines_and_points_are_skipped():
    data = tile(layer("water", [feature([SQUARE], kind=2), feature([SQUARE], kind=3)]))
    assert len(mvt.read_layer(data, "water").features) == 1


def test_a_truncated_tile_is_an_error():
    data = tile(layer("water", [feature([SQUARE])]))
    with pytest.raises(ValueError):
        mvt.read_layer(data[:-7], "water")


def test_a_recorded_openfreemap_tile_has_ocean_and_lakes():
    data = (TILES / "12-1271-1908.pbf").read_bytes()
    water = mvt.read_layer(data, "water")
    classes = {f.properties.get("class") for f in water.features}
    assert {"ocean", "lake"} <= classes
    ocean = next(f for f in water.features if f.properties.get("class") == "ocean")
    xs = [x for ring in ocean.rings for x, _ in ring]
    # Coordinates are in tile units (0..extent), with a small buffer either side.
    assert -512 <= min(xs) and max(xs) <= water.extent + 512

"""A small Mapbox Vector Tile reader: one layer's polygons and their properties (ADR 0050).

A tile is protobuf (https://github.com/mapbox/vector-tile-spec, version 2.1): a ``Tile`` holds
``layers`` (field 3); a layer has a ``name`` (1), ``features`` (2), ``keys`` (3), ``values``
(4) and an ``extent`` (5); a feature has ``tags`` (2, packed key/value indexes), a geometry
``type`` (3; 3 = polygon) and its ``geometry`` (4, packed commands: MoveTo, LineTo, ClosePath
with zigzag-encoded deltas). Only what the exposure needs is read; anything malformed raises
``ValueError``.
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass, field

POLYGON = 3
MOVE_TO, LINE_TO, CLOSE_PATH = 1, 2, 7


@dataclass
class Feature:
    properties: dict
    rings: list[list[tuple[int, int]]]  # tile coordinates (0..extent, plus a buffer)


@dataclass
class Layer:
    name: str
    extent: int = 4096
    features: list[Feature] = field(default_factory=list)


def _varint(buf: bytes, i: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        if i >= len(buf):
            raise ValueError("not a vector tile: truncated varint")
        byte = buf[i]
        i += 1
        result |= (byte & 0x7F) << shift
        if byte < 0x80:
            return result, i
        shift += 7
        if shift > 63:
            raise ValueError("not a vector tile: varint too long")


def _fields(buf: bytes) -> Iterator[tuple[int, int, bytes | int]]:
    """(field number, wire type, value) for each field of a message."""
    i = 0
    while i < len(buf):
        key, i = _varint(buf, i)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, i = _varint(buf, i)
        elif wire == 2:
            size, i = _varint(buf, i)
            if i + size > len(buf):
                raise ValueError("not a vector tile: truncated field")
            value, i = buf[i : i + size], i + size
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            if i + size > len(buf):
                raise ValueError("not a vector tile: truncated field")
            value, i = buf[i : i + size], i + size
        else:
            raise ValueError(f"not a vector tile: wire type {wire}")
        yield number, wire, value


def _packed(buf: bytes) -> list[int]:
    out, i = [], 0
    while i < len(buf):
        value, i = _varint(buf, i)
        out.append(value)
    return out


def _unzigzag(n: int) -> int:
    return (n >> 1) ^ -(n & 1)


def _value(buf: bytes):
    """A layer value: string (1), float (2), double (3), int (4), uint (5), sint (6), bool (7)."""
    for number, _wire, value in _fields(buf):
        if number == 1:
            return value.decode("utf-8", "replace")
        if number == 2:
            return struct.unpack("<f", value)[0]
        if number == 3:
            return struct.unpack("<d", value)[0]
        if number in (4, 5):
            return value
        if number == 6:
            return _unzigzag(value)
        if number == 7:
            return bool(value)
    return None


def _rings(commands: list[int]) -> list[list[tuple[int, int]]]:
    rings: list[list[tuple[int, int]]] = []
    ring: list[tuple[int, int]] = []
    x = y = i = 0
    while i < len(commands):
        command, count = commands[i] & 7, commands[i] >> 3
        i += 1
        if command == CLOSE_PATH:
            if ring:
                rings.append(ring)
            ring = []
            continue
        if command not in (MOVE_TO, LINE_TO) or i + 2 * count > len(commands):
            raise ValueError("not a vector tile: bad geometry")
        for _ in range(count):
            x += _unzigzag(commands[i])
            y += _unzigzag(commands[i + 1])
            i += 2
            if command == MOVE_TO and ring:
                rings.append(ring)
                ring = []
            ring.append((x, y))
    if ring:
        rings.append(ring)
    return rings


def read_layer(data: bytes, name: str) -> Layer:
    """The polygons of the layer called ``name`` (an empty layer if the tile has none)."""
    for number, wire, raw in _fields(data):
        if number != 3 or wire != 2:
            continue
        parts = list(_fields(raw))
        layer_name = next((v for n, _w, v in parts if n == 1), b"")
        if layer_name.decode("utf-8", "replace") != name:
            continue
        layer = Layer(name=name)
        keys = [v.decode("utf-8", "replace") for n, _w, v in parts if n == 3]
        values = [_value(v) for n, _w, v in parts if n == 4]
        for n, _w, v in parts:
            if n == 5:
                layer.extent = v
        for n, _w, raw_feature in parts:
            if n != 2:
                continue
            tags, kind, geometry = [], None, []
            for fn, _fw, fv in _fields(raw_feature):
                if fn == 2:
                    tags = _packed(fv)
                elif fn == 3:
                    kind = fv
                elif fn == 4:
                    geometry = _packed(fv)
            if kind != POLYGON:
                continue
            try:
                props = {keys[tags[k]]: values[tags[k + 1]] for k in range(0, len(tags) - 1, 2)}
            except IndexError as exc:
                raise ValueError("not a vector tile: bad tags") from exc
            layer.features.append(Feature(properties=props, rings=_rings(geometry)))
        return layer
    return Layer(name=name)

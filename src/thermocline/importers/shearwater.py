"""Reading a Shearwater Cloud "export whole database" SQLite file (no libdivecomputer here)."""

from __future__ import annotations


class NotShearwaterCloudDB(Exception):
    """The file is not a Shearwater Cloud database export."""


class CorruptLog(Exception):
    """A dive's stored log cannot be decoded."""


def decompress_log(blob: bytes) -> bytes:
    raise NotImplementedError


def final_record_offset(log: bytes) -> int | None:
    raise NotImplementedError


def log_identity(log: bytes):
    raise NotImplementedError


def read_cloud_db(path):
    raise NotImplementedError

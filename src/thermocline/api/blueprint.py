"""The blueprint plus shared helpers: JSON errors, row conversion, body validation."""

from __future__ import annotations

import math
import sqlite3
from typing import Any

from flask import Blueprint, jsonify, request
from werkzeug.exceptions import HTTPException

bp = Blueprint("api", __name__, url_prefix="/api")

UTC_NOW_SQL = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400, **extra: Any):
        super().__init__(message)
        self.message = message
        self.status = status
        self.extra = extra


@bp.errorhandler(ApiError)
def _api_error(exc: ApiError):
    return jsonify({"error": exc.message, **exc.extra}), exc.status


@bp.errorhandler(HTTPException)
def _http_error(exc: HTTPException):
    return jsonify({"error": exc.description or exc.name}), exc.code


def row_dict(row: sqlite3.Row | None) -> dict | None:
    return None if row is None else dict(row)


def json_body() -> dict:
    """The request body as a JSON object, or a 400."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ApiError("request body must be a JSON object")
    return body


def reject_unknown(body: dict, allowed: set[str] | frozenset[str]) -> None:
    unknown = sorted(set(body) - set(allowed))
    if unknown:
        raise ApiError(f"unknown field(s): {', '.join(unknown)}")


def is_number(v: Any) -> bool:
    """A finite JSON number (bools, NaN and infinities are not)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def query_float(name: str, default: float | None = None) -> float:
    raw = request.args.get(name)
    if raw is None or raw == "":
        if default is None:
            raise ApiError(f"query parameter {name} is required")
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ApiError(f"query parameter {name} must be a number") from None
    if not math.isfinite(value):
        raise ApiError(f"query parameter {name} must be a finite number")
    return value


def query_int(name: str) -> int | None:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except ValueError:
        raise ApiError(f"query parameter {name} must be an integer") from None

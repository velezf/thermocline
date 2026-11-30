"""HTTP routes for ocean layers and conditions (contract: docs/api.md)."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

from flask import Blueprint, jsonify, request

from .layers import build_layers

bp = Blueprint("ocean", __name__)

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class BadRequest(ValueError):
    pass


def utc_today() -> date:
    return datetime.now(UTC).date()


def parse_date(value: str | None) -> date | None:
    if value is None or value == "":
        return None
    if not _DATE.match(value):
        raise BadRequest("date must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise BadRequest("date must be YYYY-MM-DD") from exc


def error(message: str, status: int):
    return jsonify({"error": message}), status


@bp.errorhandler(BadRequest)
def _bad_request(exc: BadRequest):
    return error(str(exc), 400)


@bp.get("/api/layers")
def layers():
    requested = parse_date(request.args.get("date"))
    return jsonify(build_layers(requested, today=utc_today()))

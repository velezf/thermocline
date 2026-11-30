"""GET /api/geocode and GET /api/reverse (Nominatim, server-side)."""

from __future__ import annotations

from flask import current_app, jsonify, request

from .blueprint import ApiError, bp, query_float
from .nominatim import NominatimError, get_nominatim

MAX_QUERY_LEN = 256


def _require_network() -> None:
    if not current_app.config.get("NETWORK_ENABLED", True):
        raise ApiError("network disabled", 503)


@bp.get("/geocode")
def geocode():
    q = " ".join(request.args.get("q", "").split())
    if not q:
        raise ApiError("query parameter q is required")
    if len(q) > MAX_QUERY_LEN:
        raise ApiError(f"q must be at most {MAX_QUERY_LEN} characters")
    _require_network()
    try:
        return jsonify(get_nominatim().search(q))
    except NominatimError as exc:
        raise ApiError(f"geocoder unavailable: {exc}", 502) from exc


@bp.get("/reverse")
def reverse():
    lat, lon = query_float("lat"), query_float("lon")
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise ApiError("lat/lon out of range")
    _require_network()
    try:
        return jsonify(get_nominatim().reverse(lat, lon))
    except NominatimError as exc:
        raise ApiError(f"geocoder unavailable: {exc}", 502) from exc

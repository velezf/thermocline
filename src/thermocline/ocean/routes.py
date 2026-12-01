"""HTTP routes for ocean layers and conditions (contract: docs/api.md)."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

from flask import Blueprint, current_app, jsonify, request

from ..db import get_db
from . import particles
from .conditions import compute_conditions
from .erddap import OceanDataError
from .layers import build_layers
from .store import capture, dive_place, http_session, load_snapshot, request_delay, utc_now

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


def copernicus_login(app) -> tuple[str, str] | None:
    """The Copernicus Marine username and password from the config (``.env``), if both are set."""
    user = app.config.get("COPERNICUSMARINE_SERVICE_USERNAME")
    password = app.config.get("COPERNICUSMARINE_SERVICE_PASSWORD")
    return (user, password) if user and password else None


@bp.get("/api/layers")
def layers():
    requested = parse_date(request.args.get("date"))
    app = current_app._get_current_object()
    return jsonify(
        build_layers(
            requested,
            today=utc_today(),
            now=particles.utc_now(),
            currents=copernicus_login(app) is not None,
        )
    )


@bp.get("/api/particles/<field>")
def particle_field(field: str):
    """A gridded vector field for the map's particles (docs/api.md, ADR 0044)."""
    src = particles.FIELDS.get(field)
    if src is None:
        return error(f"unknown field {field!r}", 404)
    day = parse_date(request.args.get("date"))
    bbox = None
    if src.regional:
        try:
            bbox = particles.parse_region(request.args.get("bbox"))
        except particles.RegionError as exc:
            return error(str(exc), 400)
    if not network_enabled():
        return error("network disabled", 503)
    app = current_app._get_current_object()
    login = copernicus_login(app) if src.kind == "cmems" else None
    if src.kind == "cmems" and login is None:
        return error("Copernicus Marine login not set (COPERNICUSMARINE_SERVICE_* in .env)", 409)
    when = particles.when_for(src, day, particles.utc_now())
    if src.kind == "cmems":
        opener = app.config.get("OCEAN_CMEMS_OPEN") or particles.open_cmems
        user, password = login

        def compute():
            return particles.fetch_regional(src, when, bbox, opener, username=user, password=password)
    else:

        def compute():
            return particles.fetch_field(src, when, http_session(app))

    try:
        payload = app.extensions["ocean_particles"].get((src.id, when.isoformat(), bbox), compute)
    except OceanDataError as exc:
        return error(exc.reason, 502)
    except Exception as exc:  # noqa: BLE001 - the toolbox raises its own types; report, never its secrets
        app.logger.warning("particles %s failed: %s", field, type(exc).__name__)
        return error(f"{src.id}: the data service failed ({type(exc).__name__})", 502)
    resp = jsonify(payload)
    resp.headers["Cache-Control"] = "private, max-age=600"
    return resp


def parse_coord(name: str, limit: float) -> float:
    raw = request.args.get(name)
    if raw is None or raw == "":
        raise BadRequest(f"{name} is required")
    try:
        value = float(raw)
    except ValueError as exc:
        raise BadRequest(f"{name} must be a number") from exc
    if not -limit <= value <= limit:
        raise BadRequest(f"{name} must be between -{limit:g} and {limit:g}")
    return value


def network_enabled() -> bool:
    return bool(current_app.config["NETWORK_ENABLED"])


@bp.get("/api/conditions")
def live_conditions():
    lat = parse_coord("lat", 90)
    lon = parse_coord("lon", 180)
    day = parse_date(request.args.get("date")) or utc_today() - timedelta(days=1)
    if not network_enabled():
        return error("network disabled", 503)
    app = current_app._get_current_object()
    cond = compute_conditions(
        lat, lon, day, session=http_session(app), delay=request_delay(app)
    )
    return jsonify({"dive_id": None, "captured_at": utc_now(), **cond})


@bp.post("/api/dives/<int:dive_id>/conditions")
def capture_dive_conditions(dive_id: int):
    conn = get_db()
    place = dive_place(conn, dive_id)
    if place is None:
        return error("dive not found", 404)
    if place["lat"] is None:
        return error("dive has no site", 409)
    if not network_enabled():
        return error("network disabled", 503)
    snapshot = capture(current_app._get_current_object(), conn, place)
    return jsonify(snapshot), 201


@bp.get("/api/dives/<int:dive_id>/conditions")
def stored_dive_conditions(dive_id: int):
    snapshot = load_snapshot(get_db(), dive_id)
    if snapshot is None:
        return error("no conditions snapshot for this dive", 404)
    return jsonify(snapshot)

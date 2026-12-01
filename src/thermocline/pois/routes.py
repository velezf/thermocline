"""HTTP routes for points of interest (contract: docs/api.md, Points of interest)."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from ..db import get_db
from . import fetch, store
from .bbox import BboxError, parse_bbox

bp = Blueprint("pois", __name__)


def _error(message: str, status: int):
    return jsonify({"error": message}), status


@bp.get("/api/pois")
def list_pois():
    q = (request.args.get("q") or "").strip() or None
    raw_bbox = request.args.get("bbox")
    if raw_bbox is None and q is None:
        return _error("bbox is required (or q for a name search)", 400)
    bbox = None
    if raw_bbox is not None:
        try:
            bbox = parse_bbox(raw_bbox)
        except BboxError as exc:
            return _error(str(exc), 400)
    kinds = [k.strip() for k in (request.args.get("kinds") or "").split(",") if k.strip()]
    unknown = sorted(set(kinds) - set(store.KINDS))
    if unknown:
        return _error(f"unknown kinds: {', '.join(unknown)}", 400)

    rows = store.query(get_db(), bbox=bbox, kinds=kinds, q=q)
    return jsonify({"type": "FeatureCollection", "features": [store.to_feature(r) for r in rows]})


@bp.post("/api/pois/fetch")
def fetch_pois():
    if not current_app.config.get("NETWORK_ENABLED"):
        return _error("network disabled", 503)
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("JSON body required", 400)
    raw_bbox = body.get("bbox")
    if not isinstance(raw_bbox, list):
        return _error("bbox must be a list [w, s, e, n]", 400)
    try:
        bbox, sources = fetch.validate(raw_bbox, body.get("sources"))
    except fetch.InvalidRequest as exc:
        return _error(str(exc), 400)

    fetched, errors, notes = fetch.run(get_db(), bbox, sources)
    result: dict = {"fetched": fetched}
    if errors:
        result["errors"] = errors
    if notes:
        result["notes"] = notes
    if not fetched:
        result["error"] = "all sources failed"
        return jsonify(result), 502
    return jsonify(result)

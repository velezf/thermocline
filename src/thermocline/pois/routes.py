"""HTTP routes for points of interest (contract: docs/api.md, Points of interest)."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from ..db import get_db
from . import store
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

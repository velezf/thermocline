"""/api/ais/* routes (contract: docs/api.md "Live ships")."""

from __future__ import annotations

import json

from flask import Blueprint, Response, current_app, request, stream_with_context

from .service import DEFAULT_MAX_AREA_DEG2, AisService, clamp_bbox, parse_bbox

bp = Blueprint("ais", __name__, url_prefix="/api/ais")

DEFAULT_HEARTBEAT_S = 15.0
DISABLED = {"error": "AIS disabled: set AISSTREAM_API_KEY"}


def _service() -> AisService:
    return current_app.extensions["ais"]


def _api_key() -> str | None:
    return current_app.config.get("AISSTREAM_API_KEY") or None


@bp.get("/status")
def status():
    return _service().status(enabled=_api_key() is not None)


@bp.post("/watch")
def watch():
    api_key = _api_key()
    if api_key is None:
        return DISABLED, 409
    body = request.get_json(silent=True)
    try:
        bbox = parse_bbox(body.get("bbox") if isinstance(body, dict) else None)
    except ValueError as exc:
        return {"error": str(exc)}, 400
    if not current_app.config.get("NETWORK_ENABLED"):
        return {"error": "network disabled"}, 503
    max_area = float(current_app.config.get("AIS_MAX_AREA_DEG2", DEFAULT_MAX_AREA_DEG2))
    service = _service()
    service.watch(clamp_bbox(bbox, max_area), api_key=api_key, start_relay=not current_app.testing)
    return service.status(enabled=True)


@bp.get("/vessels")
def vessels():
    bbox = None
    if request.args.get("bbox"):
        try:
            bbox = parse_bbox(request.args["bbox"])
        except ValueError as exc:
            return {"error": str(exc)}, 400
    if _api_key() is None:
        return {"type": "FeatureCollection", "features": []}
    return _service().store.feature_collection(bbox)


@bp.get("/stream")
def stream():
    """Server-sent events: the known vessels first, then every update as it arrives.

    Each client holds one server thread for as long as it is connected, so the server
    must be threaded (the Flask dev server is, by default)."""
    if _api_key() is None:
        return DISABLED, 409
    store = _service().store
    heartbeat = float(current_app.config.get("AIS_SSE_HEARTBEAT_S", DEFAULT_HEARTBEAT_S))
    sub = store.subscribe()
    snapshot = store.query()

    def events():
        try:
            yield "retry: 5000\n\n"
            for feature in snapshot:
                yield _event(feature)
            while True:
                feature = sub.get(timeout=heartbeat)
                yield ": heartbeat\n\n" if feature is None else _event(feature)
        finally:  # client went away (write failed) or the response was closed
            store.unsubscribe(sub)

    resp = Response(stream_with_context(events()), mimetype="text/event-stream")
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["X-Accel-Buffering"] = "no"
    resp.call_on_close(lambda: store.unsubscribe(sub))  # also when never iterated
    return resp


def _event(feature: dict) -> str:
    return f"event: vessel\ndata: {json.dumps(feature, separators=(',', ':'))}\n\n"

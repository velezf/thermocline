"""Live ships: aisstream.io relayed through the server (owner of /api/ais/*).

The browser never sees the API key: one server-side websocket (``relay.Relay``)
subscribes to the current watch area and feeds an in-memory ``store.VesselStore``;
the routes serve GeoJSON snapshots and a server-sent-events stream from it.

Optional config (defaults in brackets): ``AIS_MAX_AREA_DEG2`` [25], ``AIS_TTL_S``
[1800], ``AIS_QUEUE_SIZE`` [500 updates per SSE client], ``AIS_SSE_HEARTBEAT_S`` [15].
"""

from .routes import bp
from .service import AisService
from .store import DEFAULT_QUEUE_SIZE, DEFAULT_TTL_S, VesselStore


def init_app(app):
    store = VesselStore(
        ttl_s=float(app.config.get("AIS_TTL_S", DEFAULT_TTL_S)),
        queue_size=int(app.config.get("AIS_QUEUE_SIZE", DEFAULT_QUEUE_SIZE)),
    )
    app.extensions["ais"] = AisService(store)
    app.register_blueprint(bp)

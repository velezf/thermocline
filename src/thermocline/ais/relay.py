"""aisstream.io websocket relay: one upstream connection feeding the VesselStore.

Protocol (https://aisstream.io/documentation): connect to ``STREAM_URL``, send the
complete JSON subscription within 3 s, then read continuously. Frames are binary
UTF-8 JSON. The service has no SLA, so the relay reconnects with capped exponential
backoff plus jitter. A changed watch area reconnects with the new subscription
(debounced, so panning the map does not hammer the service).

The relay runs in a daemon thread with its own asyncio loop. ``connect`` is
injectable so tests drive it with a fake websocket. The API key is never logged.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import threading
import time
from collections.abc import Awaitable, Callable
from typing import Any

from .messages import MESSAGE_TYPES
from .store import Bbox, VesselStore

STREAM_URL = "wss://stream.aisstream.io/v0/stream"

log = logging.getLogger(__name__)


def subscription_message(api_key: str, bbox: Bbox) -> dict[str, Any]:
    """The subscription frame. Corners are ``[lat, lon]``; a bbox whose west edge is
    east of its east edge crosses the antimeridian and becomes two boxes."""
    west, south, east, north = bbox
    if west <= east:
        boxes = [[[south, west], [north, east]]]
    else:
        boxes = [[[south, west], [north, 180.0]], [[south, -180.0], [north, east]]]
    return {
        "APIKey": api_key,
        "BoundingBoxes": boxes,
        "FilterMessageTypes": list(MESSAGE_TYPES),
    }


def default_connect(url: str):
    from websockets.asyncio.client import connect

    # The service asks for permessage-deflate (the websockets default).
    return connect(url, compression="deflate", open_timeout=10, close_timeout=2)


class Relay:
    def __init__(
        self,
        api_key: str | None,
        store: VesselStore,
        *,
        connect: Callable[[str], Any] | None = None,
        url: str = STREAM_URL,
        backoff_initial: float = 1.0,
        backoff_max: float = 60.0,
        debounce_s: float = 1.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[], float] = random.random,
        clock: Callable[[], float] = time.time,
    ):
        if not api_key:
            raise ValueError("AISSTREAM_API_KEY is required")
        self._api_key = api_key
        self.store = store
        self.url = url
        self.backoff_initial = backoff_initial
        self.backoff_max = backoff_max
        self.debounce_s = debounce_s
        self._connect = connect or default_connect
        self._sleep = sleep
        self._jitter = jitter
        self._clock = clock

        self._lock = threading.Lock()
        self._bbox: Bbox | None = None
        self._generation = 0
        self._stopping = False
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self.connected = False
        # For the status (service.ship_state): when a ship message last arrived, the last
        # failure (redacted) and when the next attempt is due; all wall-clock seconds.
        self.last_message_at: float | None = None
        self.last_error: str | None = None
        self.retry_at: float | None = None

    # -- control (any thread) --------------------------------------------------

    @property
    def bbox(self) -> Bbox | None:
        return self._bbox

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def set_bbox(self, bbox: Bbox) -> None:
        with self._lock:
            self._bbox = tuple(bbox)
            self._generation += 1
        self._signal()

    def start(self) -> None:
        with self._lock:
            if self.running:
                return
            self._stopping = False
            self._thread = threading.Thread(
                target=lambda: asyncio.run(self.run()), name="ais-relay", daemon=True
            )
            self._thread.start()

    def request_stop(self) -> None:
        self._stopping = True
        self._signal()

    def stop(self, timeout: float = 5.0) -> None:
        self.request_stop()
        if self._thread is not None:
            self._thread.join(timeout)

    def _signal(self) -> None:
        loop, wake = self._loop, self._wake
        if loop is None or wake is None:
            return
        try:
            loop.call_soon_threadsafe(wake.set)
        except RuntimeError:  # loop already closed
            pass

    # -- the loop --------------------------------------------------------------

    async def run(self) -> None:
        self._wake = asyncio.Event()
        self._loop = asyncio.get_running_loop()
        backoff = self.backoff_initial
        try:
            while not self._stopping:
                with self._lock:
                    bbox, generation = self._bbox, self._generation
                if bbox is None:
                    await self._wait_for_wake()
                    continue
                outcome = await self._session(bbox, generation)
                if outcome == "stopped":
                    break
                if outcome == "changed":
                    if self.debounce_s > 0:
                        await self._sleep(self.debounce_s)
                    continue
                if outcome == "dropped":  # it was working: start the backoff over
                    backoff = self.backoff_initial
                await self._backoff(backoff + self._jitter())
                backoff = min(backoff * 2, self.backoff_max)
        finally:
            self.connected = False
            self._loop = None
            self._wake = None

    async def _session(self, bbox: Bbox, generation: int) -> str:
        """One connection. Returns "stopped", "changed" (new bbox), "dropped" (failed
        after receiving data) or "failed" (never got data)."""
        got_data = False
        recv_task: asyncio.Future | None = None
        wake_task: asyncio.Future | None = None
        try:
            async with self._connect(self.url) as ws:
                await ws.send(json.dumps(subscription_message(self._api_key, bbox)))
                self.connected = True
                self.last_error = None
                log.info("ais: connected, watching bbox %s", bbox)
                while True:
                    recv_task = recv_task or asyncio.ensure_future(ws.recv())
                    wake_task = wake_task or asyncio.ensure_future(self._wake.wait())
                    done, _ = await asyncio.wait(
                        {recv_task, wake_task}, return_when=asyncio.FIRST_COMPLETED
                    )
                    if wake_task in done:
                        wake_task = None
                        self._wake.clear()
                        if self._stopping:
                            return "stopped"
                        if self._generation != generation:
                            log.info("ais: watch area changed, resubscribing")
                            return "changed"
                    if recv_task in done:
                        frame = recv_task.result()
                        recv_task = None
                        got_data = True
                        self._handle(frame)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - any failure means reconnect
            self.last_error = self._redact(f"{type(exc).__name__}: {exc}")
            log.warning("ais: connection lost: %s", self.last_error)
            return "dropped" if got_data else "failed"
        finally:
            self.connected = False
            for task in (recv_task, wake_task):
                if task is not None and not task.done():
                    task.cancel()
        return "failed"  # pragma: no cover - the loop only exits by return/raise

    def _handle(self, frame: bytes | str) -> None:
        try:
            msg = json.loads(frame.decode("utf-8") if isinstance(frame, bytes) else frame)
        except (UnicodeDecodeError, ValueError):
            log.debug("ais: ignoring undecodable frame")
            return
        if not isinstance(msg, dict):
            return
        if "error" in msg:
            self.last_error = self._redact(str(msg["error"]))
            log.warning("ais: service error: %s", self.last_error)
            return
        if msg.get("MessageType") == "SubscriptionConfirmation":
            log.info("ais: subscription confirmed")
            return
        try:
            self.store.ingest(msg)
            self.last_message_at = self._clock()
        except Exception:  # one bad message must never stop the relay
            log.exception("ais: failed to apply message")

    async def _wait_for_wake(self) -> None:
        await self._wake.wait()
        self._wake.clear()

    async def _backoff(self, delay: float) -> None:
        """Sleep ``delay`` seconds; only a stop request cuts it short."""
        log.info("ais: reconnecting in %.1f s", delay)
        self.retry_at = self._clock() + delay
        sleep_task = asyncio.ensure_future(self._sleep(delay))
        try:
            while not sleep_task.done() and not self._stopping:
                wake_task = asyncio.ensure_future(self._wake.wait())
                await asyncio.wait({sleep_task, wake_task}, return_when=asyncio.FIRST_COMPLETED)
                if wake_task.done():
                    self._wake.clear()
                else:
                    wake_task.cancel()
        finally:
            sleep_task.cancel()
            self.retry_at = None

    def _redact(self, text: str) -> str:
        return text.replace(self._api_key, "***")

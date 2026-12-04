import asyncio
import json
import logging
import time
from pathlib import Path

import pytest

from thermocline.ais.messages import MESSAGE_TYPES
from thermocline.ais.relay import STREAM_URL, Relay, subscription_message
from thermocline.ais.store import VesselStore

FIXTURES = Path(__file__).parent / "fixtures" / "ais"
KEY = "test-key-not-real-0123456789"
KEYS_BBOX = (-80.5, 24.5, -80.0, 25.0)
MIAMI_BBOX = (-80.3, 25.5, -80.0, 26.0)


def raw(name):
    return (FIXTURES / name).read_bytes()  # the service sends binary frames


class FakeWebSocket:
    """Async websocket double: scripted incoming frames, records what is sent."""

    def __init__(self, frames=(), *, fail_after=None):
        self.frames = list(frames)
        self.fail_after = fail_after  # exception raised once the frames run out
        self.sent = []
        self.events = []
        self.closed = False

    async def send(self, data):
        self.events.append("send")
        self.sent.append(json.loads(data))

    async def recv(self):
        self.events.append("recv")
        if self.frames:
            return self.frames.pop(0)
        if self.fail_after is not None:
            raise self.fail_after
        await asyncio.Event().wait()  # idle connection: wait forever

    async def close(self):
        self.closed = True

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.close()


class FakeConnector:
    """Injectable ``connect(url)``: each call takes the next scripted outcome."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.urls = []
        self.sockets = []

    def __call__(self, url):
        self.urls.append(url)
        outcome = self.outcomes.pop(0) if self.outcomes else FakeWebSocket()
        if isinstance(outcome, Exception):
            raise outcome
        self.sockets.append(outcome)
        return outcome


class Sleeps:
    def __init__(self):
        self.delays = []

    async def __call__(self, delay):
        self.delays.append(delay)
        await asyncio.sleep(0)


def make_relay(connector, store=None, **kw):
    kw.setdefault("sleep", Sleeps())
    kw.setdefault("jitter", lambda: 0.0)
    kw.setdefault("debounce_s", 0)
    return Relay(KEY, store or VesselStore(), connect=connector, **kw)


async def until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("condition not reached")
        await asyncio.sleep(0.001)


async def drive(relay, scenario):
    """Run the relay's loop, play ``scenario``, then stop it cleanly."""
    task = asyncio.create_task(relay.run())
    try:
        await scenario()
    finally:
        relay.request_stop()
        await asyncio.wait_for(task, 2)


def test_subscription_message_content():
    assert subscription_message(KEY, KEYS_BBOX) == {
        "APIKey": KEY,
        "BoundingBoxes": [[[24.5, -80.5], [25.0, -80.0]]],
        "FilterMessageTypes": list(MESSAGE_TYPES),
    }
    assert set(MESSAGE_TYPES) == {
        "PositionReport",
        "StandardClassBPositionReport",
        "ExtendedClassBPositionReport",
        "ShipStaticData",
        "StaticDataReport",
    }


def test_subscription_splits_a_bbox_across_the_antimeridian():
    msg = subscription_message(KEY, (178.0, -19.0, -178.0, -16.0))
    assert msg["BoundingBoxes"] == [
        [[-19.0, 178.0], [-16.0, 180.0]],
        [[-19.0, -180.0], [-16.0, -178.0]],
    ]


def test_relay_subscribes_first_then_feeds_the_store():
    store = VesselStore()
    ws = FakeWebSocket([raw("subscription_confirmation.json"), raw("position_report.json")])
    connector = FakeConnector(ws)
    relay = make_relay(connector, store)
    relay.set_bbox(KEYS_BBOX)

    async def scenario():
        await until(lambda: store.count() == 1)
        assert relay.connected

    asyncio.run(drive(relay, scenario))
    assert connector.urls == [STREAM_URL]
    assert ws.events[0] == "send"
    assert ws.sent == [subscription_message(KEY, KEYS_BBOX)]
    assert ws.closed
    assert not relay.connected


def test_relay_waits_for_a_bbox_before_connecting():
    connector = FakeConnector()
    relay = make_relay(connector)

    async def scenario():
        await asyncio.sleep(0.02)
        assert connector.urls == []
        relay.set_bbox(KEYS_BBOX)
        await until(lambda: len(connector.sockets) == 1)

    asyncio.run(drive(relay, scenario))
    assert connector.sockets[0].sent[0]["BoundingBoxes"] == [[[24.5, -80.5], [25.0, -80.0]]]


def test_bbox_change_reconnects_with_the_new_subscription():
    first, second = FakeWebSocket(), FakeWebSocket()
    connector = FakeConnector(first, second)
    sleeps = Sleeps()
    relay = make_relay(connector, sleep=sleeps)
    relay.set_bbox(KEYS_BBOX)

    async def scenario():
        await until(lambda: first.sent)
        relay.set_bbox(MIAMI_BBOX)
        await until(lambda: second.sent)

    asyncio.run(drive(relay, scenario))
    assert first.closed
    assert first.sent == [subscription_message(KEY, KEYS_BBOX)]
    assert second.sent == [subscription_message(KEY, MIAMI_BBOX)]
    assert sleeps.delays == []  # a resubscribe is not a failure: no backoff


def test_bbox_changes_are_debounced():
    first, second = FakeWebSocket(), FakeWebSocket()
    connector = FakeConnector(first, second)
    sleeps = Sleeps()
    relay = make_relay(connector, sleep=sleeps, debounce_s=1.0)
    relay.set_bbox(KEYS_BBOX)

    async def scenario():
        await until(lambda: first.sent)
        relay.set_bbox((0, 0, 1, 1))
        relay.set_bbox(MIAMI_BBOX)
        await until(lambda: second.sent)

    asyncio.run(drive(relay, scenario))
    assert sleeps.delays == [1.0]
    assert second.sent == [subscription_message(KEY, MIAMI_BBOX)]
    assert len(connector.urls) == 2


def test_reconnects_with_capped_exponential_backoff():
    ws = FakeWebSocket()
    connector = FakeConnector(*[OSError("refused")] * 5, ws)
    sleeps = Sleeps()
    relay = make_relay(connector, sleep=sleeps, backoff_initial=1, backoff_max=5)
    relay.set_bbox(KEYS_BBOX)

    async def scenario():
        await until(lambda: ws.sent)

    asyncio.run(drive(relay, scenario))
    assert sleeps.delays == [1, 2, 4, 5, 5]
    assert len(connector.urls) == 6


def test_backoff_resets_after_a_working_connection():
    dropped = FakeWebSocket([raw("position_report.json")], fail_after=ConnectionError("eof"))
    last = FakeWebSocket()
    connector = FakeConnector(OSError("refused"), OSError("refused"), dropped, last)
    sleeps = Sleeps()
    relay = make_relay(connector, sleep=sleeps)
    relay.set_bbox(KEYS_BBOX)

    async def scenario():
        await until(lambda: last.sent)

    asyncio.run(drive(relay, scenario))
    assert sleeps.delays == [1, 2, 1]


def test_jitter_is_added_to_the_backoff():
    ws = FakeWebSocket()
    sleeps = Sleeps()
    relay = make_relay(FakeConnector(OSError("x"), ws), sleep=sleeps, jitter=lambda: 0.5)
    relay.set_bbox(KEYS_BBOX)
    asyncio.run(drive(relay, lambda: until(lambda: ws.sent)))
    assert sleeps.delays == [1.5]


def test_service_errors_and_garbage_do_not_kill_the_relay(caplog):
    store = VesselStore()
    ws = FakeWebSocket(
        [b'{"error": "Api Key Is Not Valid"}', b"\xff\xfe", raw("position_report.json")]
    )
    relay = make_relay(FakeConnector(ws), store)
    relay.set_bbox(KEYS_BBOX)
    with caplog.at_level(logging.DEBUG, logger="thermocline.ais"):
        asyncio.run(drive(relay, lambda: until(lambda: store.count() == 1)))
    assert "Api Key Is Not Valid" in caplog.text
    assert KEY not in caplog.text


def test_api_key_never_logged_on_failures(caplog):
    ws = FakeWebSocket()
    relay = make_relay(FakeConnector(OSError(f"boom {KEY}"), ws))
    relay.set_bbox(KEYS_BBOX)
    with caplog.at_level(logging.DEBUG, logger="thermocline.ais"):
        asyncio.run(drive(relay, lambda: until(lambda: ws.sent)))
    assert KEY not in caplog.text


def test_thread_start_and_clean_stop():
    store = VesselStore()
    ws = FakeWebSocket([raw("position_report.json")])
    relay = make_relay(FakeConnector(ws), store)
    relay.set_bbox(KEYS_BBOX)
    relay.start()
    relay.start()  # idempotent
    deadline = time.monotonic() + 2
    while store.count() == 0 and time.monotonic() < deadline:
        time.sleep(0.005)
    assert store.count() == 1
    assert relay.running
    relay.stop(timeout=2)
    assert not relay.running
    assert ws.closed
    assert not relay.connected


def test_set_bbox_from_another_thread_while_running():
    first, second = FakeWebSocket(), FakeWebSocket()
    relay = make_relay(FakeConnector(first, second))
    relay.set_bbox(KEYS_BBOX)
    relay.start()
    try:
        deadline = time.monotonic() + 2
        while not first.sent and time.monotonic() < deadline:
            time.sleep(0.005)
        relay.set_bbox(MIAMI_BBOX)
        while not second.sent and time.monotonic() < deadline:
            time.sleep(0.005)
    finally:
        relay.stop(timeout=2)
    assert second.sent == [subscription_message(KEY, MIAMI_BBOX)]
    assert relay.bbox == MIAMI_BBOX


@pytest.mark.parametrize("bad", [None, ""])
def test_relay_requires_a_key(bad):
    with pytest.raises(ValueError):
        Relay(bad, VesselStore())


# -- what the status reports: last ship message, last error, next retry ------------------


def test_relay_notes_when_the_last_ship_message_arrived():
    store = VesselStore()
    quiet = FakeWebSocket([raw("subscription_confirmation.json")])
    relay = make_relay(FakeConnector(quiet), store, clock=lambda: 1000.0)
    relay.set_bbox(KEYS_BBOX)

    async def confirmed_only():
        await until(lambda: quiet.events.count("recv") >= 2)
        assert relay.connected
        assert relay.last_message_at is None  # a confirmation is not a ship

    asyncio.run(drive(relay, confirmed_only))

    busy = FakeWebSocket([raw("subscription_confirmation.json"), raw("position_report.json")])
    relay = make_relay(FakeConnector(busy), store, clock=lambda: 1000.0)
    relay.set_bbox(KEYS_BBOX)
    asyncio.run(drive(relay, lambda: until(lambda: store.count() == 1)))
    assert relay.last_message_at == 1000.0


def test_relay_keeps_the_last_error_and_its_retry_time_until_a_connection_works():
    ws = FakeWebSocket()
    connector = FakeConnector(TimeoutError("timed out during opening handshake"), ws)
    seen = []
    holder = {}

    class Recording(Sleeps):
        async def __call__(self, delay):
            seen.append((holder["relay"].last_error, holder["relay"].retry_at))
            await super().__call__(delay)

    relay = holder["relay"] = make_relay(connector, sleep=Recording(), clock=lambda: 500.0)
    relay.set_bbox(KEYS_BBOX)
    asyncio.run(drive(relay, lambda: until(lambda: ws.sent)))

    assert seen == [("TimeoutError: timed out during opening handshake", 501.0)]
    assert relay.last_error is None and relay.retry_at is None  # it connected after


def test_relay_error_never_holds_the_key():
    ws = FakeWebSocket()
    seen = []
    holder = {}

    class Recording(Sleeps):
        async def __call__(self, delay):
            seen.append(holder["relay"].last_error)
            await super().__call__(delay)

    connector = FakeConnector(OSError(f"refused for {KEY}"), ws)
    relay = holder["relay"] = make_relay(connector, sleep=Recording())
    relay.set_bbox(KEYS_BBOX)
    asyncio.run(drive(relay, lambda: until(lambda: ws.sent)))
    assert seen and KEY not in seen[0]

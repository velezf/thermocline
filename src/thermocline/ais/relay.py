"""aisstream.io websocket relay."""

STREAM_URL = "wss://stream.aisstream.io/v0/stream"


def subscription_message(api_key, bbox):
    raise NotImplementedError


class Relay:
    def __init__(self, *a, **kw):
        raise NotImplementedError

"""POI source: wikidata (not yet implemented)."""

from __future__ import annotations

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
SPARQL_URL = "https://query.wikidata.org/sparql"


def build_query(bbox):
    raise NotImplementedError


def parse(payload, *args):
    raise NotImplementedError


def parse_depth(raw):
    raise NotImplementedError


def fetch(bbox, session, **kw):
    raise NotImplementedError

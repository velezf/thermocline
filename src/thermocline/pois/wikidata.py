"""Shipwrecks from Wikidata (instances of Q852190 "shipwreck" or its subclasses)."""

from __future__ import annotations

import re

from .http import request_json
from .store import Bbox

SPARQL_URL = "https://query.wikidata.org/sparql"
MAX_ROWS = 5000

_POINT = re.compile(r"Point\(\s*(-?[\d.eE+-]+)\s+(-?[\d.eE+-]+)\s*\)")
_QID = re.compile(r"^Q\d+$")


def build_query(bbox: Bbox) -> str:
    west, south, east, north = bbox
    return f"""SELECT ?item ?itemLabel ?itemDescription ?coord ?image ?article ?depth WHERE {{
  SERVICE wikibase:box {{
    ?item wdt:P625 ?coord .
    bd:serviceParam wikibase:cornerSouthWest "Point({west} {south})"^^geo:wktLiteral .
    bd:serviceParam wikibase:cornerNorthEast "Point({east} {north})"^^geo:wktLiteral .
  }}
  ?item wdt:P31/wdt:P279* wd:Q852190 .
  OPTIONAL {{ ?item wdt:P18 ?image . }}
  OPTIONAL {{ ?item p:P4511/psn:P4511/wikibase:quantityAmount ?depth . }}
  OPTIONAL {{
    ?article schema:about ?item ;
             schema:isPartOf <https://en.wikipedia.org/> .
  }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en,mul". }}
}}
LIMIT {MAX_ROWS}"""


def _value(binding: dict, var: str) -> str | None:
    cell = binding.get(var)
    return cell.get("value") if cell else None


def parse(payload: dict) -> list[dict]:
    """One record per item; extra rows (several images or coordinates) are ignored."""
    by_item: dict[str, dict] = {}
    for binding in payload.get("results", {}).get("bindings", []):
        item = _value(binding, "item") or ""
        qid = item.rsplit("/", 1)[-1]
        if not _QID.match(qid) or qid in by_item:
            continue
        point = _POINT.search(_value(binding, "coord") or "")
        if not point:
            continue
        lon, lat = float(point.group(1)), float(point.group(2))
        label = _value(binding, "itemLabel")
        description = [
            text
            for text in (
                _value(binding, "itemDescription"),
                _value(binding, "article"),
                _value(binding, "image"),
            )
            if text
        ]
        depth = _value(binding, "depth")
        try:
            depth_m = abs(float(depth)) if depth is not None else None
        except ValueError:
            depth_m = None
        by_item[qid] = {
            "kind": "wreck",
            "name": label if label and label != qid else None,
            "lat": lat,
            "lon": lon,
            "depth_m": depth_m,
            "description": "\n".join(description),
            "url": f"https://www.wikidata.org/wiki/{qid}",
            "source": "wikidata",
            "source_ref": qid,
        }
    return list(by_item.values())


def fetch(bbox: Bbox, session) -> list[dict]:
    payload = request_json(
        session,
        "GET",
        SPARQL_URL,
        params={"query": build_query(bbox), "format": "json"},
        headers={"Accept": "application/sparql-results+json"},
    )
    return parse(payload)

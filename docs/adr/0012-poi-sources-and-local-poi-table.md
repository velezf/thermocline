# 0012: Points of interest from OSM, NOAA ENC Direct and Wikidata, fetched on request into a local table

Status: accepted, 2026-11-29

## Decision

- Three open sources, each a module in `src/thermocline/pois/`: OpenStreetMap via the
  Overpass API (`osm.py`: dive spots, dive shops, wrecks tagged for diving), NOAA Office
  of Coast Survey wrecks and obstructions from ENC Direct (`noaa.py`, US waters), and
  Wikidata shipwrecks via SPARQL (`wikidata.py`).
- Fetching is explicit (`POST /api/pois/fetch` or `flask fetch-pois`) for a bbox; each
  source runs independently, so one failure is reported in `errors` and the others
  still land. Records upsert by `(source, source_ref)` into `poi`.
- `GET /api/pois` reads only the local table, never the network, so the map and the
  site picker's POI name search work offline and fast.
- NOAA ENC features have no stable id: `source_ref` is the kind plus the rounded
  position, and copies of the same feature charted in several cells or scale bands are
  merged within `MERGE_DISTANCE_M` (`noaa.py`), the more detailed approach band winning.
- All sources send the identifying `USER_AGENT` of `src/thermocline/pois/http.py`.

## Alternatives

- NOAA AWOIS / the `public_wrecks` map service: AWOIS is retired and the service
  returned an ArcGIS "could not access any server machines" error on 2026-11-29.
- Query sources live on every map pan: slow (Overpass and SPARQL can take tens of
  seconds), unfriendly to shared public services, and useless offline.
- Commercial dive-site databases: licences and keys for a private app; open data first.
- NOAA `OBJECTID` as the key: absent on the approach layers and not stable across
  rebuilds.

## Evidence

- ENC Direct verified live 2026-11-29: service list, layer ids and fields, paging, the
  HTTP-200 error body; `VALSOU` is metres (Spiegel Grove, ~60 ft least depth, has
  18.2-19.2). Fixtures `tests/fixtures/pois/noaa_*.json` were recorded live.
- Overpass and Wikidata were NOT verified live; their fixtures are handwritten to the
  documented formats, and the Wikidata depth property is unconfirmed.
- All of the above: `.claude/agent-notes/pois.md` ("Verified live vs NOT verified
  live", fixture provenance); `noaa.py` module docstring.
- Tests: `test_get_never_touches_network` (`tests/test_pois_api.py`);
  `test_one_failing_source_does_not_fail_the_others`,
  `test_refetch_updates_changed_fields_without_duplicates` (`tests/test_pois_fetch.py`);
  `test_noaa_fetch_pages_all_layers_and_merges_duplicate_charting`
  (`tests/test_pois_sources.py`).

## Consequences

- Most NOAA POIs are unnamed (`OBJNAM` mostly null), and coverage is US-only.
- Records that vanish upstream are never deleted; a NOAA feature whose charted position
  moves gets a new row and leaves the old one (pois notes, known limitations).
- A site created from a POI keeps the link (`site.poi_id`, ADR 0006).

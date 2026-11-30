# 0033: Sites carry an area and a country, filled from your nearest named site, else OpenStreetMap

Status: accepted, 2026-11-30

## Decision

- Each site has an `area` (the dive destination: "Key Largo", "Bonaire") and a `country`
  (`site` table in `src/thermocline/schema.sql`, added to existing logs at startup, ADR 0032).
  Sites group Country → Area → Site on the sites page (`/sites`, `site_groups` in
  `src/thermocline/logbook/sheet.py`).
- A new site, or one moved farther than `AREA_NEAR_M`, gets what the request left out from
  `place_for` in `src/thermocline/api/areas.py`:
  1. the nearest site within `AREA_NEAR_M` that has an area, so your own naming wins;
  2. else Nominatim (`Nominatim.place`, `accept-language=en`): the first of `AREA_KEYS` in
     `src/thermocline/api/nominatim.py` (municipality, city, town, island, village, ...),
     never county or state, and the country;
  3. else blank. A geocoder failure never blocks making the site.
- `POST /api/sites/area` sets one area on many sites (the sites page's **Set area** and an
  area's rename); `POST /api/sites/fill-areas` fills the blanks of existing sites, oldest
  first, so one named reef lends its area along a reef tract. Contract: `docs/api.md`.
- The area shows on the dive sheet, the map's site panel (and its edit form), picker search
  results and suggestions; the picker search and the logbook filter match area and country.

## Alternatives

- Country > State > City from the address: offshore reefs have no city, and a county such as
  Monroe County holds every Florida Key, so it cannot tell Key Largo from Key West.
- A separate area table with its own hierarchy: more schema for a two-level grouping; renaming
  an area is one update over its sites.
- Clustering sites by distance with no names: unstable as sites are added, and unnamed.
- Geocoding before the neighbour rule: would override your own area names with Nominatim's.

## Evidence

- Frank, 2026-11-30: "group dive locations ... some kind of country, city, site heirrachy ...
  i must have like 20 key alrgo dive sites and kinda the same for bonaire".
- Nominatim reverse (zoom 13), 2026-11-30: a Bonaire shore reef gave `municipality: Bonaire`
  (country "Nederland" without `accept-language`); a reef off Key Largo gave only the country;
  a point on Key Largo gave only Monroe County.
- Tests: `tests/test_api_site_areas.py`; `test_site_groups_country_then_area_then_site`;
  the sites page, sheet and filter tests in `tests/test_logbook_pages.py`; `areaRequest` in
  `tests/js/logbook/areas.test.js`; `matchSites` and `siteChanges` in `tests/js/map-ui/`.
- Headless Chrome on a copy of Frank's log (4 sites): Fill in missing areas gave Homestead
  Crater "Midway" and Lake Allure "Quarryville" and the two Key Largo reefs only "United
  States"; Set area named both "Key Largo"; a new site nearby then took "Key Largo" with no
  geocoder call; the picker's search for "key largo" listed both reefs.

## Consequences

- Offshore sites often need their area named once by hand; after that, neighbours inherit it.
- Area and country are not in the Subsurface export yet (Subsurface stores them as site
  taxonomy entries; the mapping is unverified).
- Filling many sites at once takes about a second per site that needs the geocoder.

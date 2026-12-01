# 0040: The Inbox search takes GPS coordinates and drops a new-site pin there

Status: accepted, 2026-12-01

## Decision

- When the Inbox search box holds coordinates, its one result is "Drop a pin at <lat>, <lon>".
  Enter, or clicking it, centres the map there (zoom 16 or closer) and opens the New site pin and
  form at exactly that point, as a click on the map does. Saving places the selected dives on the
  new site at those coordinates.
- `parseCoordinates` in `src/thermocline/static/js/map/search.js` recognises:
  - decimal degrees ("19.3378, -81.3919", "19.3378 -81.3919");
  - hemisphere letters before or after each number, in either order ("19.3378 N, 81.3919 W",
    "N19.3378 W81.3919");
  - degrees and decimal minutes, as GPS units and dive guides give them ("19° 20.268' N,
    81° 23.514' W");
  - degrees, minutes and seconds, as Google Maps copies them (`19°20'16.1"N 81°23'30.8"W`).
  Latitude comes first unless the letters say otherwise. A value off the globe, minutes or
  seconds of 60 or more, or two latitudes is not coordinates. Any text with other letters is a
  name to search for, as before.
- Coordinates are never sent to place search (`/api/geocode`, Nominatim, ADR 0008) or to the POI
  name search: they name a point, not a place. Enter on coordinates drops the pin even before the
  typing search has run.

## Alternatives

- Fly there without a pin: Frank asked for the pin "right where the coordinates i searched are",
  and a click would then be needed to drop it, a few metres off.
- Guess longitude-first input when the first number is out of latitude range: "-81.39, 19.34"
  would be read as a point in the Atlantic or rejected depending on the guess; letters make the
  order explicit.
- Accept decimal commas ("19,3378"): the comma already separates latitude from longitude.

## Evidence

- Frank, 2026-12-01: "trying to place 19.3378, -81.3919 for "holiday inn drop off" it should just
  drop of the site pin right where the coorindates i searched are."
- Tests: `tests/js/map-ui/search.test.mjs` (the four formats; letters in either order; what is
  not coordinates; the single result; coordinates never planned as a place search).
- Headless Chrome on a copy of Frank's log, `/inbox?dive=77`:
  - Typing "19.3378, -81.3919" showed only "Drop a pin at 19.3378, -81.3919". The only request
    made was the dive-spot layer's own map-view refresh, not a search.
  - Enter centred the map on 19.3378, -81.3919 at zoom 16 and opened the New site pin and form
    ("19.3378° N, 81.3919° W"), with no geocode request.
  - Saving it as "Holiday Inn drop off" stored a site at 19.3378, -81.3919 and placed dive #79
    on it.
  - "19° 20.268' N, 81° 23.514' W" gave the same point, and "molasses" still found the site.
  - No JS errors.

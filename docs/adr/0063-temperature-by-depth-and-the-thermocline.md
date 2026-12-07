# 0063: The dive page draws temperature by depth beside the profile, and marks the thermocline when there was one

Status: accepted, 2026-12-07

## Context

The front page (ADR 0062) draws an invented dive beside its temperature by depth, with a band
where the water turns cold. The dive page itself drew temperature only against time. Frank,
2026-12-07: "love the homepage but the logbook does not have this great temp thermocline
graphic I love it. It should be the next feature".

## Decision

- **A panel beside the profile, on the profile's own depth scale** (`profilechart.js`):
  temperature across, colder to the left, as a line coloured by its temperature (the
  theme's teal to amber, darkened for paper). The temperature-over-time line stays: it
  shows when, the panel shows where.
- **The curve** is `tempByDepth` in `static/js/logbook/thermocline.js`, whose constants are
  the authority for every number here:
  - one point per metre of depth (`BIN_M`): the mean of the readings there, blended with
    the metres directly above and below in proportion to the time spent in each;
  - a metre needs two readings (`MIN_BIN_SAMPLES`), and a curve three metres
    (`MIN_CURVE_BINS`), or no panel is drawn.
- **The first minute is left out** (`SETTLE_S`): the sensor starts at the air's temperature
  and takes a while to reach the water's. Two minutes was built first. Frank, 2026-12-07:
  "dropping the first two minutes might be aggressive ... usually there's a good amount of
  wading or surface faffing about before descent and even then surface to 30 m is probably
  like 3 minutes. Maybe cut the first 1 minute as a compromise."
- **A thermocline is marked only where the water has one:** it cools at least `MIN_DROP_C`
  within `MAX_THICK_M`, and the layer reaches up and down for as long as the water keeps
  cooling `EDGE_C_PER_M` or faster (`findThermocline`). A band crosses the profile and the
  panel at those depths.
- **One sentence under the chart** (`describeWater`) says where the layer was and the
  temperatures above and below it, or that there was none and how even the water was.
- **The panel's scale is never narrower than 2 °C or 4 °F,** so one step of the sensor in
  even water does not look like an event.
- **It is worked out in the browser** from the samples the page already embeds (ADR 0018).
  Nothing is stored and no route changes.
- **Hovering the profile** marks the same depth on the panel.
- **The time axis thins its ticks on a narrow plot** (`maxTimeTicks` in `buildProfile`): the
  panel takes room from it.
- **The front page says what the dive page now does,** and its drawings are named with
  `aria-label`, not an SVG `<title>`, which browsers show as a tooltip over the drawing.

## Alternatives

- **Leaving out the first two minutes:** covers more of the slow sensors (see Evidence), but
  it is most of a descent, and the top of the water is read then. In Frank's log it left
  three more dives with no curve and changed no dive's answer about a thermocline.
- **Leaving out nothing:** four more dives read as 2 °F apart, not 1 °F, from the air's
  warmth alone.
- **The descent's readings only, or the ascent's:** each lags one way. The mean over the
  dive is weighted by time, so the slow parts, where the sensor has caught up, count most.
- **The median in each metre:** readings come in whole degrees Fahrenheit, so a median
  moves in whole steps; the mean of a mixed metre lands between them.
- **A lower bar, such as 1 °C:** that is two steps of the sensor, and its lag alone can
  produce it.
- **An oceanographer's definition** (a fixed gradient, or the depth of the steepest one): made
  for instruments that read hundredths of a degree at rest. A dive computer reads whole
  degrees while moving.
- **A smooth curve through the points:** it would draw a layer the readings do not show.
- **Working it out on the server and storing it,** for the logbook list or search: nothing
  uses it yet.

## Evidence

- `tests/js/logbook/thermocline.test.js`, each failing before the code:
  - the curve: one point per metre, the first minute left out and the second kept, the
    mean and the blending, too few readings;
  - the layer: found in layered water; none in water that cools gently, in one step of
    the sensor, or with warmer water underneath; how far it reaches;
  - the sentence in both units, the panel's scale and the fewer time ticks.
- `tests/test_logbook_pages.py`: the legend names the panel; the chart module uses the
  thermocline module. `tests/test_front_page.py`: the drawings have a name and no tooltip.
- Frank's log, in aggregate (the development copy, 78 dives; ADR 0011 keeps the dives
  themselves out):
  - readings come every 10 s, in whole degrees Fahrenheit;
  - the first reading is warmer than the same depth later in the dive by 1 °F at the
    median, by 2 °F or more in 9 dives of 72, and by up to 6 °F;
  - it reaches the later value after 25 s at the median, 130 s at the third quartile and
    230 s at the ninth decile;
  - with the first minute left out, 76 dives give a curve: the module finds a
    thermocline in one, and says of the other 75 that the water stayed within 1 °F (66
    dives) or 2 °F (9 dives);
  - the same log at other values of `SETTLE_S`:

    | Left out | A curve | Thermocline | Within 1 °F | Within 2 °F |
    |---|---|---|---|---|
    | nothing | 76 | 1 | 62 | 13 |
    | one minute | 76 | 1 | 66 | 9 |
    | two minutes | 73 | 1 | 66 | 6 |

  - from two minutes to one, in the 73 dives with a curve at both: two went from "within
    1 °F" to "within 2 °F", none gained or lost a thermocline, and the warmest point of the
    curve rose by 0.55 °F at most (the median by nothing).
- Looked at in Chrome at 1280 px and at a phone's 390 px, on a scratch copy of that log
  with one invented layered dive added: the band and the sentence on the invented dive and
  on the real one, a nearly straight line and "No thermocline" on a warm-water dive.

## Consequences

- **Most warm-water dives say "No thermocline",** with a nearly straight line. That is what
  the water did.
- **A very short or very shallow dive has no panel.**
- **A minute does not cover every sensor:** in a quarter of the dives it took over two
  minutes. What is left of the air's warmth is averaged with the rest of the dive's
  readings at that depth; it has added a degree to a dive's range, and has not made a
  thermocline.
- **The thresholds suit a sensor that reads whole degrees Fahrenheit.** A computer that
  reads finer (Garmin, not started) may want them looked at again.
- **The combined view** draws the panel for each log, since it uses the same chart.
- **The page's "Water temp" range still includes the first, air-warmed reading.** A next
  step, if wanted.
- **Seen while checking, not part of this:** the app's top bar is wider than a phone's
  screen.

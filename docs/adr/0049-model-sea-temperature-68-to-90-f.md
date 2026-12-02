# 0049: The model sea temperature is coloured from 68 to 90 °F

Status: accepted, 2026-12-01. Supersedes the colour range in ADR 0047 (`range:0/32`); the rest
of ADR 0047 stands.

## Decision

- **The range.** The hourly Copernicus sea temperature layer (`sst_model`) uses the thermal
  colours over 68–90 °F, which is 20–32.2222 °C (`SST_MODEL_RANGE_C` in
  `ocean/layers.py`). The style's range and the legend's ends come from that one value.
  - Warm reef water now spans the colours.
  - Water colder than 68 °F takes the first colour, and the legend's left end says 68.
- **Imperial labels:** the legend reads "68 … 90 °F".
- **Metric labels:** a °C legend now shows at most one decimal ("20 … 32.2 °C"), not
  32.2222.
- **MUR is unchanged.** GIBS fixes its colour map at 0–32 °C (32–90 °F).

## Alternatives

- **Keep 0–32 °C** (32–90 °F): the Caribbean at about 27 °C (81 °F) was one yellow-orange.
- **20–32 °C exactly** (68–89.6 °F): its right end shows as "90 °F" anyway, but it isn't 90.
- **A range that follows the view:** colours would change meaning as the map moves, and the
  same colour would read differently on two days.

## Evidence

- Frank, 2026-12-01, to "narrow the hourly sea temperature's colour range … to about 20–32
  °C": "Yes on #2 and make those 'merica moves on it".
- Live, 2026-12-01:
  - The WMTS answered 200 for `STYLE=cmap:thermal,range:20/32.2222`.
  - Its `GetLegend` reported `valueMin` 20 and `valueMax` 32.2222, with the same 256 colours,
    so the legend's nine stops are unchanged.
  - One Caribbean tile at zoom 6 had 22 distinct colours at 0–32 °C and 57 at 20–32.2222 °C.
- Headless Chrome over Cuba and the Cayman Islands: the shallow, cooler water around Cuba and
  the Bahamas showed apart from the warmer open Caribbean. The legend read "68 … 90 °F", with
  no JS errors.
- Tests:
  - `tests/test_ocean_layers.py`: the ends are 68 and 90 °F, and the style range matches the
    legend.
  - `tests/js/map-ui/layers.test.mjs`: whole °F, and °C to a tenth.

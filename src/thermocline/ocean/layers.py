"""Raster tile layer catalogue for the map.

The browser fetches every tile itself (no keys), so this module only describes layers
and builds URL templates for a date. ``LAYERS`` is plain data; ``build_layers`` is pure.

Identifiers, tile matrix sets, zoom limits, first dates and legends were checked on
2026-11-30 against the live NASA GIBS capabilities document
(https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/1.0.0/WMTSCapabilities.xml) and the
GIBS colour maps (https://gibs.earthdata.nasa.gov/colormaps/v1.3/<name>.xml). GIBS
carries no Kd490/water-clarity or Coral Reef Watch layer, so neither is offered here;
those values come from ERDDAP point queries instead (see ``conditions.py``).

The Copernicus Marine layers follow the provider's WMTS documentation
(https://help.marine.copernicus.eu/en/articles/6478168-how-to-use-wmts-to-visualize-data)
and the dataset's STAC record. They use the hourly product (ADR 0047): on 2026-12-01 its
tiles for the current UTC hour answered 200 for ``thetao`` (``cmap:thermal,range:0/32``)
and ``sea_water_velocity`` (``cmap:speed``, ``vectorStyle:vector``), and the thermal colours
below were sampled from ``REQUEST=GetLegend&FORMAT=application/json``.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

GIBS_TILE = (
    "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/"
    "{layer}/default/{date}/{matrix_set}/{{z}}/{{y}}/{{x}}.png"
)
GIBS_ATTRIBUTION = "NASA EOSDIS GIBS"

CMEMS_TILE = (
    "https://wmts.marine.copernicus.eu/teroWmts?SERVICE=WMTS&VERSION=1.0.0&REQUEST=GetTile"
    "&LAYER={layer}&FORMAT=image/png&TILEMATRIXSET=EPSG:3857"
    "&TILEMATRIX={{z}}&TILEROW={{y}}&TILECOL={{x}}"
    "&TIME={time}&ELEVATION={elevation}&STYLE={style}"
)
CMEMS_ATTRIBUTION = "E.U. Copernicus Marine Service Information"
# Global ocean physics analysis and forecast, 1/12 degree, hourly means stamped on the hour,
# from 2022-06-01 to ten days ahead, so the hour at or before now always has tiles.
CMEMS_HOURLY = "GLOBAL_ANALYSISFORECAST_PHY_001_024/cmems_mod_glo_phy_anfc_0.083deg_PT1H-m_202406"
CMEMS_CURRENTS = f"{CMEMS_HOURLY}/sea_water_velocity"
CMEMS_SEA_TEMPERATURE = f"{CMEMS_HOURLY}/thetao"
CMEMS_SURFACE = "-0.49402499198913574"  # shallowest model level (m), from the STAC record

# Nine evenly spaced stops sampled from each GIBS colour map.
SST_COLORS = [
    "#2b001a",
    "#7a0677",
    "#1e124e",
    "#214b9e",
    "#2ea3ef",
    "#78d300",
    "#ffb400",
    "#e03e00",
    "#6b0200",
]
SST_ANOMALY_COLORS = [
    "#6b00db",
    "#414be6",
    "#03f8fa",
    "#a4ff91",
    "#c2cab8",
    "#ffde43",
    "#ff7100",
    "#ec004a",
    "#800000",
]
# The model temperature's colour range: 68 to 90 °F, so warm reef water shows contrast (the
# Caribbean at about 27 °C was one colour on 0-32 °C); colder water takes the first colour.
SST_MODEL_RANGE_C = (20, 32.2222)  # (68 - 32) / 1.8, (90 - 32) / 1.8 (ADR 0049)
THERMAL_COLORS = [  # Copernicus "thermal", evenly over the style's range
    "#042333",
    "#19337c",
    "#563b9c",
    "#83508f",
    "#b15f82",
    "#de7065",
    "#f99242",
    "#f9c441",
    "#e8fa5b",
]
CHLOROPHYLL_COLORS = [  # logarithmic scale between min and max
    "#93006c",
    "#3300cc",
    "#0050ff",
    "#00f5ff",
    "#00ff0f",
    "#f8ff00",
    "#ff8700",
    "#ff0700",
    "#690000",
]

# provider: "gibs" or "cmems". latency_days: how far behind "today" (UTC) the newest
# complete day usually is. start: first date the layer has tiles. time "hourly": the latest
# shows the current UTC hour, a past day noon UTC.
LAYERS: list[dict] = [
    {
        "id": "sst",
        "name": "Sea surface temperature (MUR)",
        "group": "Temperature",
        "provider": "gibs",
        "layer": "GHRSST_L4_MUR_Sea_Surface_Temperature",
        "matrix_set": "GoogleMapsCompatible_Level7",
        "maxzoom": 7,
        "time": "daily",
        "start": date(2002, 6, 1),
        "latency_days": 2,
        "opacity": 0.7,
        "legend": {
            "unit": "°C",
            "quantity": "temperature",
            "min": 0,
            "max": 32,
            "colors": SST_COLORS,
        },
        "default_on": True,
        "attribution": f"{GIBS_ATTRIBUTION}; GHRSST MUR L4 v4.1 (NASA JPL)",
    },
    {
        "id": "sst_anomaly",
        "name": "Sea surface temperature anomaly (MUR)",
        "group": "Temperature",
        "provider": "gibs",
        "layer": "GHRSST_L4_MUR_Sea_Surface_Temperature_Anomalies",
        "matrix_set": "GoogleMapsCompatible_Level7",
        "maxzoom": 7,
        "time": "daily",
        "start": date(2019, 7, 23),
        "latency_days": 2,
        "opacity": 0.7,
        "legend": {
            "unit": "°C",
            "quantity": "temperature_change",  # shown scaled, without the +32, in °F
            "min": -3,
            "max": 3,
            "colors": SST_ANOMALY_COLORS,
        },
        "default_on": False,
        "attribution": f"{GIBS_ATTRIBUTION}; GHRSST MUR L4 v4.1 (NASA JPL)",
    },
    {
        "id": "chlorophyll",
        "name": "Chlorophyll-a (MODIS Aqua)",
        "group": "Water clarity",
        "provider": "gibs",
        "layer": "MODIS_Aqua_L2_Chlorophyll_A",
        "matrix_set": "GoogleMapsCompatible_Level7",
        "maxzoom": 7,
        "time": "daily",
        "start": date(2002, 7, 4),
        "latency_days": 1,
        "opacity": 0.8,
        "legend": {"unit": "mg/m³", "min": 0.01, "max": 20, "colors": CHLOROPHYLL_COLORS},
        "default_on": False,
        "attribution": f"{GIBS_ATTRIBUTION}; MODIS Aqua L2 (NASA OB.DAAC)",
    },
    {
        "id": "chlorophyll_viirs",
        "name": "Chlorophyll-a (VIIRS NOAA-20)",
        "group": "Water clarity",
        "provider": "gibs",
        "layer": "VIIRS_NOAA20_Chlorophyll_a",
        "matrix_set": "GoogleMapsCompatible_Level7",
        "maxzoom": 7,
        "time": "daily",
        "start": date(2017, 12, 13),
        "latency_days": 1,
        "opacity": 0.8,
        "legend": {"unit": "mg/m³", "min": 0.01, "max": 20, "colors": CHLOROPHYLL_COLORS},
        "default_on": False,
        "attribution": f"{GIBS_ATTRIBUTION}; VIIRS NOAA-20 (NASA OB.DAAC)",
    },
    {
        "id": "sst_model",
        "name": "Sea temperature, hourly (Copernicus model)",
        "group": "Temperature",
        "provider": "cmems",
        "layer": CMEMS_SEA_TEMPERATURE,
        "style": "cmap:thermal,range:{:g}/{:g}".format(*SST_MODEL_RANGE_C),
        "maxzoom": 8,
        "time": "hourly",
        "start": date(2022, 6, 1),
        "latency_days": 0,
        "opacity": 0.8,
        "legend": {
            "unit": "°C",
            "quantity": "temperature",
            "min": SST_MODEL_RANGE_C[0],
            "max": SST_MODEL_RANGE_C[1],
            "colors": THERMAL_COLORS,
        },
        "default_on": False,
        "attribution": CMEMS_ATTRIBUTION,
    },
    {
        "id": "currents",
        "name": "Surface current speed",
        "group": "Currents",
        "provider": "cmems",
        "layer": CMEMS_CURRENTS,
        "style": "cmap:speed",
        "maxzoom": 8,
        "time": "hourly",
        "start": date(2022, 6, 1),
        "latency_days": 0,
        "opacity": 0.6,
        # The service's default colour range for this style is not documented; the
        # browser can ask for it with REQUEST=GetLegend&FORMAT=application/json.
        "legend": None,
        "default_on": False,
        "attribution": CMEMS_ATTRIBUTION,
    },
    {
        "id": "currents_arrows",
        "name": "Surface current direction",
        "group": "Currents",
        "provider": "cmems",
        "layer": CMEMS_CURRENTS,
        "style": "vectorStyle:vector",
        "maxzoom": 8,
        "time": "hourly",
        "start": date(2022, 6, 1),
        "latency_days": 0,
        "opacity": 0.9,
        "legend": None,
        "default_on": False,
        "attribution": CMEMS_ATTRIBUTION,
    },
]


def tile_url(spec: dict, day: date, valid: datetime | None = None) -> str:
    """The XYZ tile template for one catalogue entry on one day (at ``valid``, for the
    Copernicus layers; noon UTC when not given)."""
    if spec["provider"] == "gibs":
        return GIBS_TILE.format(
            layer=spec["layer"], date=day.isoformat(), matrix_set=spec["matrix_set"]
        )
    if spec["provider"] == "cmems":
        when = valid or datetime.combine(day, time(12), tzinfo=UTC)
        return CMEMS_TILE.format(
            layer=spec["layer"],
            time=iso_hour(when),
            elevation=CMEMS_SURFACE,
            style=spec["style"],
        )
    raise ValueError(f"unknown provider {spec['provider']!r}")


def iso_hour(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:00:00Z")


def layer_date(spec: dict, requested: date | None, today: date) -> date | None:
    """The day a layer will show: the requested day, clamped to the newest day the
    provider has published; None when the layer has no data that early."""
    latest = today - timedelta(days=spec["latency_days"])
    day = latest if requested is None or requested > latest else requested
    return None if day < spec["start"] else day


def layer_valid(spec: dict, day: date, now: datetime) -> datetime | None:
    """The hour an hourly layer shows on ``day``: the current UTC hour for today (or later),
    noon UTC on a past day. None for daily layers."""
    if spec["time"] != "hourly":
        return None
    now = now.astimezone(UTC)
    if day >= now.date():
        return now.replace(minute=0, second=0, microsecond=0)
    return datetime.combine(day, time(12), tzinfo=UTC)


def build_layers(
    requested: date | None,
    *,
    today: date,
    now: datetime | None = None,
    currents: bool = False,
) -> list[dict]:
    """``[Layer]`` (docs/api.md) for a date, leaving out layers with no data then. ``now``
    (UTC) picks the hour of the hourly layers; noon of ``today`` when not given."""
    from .particles import particle_layers  # the animated fields (ADR 0044)

    now = now or datetime.combine(today, time(12), tzinfo=UTC)
    out = []
    for spec in LAYERS:
        day = layer_date(spec, requested, today)
        if day is None:
            continue
        valid = layer_valid(spec, day, now)
        if valid is not None:
            day = valid.date()
        out.append(
            {
                "id": spec["id"],
                "name": spec["name"],
                "group": spec["group"],
                "type": "raster",
                "tiles": [tile_url(spec, day, valid)],
                "tileSize": 256,
                "minzoom": 0,
                "maxzoom": spec["maxzoom"],
                "attribution": spec["attribution"],
                "opacity": spec["opacity"],
                "time": spec["time"],
                "date": day.isoformat(),
                "valid": iso_hour(valid) if valid else None,
                "legend": spec["legend"],
                "default_on": spec["default_on"],
            }
        )
    return out + particle_layers(requested, today=today, currents=currents)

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
and the dataset's STAC record; they were NOT fetched live from this workspace.
"""

from __future__ import annotations

from datetime import date, timedelta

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
# Global ocean physics analysis and forecast, 1/12 degree, currents, 6-hourly.
CMEMS_CURRENTS = (
    "GLOBAL_ANALYSISFORECAST_PHY_001_024/"
    "cmems_mod_glo_phy-cur_anfc_0.083deg_PT6H-i_202406/sea_water_velocity"
)
CMEMS_SURFACE = "-0.49402499198913574"  # shallowest model level (m), from the STAC record

# Nine evenly spaced stops sampled from each GIBS colour map.
SST_COLORS = [
    "#2b001a", "#7a0677", "#1e124e", "#214b9e", "#2ea3ef",
    "#78d300", "#ffb400", "#e03e00", "#6b0200",
]
SST_ANOMALY_COLORS = [
    "#6b00db", "#414be6", "#03f8fa", "#a4ff91", "#c2cab8",
    "#ffde43", "#ff7100", "#ec004a", "#800000",
]
CHLOROPHYLL_COLORS = [  # logarithmic scale between min and max
    "#93006c", "#3300cc", "#0050ff", "#00f5ff", "#00ff0f",
    "#f8ff00", "#ff8700", "#ff0700", "#690000",
]

# provider: "gibs" or "cmems". latency_days: how far behind "today" (UTC) the newest
# complete day usually is. start: first date the layer has tiles.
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
            "unit": "°C", "quantity": "temperature", "min": 0, "max": 32, "colors": SST_COLORS,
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
        "id": "currents",
        "name": "Surface current speed",
        "group": "Currents",
        "provider": "cmems",
        "layer": CMEMS_CURRENTS,
        "style": "cmap:speed",
        "maxzoom": 8,
        "time": "6-hourly",
        "start": date(2022, 6, 1),
        "latency_days": 1,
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
        "time": "6-hourly",
        "start": date(2022, 6, 1),
        "latency_days": 1,
        "opacity": 0.9,
        "legend": None,
        "default_on": False,
        "attribution": CMEMS_ATTRIBUTION,
    },
]


def tile_url(spec: dict, day: date) -> str:
    """The XYZ tile template for one catalogue entry on one day."""
    if spec["provider"] == "gibs":
        return GIBS_TILE.format(
            layer=spec["layer"], date=day.isoformat(), matrix_set=spec["matrix_set"]
        )
    if spec["provider"] == "cmems":
        return CMEMS_TILE.format(
            layer=spec["layer"],
            time=f"{day.isoformat()}T12:00:00Z",
            elevation=CMEMS_SURFACE,
            style=spec["style"],
        )
    raise ValueError(f"unknown provider {spec['provider']!r}")


def layer_date(spec: dict, requested: date | None, today: date) -> date | None:
    """The day a layer will show: the requested day, clamped to the newest day the
    provider has published; None when the layer has no data that early."""
    latest = today - timedelta(days=spec["latency_days"])
    day = latest if requested is None or requested > latest else requested
    return None if day < spec["start"] else day


def build_layers(requested: date | None, *, today: date, currents: bool = False) -> list[dict]:
    """``[Layer]`` (docs/api.md) for a date, leaving out layers with no data then."""
    from .particles import particle_layers  # the animated fields (ADR 0044)

    out = []
    for spec in LAYERS:
        day = layer_date(spec, requested, today)
        if day is None:
            continue
        out.append(
            {
                "id": spec["id"],
                "name": spec["name"],
                "group": spec["group"],
                "type": "raster",
                "tiles": [tile_url(spec, day)],
                "tileSize": 256,
                "minzoom": 0,
                "maxzoom": spec["maxzoom"],
                "attribution": spec["attribution"],
                "opacity": spec["opacity"],
                "time": spec["time"],
                "date": day.isoformat(),
                "legend": spec["legend"],
                "default_on": spec["default_on"],
            }
        )
    return out + particle_layers(requested, today=today, currents=currents)

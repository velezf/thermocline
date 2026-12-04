"""Map layer catalogue: GET /api/layers and the pure URL builder behind it."""

from datetime import UTC, date, datetime

import pytest

from thermocline.ocean.layers import LAYERS, build_layers

TODAY = date(2026, 11, 29)
LAYER_KEYS = {
    "id",
    "name",
    "group",
    "type",
    "tiles",
    "tileSize",
    "minzoom",
    "maxzoom",
    "attribution",
    "opacity",
    "time",
    "date",
    "valid",
    "legend",
    "default_on",
}


def by_id(layers):
    return {layer["id"]: layer for layer in layers}


PARTICLE_KEYS = {
    "id",
    "name",
    "group",
    "type",
    "field",
    "url",
    "speed",
    "attribution",
    "opacity",
    "time",
    "date",
    "legend",
    "default_on",
    "regional",
    "water_only",
}


def test_every_layer_has_the_contract_shape():
    for layer in build_layers(None, today=TODAY):
        if layer["type"] == "particles":
            assert set(layer) == PARTICLE_KEYS, layer["id"]
            assert layer["url"].startswith("/api/particles/")
            continue
        assert set(layer) == LAYER_KEYS, layer["id"]
        assert layer["type"] == "raster"
        assert len(layer["tiles"]) == 1
        tile = layer["tiles"][0]
        assert "{z}" in tile and "{x}" in tile and "{y}" in tile
        assert tile.startswith("https://")
        assert layer["time"] in ("daily", "6-hourly", "hourly", None)
        if layer["legend"] is not None:
            assert (
                {"unit", "min", "max", "colors"}
                <= set(layer["legend"])
                <= {
                    "unit",
                    "min",
                    "max",
                    "colors",
                    "quantity",
                }
            )
            assert layer["legend"]["min"] < layer["legend"]["max"]
            assert all(c.startswith("#") for c in layer["legend"]["colors"])


def test_only_sst_is_on_by_default():
    on = [layer["id"] for layer in build_layers(None, today=TODAY) if layer["default_on"]]
    assert on == ["sst"]


def test_gibs_sst_url_puts_the_date_in_the_rest_path():
    sst = by_id(build_layers(date(2025, 6, 15), today=TODAY))["sst"]
    expected = (
        "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/"
        "GHRSST_L4_MUR_Sea_Surface_Temperature/default/2025-06-15/"
        "GoogleMapsCompatible_Level7/{z}/{y}/{x}.png"
    )
    assert sst["tiles"] == [expected]
    assert sst["date"] == "2025-06-15"
    assert sst["maxzoom"] == 7
    assert sst["legend"]["unit"] == "°C"


def test_default_date_respects_each_layers_latency():
    layers = by_id(build_layers(None, today=TODAY))
    # MUR SST lands about a day late; two days back always has tiles.
    assert layers["sst"]["date"] == "2026-11-27"
    # Chlorophyll swaths are published the same day; yesterday is complete.
    assert layers["chlorophyll"]["date"] == "2026-11-28"


def test_requested_future_date_is_clamped_to_latest_available():
    sst = by_id(build_layers(date(2026, 11, 29), today=TODAY))["sst"]
    assert sst["date"] == "2026-11-27"


def test_layers_without_data_for_an_old_date_are_left_out():
    ids = set(by_id(build_layers(date(2010, 3, 1), today=TODAY)))
    assert "sst" in ids
    assert "currents" not in ids  # Copernicus analysis/forecast starts 2022-06-01


HOURLY = "GLOBAL_ANALYSISFORECAST_PHY_001_024/cmems_mod_glo_phy_anfc_0.083deg_PT1H-m_202406"
NOW = datetime(2026, 11, 29, 22, 41, tzinfo=UTC)


def test_copernicus_currents_are_hourly_tiles_noon_on_a_past_day():
    cur = by_id(build_layers(date(2025, 6, 15), today=TODAY, now=NOW))["currents"]
    tile = cur["tiles"][0]
    assert tile.startswith("https://wmts.marine.copernicus.eu/teroWmts?")
    assert "TILEMATRIXSET=EPSG:3857" in tile
    assert "TILEMATRIX={z}&TILEROW={y}&TILECOL={x}" in tile
    assert "TIME=2025-06-15T12:00:00Z" in tile
    assert f"LAYER={HOURLY}/sea_water_velocity" in tile
    assert cur["time"] == "hourly" and cur["valid"] == "2025-06-15T12:00:00Z"
    assert cur["default_on"] is False


def test_latest_copernicus_layers_show_this_hour():
    # Frank, 2026-12-01: "as much timelyness as possible". The hourly model runs ahead, so the
    # newest hour at or before now always has tiles, rather than noon the day before.
    layers = by_id(build_layers(None, today=TODAY, now=NOW))
    for lid in ("currents", "currents_arrows", "sst_model"):
        assert "TIME=2026-11-29T22:00:00Z" in layers[lid]["tiles"][0], lid
        assert (
            layers[lid]["date"] == "2026-11-29" and layers[lid]["valid"] == "2026-11-29T22:00:00Z"
        )
    assert layers["sst"]["valid"] is None  # satellite days have no hour


def test_model_sea_temperature_is_an_hourly_layer_beside_the_satellite_one():
    sst = by_id(build_layers(None, today=TODAY, now=NOW))["sst_model"]
    assert sst["group"] == "Temperature" and sst["time"] == "hourly" and sst["default_on"] is False
    tile = sst["tiles"][0]
    assert f"LAYER={HOURLY}/thetao" in tile and "STYLE=cmap:thermal,range:" in tile
    assert sst["legend"]["unit"] == "°C" and sst["legend"]["quantity"] == "temperature"


def test_model_sea_temperature_spans_68_to_90_f_for_contrast_in_warm_water():
    # Frank, 2026-12-01: yes to a narrower range, "make those 'merica moves on it". On 0-32 C
    # the Caribbean (about 27 C) was one colour; the ends are round Fahrenheit numbers.
    sst = by_id(build_layers(None, today=TODAY, now=NOW))["sst_model"]
    lo, hi = sst["legend"]["min"], sst["legend"]["max"]
    assert (lo * 9 / 5 + 32, hi * 9 / 5 + 32) == (pytest.approx(68), pytest.approx(90, abs=0.01))
    assert f"STYLE=cmap:thermal,range:{lo:g}/{hi:g}&" in sst["tiles"][0] + "&"


def test_catalogue_is_data():
    assert isinstance(LAYERS, list) and len(LAYERS) >= 5
    assert len({spec["id"] for spec in LAYERS}) == len(LAYERS)


def test_api_layers_default(client):
    resp = client.get("/api/layers")
    assert resp.status_code == 200
    layers = resp.get_json()
    assert {layer["id"] for layer in layers} >= {"sst", "sst_anomaly", "chlorophyll", "currents"}


def test_api_layers_for_a_date(client):
    layers = by_id(client.get("/api/layers?date=2024-01-10").get_json())
    assert layers["sst"]["date"] == "2024-01-10"
    assert "/2024-01-10/" in layers["sst"]["tiles"][0]


@pytest.mark.parametrize("bad", ["2024-13-01", "yesterday", "2024-1-1x"])
def test_api_layers_rejects_a_bad_date(client, bad):
    resp = client.get(f"/api/layers?date={bad}")
    assert resp.status_code == 400
    assert "error" in resp.get_json()


def test_api_layers_works_without_network(client, app):
    # The browser fetches tiles itself; the catalogue never needs the network.
    assert app.config["NETWORK_ENABLED"] is False
    assert client.get("/api/layers").status_code == 200


def test_temperature_legends_say_whether_they_are_a_temperature_or_a_change():
    # the browser shows them in the person's units: 32-90 F, but a +-3 C change is +-5.4 F
    layers = by_id(build_layers(None, today=TODAY))
    assert layers["sst"]["legend"]["quantity"] == "temperature"
    assert layers["sst_anomaly"]["legend"]["quantity"] == "temperature_change"

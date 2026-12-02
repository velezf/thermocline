"""Site exposure from OpenStreetMap water polygons: fetch per bearing, how wind and waves meet
the site, and the verbose text (ADR 0050)."""

from __future__ import annotations

from pathlib import Path

import pytest

from thermocline.ocean.erddap import FetchError
from thermocline.outlook import exposure as X

TILES = Path(__file__).parent / "fixtures" / "outlook" / "tiles"
LAT, LON = 12.0, -68.0
LEE = (12.22, -68.356)  # just off Bonaire's west coast
WINDWARD = (12.22, -68.195)  # just off its east coast, same latitude


def local(east_km: float, north_km: float, lat=LAT, lon=LON) -> tuple[float, float]:
    return X.to_lonlat(lat, lon, east_km * 1000, north_km * 1000)


def rect(w, e, s, n, **kw):
    return [local(w, s, **kw), local(e, s, **kw), local(e, n, **kw), local(w, n, **kw)]


def grids(*holes, lat=LAT, lon=LON):
    """Near and far grids of open sea round the point, with land (holes) where given."""
    out = []
    for radius, cell in ((X.NEAR_RADIUS_M, X.NEAR_CELL_M), (X.FAR_RADIUS_M, X.FAR_CELL_M)):
        g = X.WaterGrid(lat, lon, radius, cell)
        g.add_polygon([rect(-150, 150, -150, 150, lat=lat, lon=lon)] + list(holes))
        out.append(g)
    return out


def at(fetch, bearing):
    return fetch[int(bearing // X.BEARING_STEP_DEG)]


# An island 10 km wide whose west coast is 300 m east of the point: the point is in its lee
# under an east wind.
WEST_SHORE = rect(0.3, 10.3, -10, 10)
EAST_SHORE = rect(-10.3, -0.3, -10, 10)


def test_fetch_runs_over_sea_until_land_and_stops_at_the_cap():
    fetch = X.fetch_profile(LAT, LON, grids(WEST_SHORE))
    assert len(fetch) == 360 // X.BEARING_STEP_DEG
    assert at(fetch, 90) == pytest.approx(300, abs=2 * X.NEAR_CELL_M)
    assert at(fetch, 270) == X.FETCH_CAP_M
    assert at(fetch, 0) == X.FETCH_CAP_M  # along the coast, open water
    assert at(fetch, 10) < 2000  # meets the island's shore 1.7 km out


def test_how_wind_and_waves_meet_the_lee_and_the_windward_shore():
    lee = X.fetch_profile(LAT, LON, grids(WEST_SHORE))
    windward = X.fetch_profile(LAT, LON, grids(EAST_SHORE))
    assert X.relation(lee, 67.5) == "offshore"
    assert X.relation(lee, 270) == "onshore"
    assert X.relation(windward, 67.5) == "onshore"
    assert X.relation(windward, 270) == "offshore"


def test_a_bay_is_partly_sheltered():
    # Land 8 km to the east: more than "land", less than open water.
    fetch = X.fetch_profile(LAT, LON, grids(rect(8, 30, -30, 30)))
    assert X.relation(fetch, 90) == "partial"


def test_a_pin_on_the_beach_measures_from_the_nearest_sea():
    # The point is 300 m inside the island's west coast.
    fetch = X.fetch_profile(LAT, LON, grids(rect(-0.3, 9.7, -10, 10)))
    assert fetch is not None
    assert X.relation(fetch, 270) == "onshore"
    assert X.relation(fetch, 67.5) == "offshore"


def test_no_sea_within_reach_is_inland():
    near = X.WaterGrid(LAT, LON, X.NEAR_RADIUS_M, X.NEAR_CELL_M)
    far = X.WaterGrid(LAT, LON, X.FAR_RADIUS_M, X.FAR_CELL_M)
    assert X.fetch_profile(LAT, LON, [near, far]) is None


def test_a_narrow_strip_of_land_does_not_stop_the_fetch():
    pier = rect(-2.04, -2.0, -3, 3)  # 40 m wide, 2 km west
    fetch = X.fetch_profile(LAT, LON, grids(pier))
    assert at(fetch, 270) == X.FETCH_CAP_M


def test_the_lee_shore_text_names_where_it_faces_and_the_land():
    text = X.describe(X.fetch_profile(LAT, LON, grids(WEST_SHORE)), LAT)
    assert text == (
        "Faces south-west to north-west: open water for 50+ km from S to N. "
        "Land within 2 km to the north-east, east and south-east, so the usual trade winds "
        "(from the ENE) blow offshore here."
    )


def test_the_windward_shore_text_says_the_trades_blow_onshore():
    text = X.describe(X.fetch_profile(LAT, LON, grids(EAST_SHORE)), LAT)
    assert text.startswith("Faces north-east to south-east: open water for 50+ km from N to S.")
    assert "Land within 2 km to the south-west, west and north-west" in text
    assert text.endswith("The usual trade winds (from the ENE) blow onshore here.")


def test_trades_are_mentioned_only_in_the_trade_wind_belt():
    lat = 40.0
    fetch = X.fetch_profile(lat, LON, grids(rect(0.3, 10.3, -10, 10, lat=lat), lat=lat))
    text = X.describe(fetch, lat)
    assert "trade" not in text
    assert text.endswith("Land within 2 km to the north-east, east and south-east.")
    south = X.describe(
        X.fetch_profile(-12.0, LON, grids(rect(0.3, 10.3, -10, 10, lat=-12.0), lat=-12.0)), -12.0
    )
    assert "(from the ESE)" in south


def test_open_water_all_round():
    fetch = X.fetch_profile(LAT, LON, grids())
    assert X.describe(fetch, 40.0) == "Open water all round: 50+ km in every direction."


def test_tiles_for_an_area():
    tiles = X.tiles_for(*LEE, X.NEAR_RADIUS_M, X.NEAR_ZOOM)
    assert (12, 1270, 1907) in tiles
    assert all(z == 12 for z, _, _ in tiles)
    assert len(tiles) <= 9


# --- with OpenFreeMap tiles recorded at Bonaire ---------------------------------------------


def recorded(z, x, y):
    return (TILES / f"{z}-{x}-{y}.pbf").read_bytes()


def test_bonaire_lee_and_windward_from_recorded_tiles():
    # Bonaire's coasts run north-west to south-east here: the lee faces south-west, the
    # windward shore north-east, so 240 degrees is open sea from one and land from the other.
    lee = X.compute(*LEE, "shore", recorded)
    windward = X.compute(*WINDWARD, "shore", recorded)
    assert lee["inland"] is False and windward["inland"] is False
    assert X.relation(lee["fetch_m"], 67.5) == "offshore"
    assert X.relation(lee["fetch_m"], 240) == "onshore"
    assert X.relation(windward["fetch_m"], 67.5) == "onshore"
    assert X.relation(windward["fetch_m"], 240) == "offshore"
    assert "OpenStreetMap" in lee["source"]
    assert X.describe(lee["fetch_m"], LEE[0]).endswith("blow offshore here.")
    assert X.describe(windward["fetch_m"], WINDWARD[0]).endswith("blow onshore here.")


def test_springs_and_quarries_are_inland_without_fetching_tiles():
    def boom(z, x, y):
        raise AssertionError("no tile should be fetched")

    for kind in ("spring", "quarry"):
        result = X.compute(29.25, -82.6, kind, boom)
        assert result["inland"] is True
        assert result["fetch_m"] == []


def test_no_ocean_in_the_tiles_is_inland_and_skips_the_near_tiles():
    asked = []

    def empty(z, x, y):
        asked.append(z)
        return b""

    result = X.compute(35.4, -82.2, "other", empty)
    assert result["inland"] is True
    assert set(asked) == {X.FAR_ZOOM}


def test_a_tile_that_cannot_be_had_is_an_error():
    def failing(z, x, y):
        raise FetchError("tiles down")

    with pytest.raises(FetchError):
        X.compute(*LEE, "shore", failing)


def test_inland_text():
    assert X.INLAND_TEXT == "Inland water: no sea forecast applies."

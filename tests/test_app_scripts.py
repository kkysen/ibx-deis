"""The pure parts of `scripts/app/`, with no network and no real key."""

import io
import urllib.error
import urllib.request
from email.message import Message

import numpy as np
import pytest
from shapely import Polygon

from scripts.app import mapbox, shapes, stations, tiles

FAKE_KEY = "pk.fake-key-for-tests"


def test_missing_key_exits_naming_the_variable() -> None:
    environments: list[dict[str, str]] = [{}, {mapbox.KEY_VARIABLE: "  "}]
    for environment in environments:
        with pytest.raises(SystemExit) as exit_:
            mapbox.read_key(environment)
        assert mapbox.KEY_VARIABLE in str(exit_.value)


def refusing(code: int) -> mapbox.Opener:
    def opener(request: urllib.request.Request, /, *, timeout: float) -> io.BytesIO:
        url = request.full_url
        raise urllib.error.HTTPError(url, code, url, Message(), io.BytesIO(url.encode()))

    return opener


def broken(request: urllib.request.Request, /, *, timeout: float) -> io.BytesIO:
    raise ValueError(f"bad URL {request.full_url}")


@pytest.mark.parametrize("opener", [refusing(401), refusing(404), broken])
def test_failed_request_does_not_tell_the_key(opener: mapbox.Opener) -> None:
    with pytest.raises(SystemExit) as exit_:
        mapbox.fetch("/v4/a.json?secure", FAKE_KEY, opener=opener)
    message = str(exit_.value)
    assert "/v4/a.json" in message
    assert FAKE_KEY not in message


def test_missing_tile_is_empty() -> None:
    assert mapbox.fetch("/a.mvt", FAKE_KEY, missing_ok=True, opener=refusing(404)) == b""


def test_tiles_cover_the_ground_around_a_station() -> None:
    station = tiles.Station("Times Sq-42 St", "Broadway", "M", 40.755, -73.987)
    found = tiles.tiles([station], 16)
    assert tiles.cell(station.latitude, station.longitude, 16) in found
    assert len(found) >= 4


def test_to_mercator_puts_the_middle_tile_corner_at_the_origin() -> None:
    east, north = shapes.to_mercator(np.array([[0.0, 0.0]]), 4096, 1, 1, 1)
    assert (east[0], north[0]) == (0, 0)


def test_name_of_drops_the_asset_code() -> None:
    assert stations.name_of("STA: 039 - Bay Ridge-95 St - Station") == "Bay Ridge-95 St"
    assert stations.name_of("PLT: 1 \u2013 77 St") == "77 St"
    assert stations.name_of("Station") is None


def test_outlines_keep_what_is_on_the_map() -> None:
    inside = Polygon([(10, -10), (20, -10), (20, -20)])
    outside = Polygon([(-9000, 9000), (-8000, 9000), (-8000, 8000)])
    features: list[shapes.Feature] = [
        {"about": {"OBG_DESC": "STA: 1 - A"}, "shape": dict(inside.__geo_interface__)},
        {"about": {"OBG_DESC": "STA: 2 - B"}, "shape": dict(outside.__geo_interface__)},
    ]
    page = stations.map_area({"map_px_to_epsg2263_ft": ((1, 0, 0), (0, -1, 0))})
    odd: list[str] = []
    assert [o["name"] for o in stations.outlines(features, page, odd)] == ["A"]
    assert odd == []

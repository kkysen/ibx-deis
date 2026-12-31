"""The map's data as other programs get it."""

import csv
import re
from pathlib import Path

import numpy as np
import pytest
from pyproj import Transformer
from shapely import LinearRing

from ibx_deis.geometry import Affine
from ibx_deis.mapdata import Forecasts, Point, Use
from ibx_deis.publish import (
    Ground,
    Position,
    forecast_rows,
    forecasts_of,
    mark_features,
    shape_features,
    unplaced,
    write_csv,
)

# About the map's own: 1.5 feet to a pixel, with y pointing down.
GROUND = Ground(Affine(np.array([[1.5, 0, 1_000_000], [0, -1.5, 200_000]], float)))


def test_every_layer_has_a_place() -> None:
    assert unplaced() == set()


def test_position() -> None:
    [found] = mark_features("staging", [{"at": (100, 200), "approximate": True}], GROUND)
    assert found["geometry"]["type"] == "Point"
    turn = Transformer.from_crs(4326, 2263, always_xy=True)
    x, y = turn.transform(*found["geometry"]["coordinates"])
    assert (x, y) == pytest.approx((1_000_150, 199_700), abs=0.1)
    assert found["properties"] == {"layer": "staging", "approximate": True}


def test_hole() -> None:
    """Outer edges go counterclockwise and holes clockwise, whichever way they were drawn."""
    square = "M0 0l100 0 0 100 -100 0zM20 20l50 0 0 50 -50 0z"
    [found] = shape_features("yard", [{"d": square}], GROUND)
    assert found["geometry"]["type"] == "Polygon"
    outer, hole = found["geometry"]["coordinates"]
    assert outer[0] == outer[-1]
    assert LinearRing(outer).is_ccw
    assert not LinearRing(hole).is_ccw


def test_symbol_is_a_point() -> None:
    [found] = shape_features("no-impact", [{"d": "M0 0l10 0 0 10 -10 0z"}], GROUND)
    assert found["geometry"] == GROUND.spot((5, 5))


def test_hover_text_is_taken_apart() -> None:
    title = "5. 14th Avenue: bridge to be replaced (approximate spot)"
    [found] = mark_features("bridges-replace", [{"at": (0, 0), "title": title}], GROUND)
    properties = found["properties"]
    assert (properties["number"], properties["name"]) == (5, "14th Avenue")
    assert properties["work"] == "bridge to be replaced"
    with pytest.raises(ValueError, match="can't read"):
        mark_features("bridges-replace", [{"at": (0, 0), "title": "a bridge"}], GROUND)


def use(ins: int) -> Use:
    return {"ins": ins, "outs": ins + 1, "ratio": ins / 100, "grade": "A"}


FORECASTS: Forecasts = {
    "stations": [
        {
            "name": "69 St",
            "names": ["69 St"],
            "at": [(1, 2)],
            "routes": ["7"],
            "ibx": "Roosevelt Av",
            "weekday": 4525,
            "transfers": [
                {
                    "station": "69th Street",
                    "routes": ["7"],
                    "direction": "N",
                    "riders": {"2035": {"am": 11, "pm": 12}},
                    "pages": {"2035": 15},
                }
            ],
            "ways": [
                {
                    "code": "S1/M1",
                    "kind": "stairs",
                    "today": {"am": use(21)},
                    "without": {"2035": {"am": use(31)}},
                    "built": {"2035": {"am": use(41)}},
                    "pages": {"2035": 18},
                }
            ],
            "doorways": [{"at": (3, 4), "code": "S1/M1", "certain": False}],
        }
    ],
    "lirr": [],
    "subway": [],
    "buses": [
        {
            "route": "B6",
            "direction": "E",
            "riders": {"2035": {"am": (542, 378), "pm": (517, 344)}},
            "pages": {"2035": 6},
        }
    ],
    "near": {},
}


def test_one_number_in_each_row(tmp_path: Path) -> None:
    def place(at: Point) -> Position:
        return at

    published = forecasts_of(FORECASTS, place)
    write_csv(tmp_path / "forecasts.csv", forecast_rows(published))
    with (tmp_path / "forecasts.csv").open(newline="") as lines:
        rows = list(csv.DictReader(lines))
    assert [float(row["value"]) for row in rows] == [
        *(542, 378, 517, 344),
        *(4525, 11, 12),
        *(21, 22, 0.21, 31, 32, 0.31, 41, 42, 0.41),
    ]
    [ratio] = [row for row in rows if row["value"] == "0.41"]
    assert (ratio["scenario"], ratio["year"], ratio["pdf_page"]) == ("with_ibx", "2035", "18")
    assert ratio["level_of_service"] == "A"
    assert all(re.fullmatch(r"|A", row["level_of_service"]) for row in rows)

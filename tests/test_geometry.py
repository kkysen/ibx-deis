"""Points survive the trip between the map's pixels, feet, and paths."""

import numpy as np
import pytest
from shapely import LineString, MultiLineString, MultiPolygon, box

from ibx_deis import geometry
from ibx_deis.geometry import Affine, Registration

AFFINE = Affine(np.array([[1.5, 0.0, 1000.0], [0.0, -1.5, 9000.0]]))


def test_affine_round_trip_points_north_up() -> None:
    pixels = [(0.0, 0.0), (100.0, 200.0)]
    feet = AFFINE.to_feet(pixels)
    assert feet.tolist() == [[1000, 9000], [1150, 8700]]
    assert AFFINE.to_pixels(feet) == pytest.approx(np.array(pixels))
    assert AFFINE.feet_per_pixel == pytest.approx(1.5)


def test_sheet_pixels_are_shrunk_with_the_map() -> None:
    registration: Registration = {
        "mosaic_ft_per_px": 2.0,
        "mosaic_size_px": (30000, 60000),
        "sheets": [
            {"appendix": "11C", "page": 5, "ft_per_px": 4.0, "offset_ft": (100.0, 200.0)},
            {"appendix": "11E", "page": 5, "ft_per_px": 1.0, "offset_ft": (0.0, 0.0)},
        ],
    }
    assert geometry.page_size(registration) == (15000, 30000)
    # 10 sheet pixels are 40 ft, or 20 px of the joined map, or 10 px once it's half the size.
    placed = geometry.from_sheet(registration, "11C", 5, [(10.0, 10.0)])
    assert placed.tolist() == [[35, 60]]


def test_rings_reads_both_forms_of_path() -> None:
    absolute = "M10.0 20.0L15.0 20.0L15.0 26.0z"
    relative = "M10 20l5 0 0 6z"
    [first], [second] = geometry.rings(absolute), geometry.rings(relative)
    assert first.tolist() == second.tolist() == [[10, 20], [15, 20], [15, 26]]
    assert geometry.path_data(first.tolist(), close=True) == absolute
    assert len(geometry.rings(relative + "M1 1l1 1z")) == 2


def test_joined_lines() -> None:
    meeting = MultiLineString([[(0, 0), (1, 0)], [(1, 0), (2, 0)], [(5, 5), (6, 6)]])
    assert sorted(line.length for line in geometry.joined_lines(meeting)) == [
        pytest.approx(2**0.5),
        2,
    ]
    assert geometry.joined_lines(LineString()) == []


def test_outline_refuses_shapes_in_pieces() -> None:
    assert len(geometry.outline(box(0, 0, 1, 1))) == 4
    with pytest.raises(TypeError, match="MultiPolygon"):
        geometry.outline(MultiPolygon([box(0, 0, 1, 1), box(5, 5, 6, 6)]))

"""Traced station names are taken off, and nothing else is."""

from ibx_deis.geometry import path_data
from ibx_deis.mapdata import Label, Shape, Station
from ibx_deis.trace.station_names import without_station_names

STATION: Station = {"name": "Wilson Av", "at": (1000, 1000), "optional": False}


def letters(x: float, y: float, count: int, slope: float = 0) -> list[Shape]:
    """Some square letters in a line."""
    shapes: list[Shape] = []
    for i in range(count):
        left, top = x + 20 * i, y + slope * 20 * i
        square = [(left, top), (left + 14, top), (left + 14, top + 18), (left, top + 18)]
        shapes.append({"d": path_data(square, close=True)})
    return shapes


def test_a_traced_name_goes_away() -> None:
    assert without_station_names(letters(900, 1050, 8), [STATION], []) == []


def test_other_lettering_stays() -> None:
    street = letters(900, 1050, 8, slope=0.4)
    far = letters(2000, 1050, 8)
    short = letters(900, 950, 2)
    shapes = [*street, *far, *short]
    assert without_station_names(shapes, [STATION], []) == shapes


def test_scraps_of_a_name_that_was_read_go_away() -> None:
    label: Label = {
        "text": "Station",
        "at": (900, 1070),
        "angle": 0,
        "size": 30,
        "length": 110,
        "bold": True,
    }
    assert without_station_names(letters(990, 1050, 1), [STATION], [label]) == []

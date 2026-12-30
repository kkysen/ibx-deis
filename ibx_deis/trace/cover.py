"""What the DEIS maps draw over other things, which hides parts of them."""

import numpy as np
from shapely import LineString, Point, Polygon, unary_union
from shapely.geometry.base import BaseGeometry

from ibx_deis.geometry import SheetMap, TracedLayer, rings
from ibx_deis.mapdata import Label, MarkLayer

SYMBOLS: tuple[TracedLayer, ...] = (
    "no-impact",
    "moderate",
    "severe",
    "indoor",
    "moderate-edge",
    "severe-edge",
    "ibx-stations",
    "ibx-stations-edge",
)
DOTS: tuple[MarkLayer, ...] = ("moderate", "severe")
# What is drawn in black, which runs together wherever it touches.
BLACK: tuple[TracedLayer, ...] = (
    "no-impact",
    "freight-tracks",
    "other-lines",
    "platform-dots",
    "moderate-edge",
    "severe-edge",
)
RING = 5  # pixels: the black ring around a dot
MARGIN = 1.5  # pixels: a traced fill stops short of the middle of its printed edge by this much


def polygon_of(data: str) -> BaseGeometry:
    edge, *holes = rings(data)
    return Polygon(edge, [hole for hole in holes if len(hole) > 2]).buffer(0)


def end_of_label(label: Label) -> tuple[float, float]:
    turn = np.radians(label["angle"])
    x, y = label["at"]
    return x + label["length"] * float(np.cos(turn)), y + label["length"] * float(np.sin(turn))


def dots(sheet_map: SheetMap) -> BaseGeometry:
    """The round markers of noise impacts, with their black rings."""
    return unary_union(
        [
            Point(mark["at"]).buffer(mark.get("radius", 0) + RING)
            for name in DOTS
            for mark in sheet_map["marks"].get(name, [])
        ]
    )


def symbols(sheet_map: SheetMap) -> BaseGeometry:
    """Every symbol and all the lettering."""
    shapes = sheet_map["shapes"]
    drawn = [
        polygon_of(shape["d"]).buffer(MARGIN) for name in SYMBOLS for shape in shapes.get(name, [])
    ]
    letters = [
        LineString([label["at"], end_of_label(label)]).buffer(label["size"] / 2, cap_style="flat")
        for label in sheet_map["labels"]
    ]
    return unary_union([*drawn, dots(sheet_map), *letters])

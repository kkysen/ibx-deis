"""Hatch the buildings with groundborne impacts as they were printed: in even, parallel lines.

The lines are thin, so they're traced in scraps, but they are all at 45 degrees and as far apart.
Only where they start differs from one sheet of the maps to another.
"""

from collections.abc import Sequence
from typing import Literal

import cv2
import numpy as np
from shapely import Polygon, STRtree, get_coordinates, get_parts, unary_union
from shapely.geometry.base import BaseGeometry

from ibx_deis.geometry import Floats, path_data
from ibx_deis.mapdata import Shape
from ibx_deis.trace.forms import form

type Slant = Literal[-1, 1]  # up to the right, or down to the right

PITCHES = np.arange(17.0, 19.0, 0.02)  # pixels: how far apart the lines could be
TOGETHER = 14.0  # pixels: scraps this close are of the same hatching
COVERED = 0.07  # the least of a building that the scraps in it cover
SHORT = 3.0  # pixels: a shorter piece of a line, in a corner, isn't worth drawing


def across(points: Floats, slant: Slant) -> Floats:
    """How far spots are from the line through the corner of the map, at 45 degrees."""
    return (points[:, 1] - slant * points[:, 0]) / np.sqrt(2)


def spots_in(shape: Polygon) -> Floats:
    """The pixels in a shape."""
    ring = get_coordinates(shape.exterior)
    corner = np.floor(ring.min(axis=0))
    wide, tall = (np.ceil(ring.max(axis=0)) - corner + 1).astype(int).tolist()
    mask = np.zeros((tall, wide), np.uint8)
    cv2.fillPoly(mask, [np.round(ring - corner).astype(np.int32)], (1,))
    ys, xs = np.nonzero(mask)
    return np.column_stack((xs, ys)) + corner


def pitch_of(groups: Sequence[Floats], slants: Sequence[Slant]) -> float:
    """How far apart the lines are, which is the same everywhere."""
    even = np.zeros(len(PITCHES))
    for spots in groups:
        for slant in slants:
            off = across(spots, slant)
            waves = np.exp(2j * np.pi * (off - off.mean())[:, None] / PITCHES)
            even += np.abs(waves.sum(axis=0))
    return float(PITCHES[even.argmax()])


def lines_over(area: BaseGeometry, slant: Slant, start: float, pitch: float, wide: float) -> Shape:
    """The lines at one slant that cross an area, as one shape."""
    x0, y0, x1, y1 = area.bounds
    ends = across(np.array([(x0, y0), (x0, y1), (x1, y0), (x1, y1)]), slant)
    first = np.ceil((ends.min() - start) / pitch)
    data = ""
    for i in np.arange(first, (ends.max() - start) / pitch):
        # Where the line is at the area's left and right edges.
        middle = (start + i * pitch) * np.sqrt(2)
        half = wide / np.sqrt(2)
        left, right = slant * x0 + middle, slant * x1 + middle
        line = Polygon(
            [(x0, left - half), (x1, right - half), (x1, right + half), (x0, left + half)]
        )
        for part in get_parts(line.intersection(area)).tolist():
            if isinstance(part, Polygon) and part.area > SHORT * wide:
                data += path_data(get_coordinates(part.exterior)[:-1], close=True)
    return {"d": data}


def hatched(
    scraps: Sequence[Shape], buildings: STRtree, slants: Sequence[Slant], wide: float
) -> list[Shape]:
    """The lines over every building that has scraps of them."""
    if not scraps:
        return []
    pieces = [form(shape["d"]).edge.buffer(0) for shape in scraps]
    near = unary_union([piece.buffer(TOGETHER) for piece in pieces])
    tree = STRtree(pieces)
    groups = [
        [pieces[i] for i in tree.query(part, "intersects").tolist()]
        for part in get_parts(near).tolist()
    ]
    spots = [
        np.vstack([spots_in(p) for each in group for p in get_parts(each).tolist()])
        for group in groups
    ]
    pitch = pitch_of(spots, slants)
    out: list[Shape] = []
    for group, those in zip(groups, spots, strict=True):
        ink = unary_union(group)
        areas: list[BaseGeometry] = []
        for i in buildings.query(ink, "intersects").tolist():
            building = buildings.geometries[i]
            if building.intersection(ink).area > COVERED * building.area:
                areas.append(building)
        # Scraps that aren't on any building show how far their hatching reaches.
        rest = ink.difference(unary_union(areas))
        if not areas or rest.area > 0.5 * ink.area:
            areas.append(ink.convex_hull)
        area = unary_union(areas)
        for slant in slants:
            wave = np.exp(2j * np.pi * across(those, slant) / pitch).sum()
            start = float(np.angle(wave)) / (2 * np.pi) * pitch
            out.append(lines_over(area, slant, start, pitch, wide))
    return [shape for shape in out if shape["d"]]

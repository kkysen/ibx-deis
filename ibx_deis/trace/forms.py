"""The measurements that tell traced symbols apart."""

from typing import NamedTuple

import numpy as np
from shapely import Polygon, get_coordinates

from ibx_deis.geometry import rings


class Form(NamedTuple):
    edge: Polygon  # the outer one
    solid: float  # share of the area inside the outer edge that is ink
    thick: float  # about half the stroke's width: a line's is small, a dot's is large
    long: float  # sides of the tightest box around it, at any angle
    wide: float
    middle: tuple[float, float]


def outer_edge(data: str) -> Polygon:
    return Polygon(rings(data)[0])


def form(data: str) -> Form:
    edge, *holes = (Polygon(ring) for ring in rings(data) if len(ring) > 2)
    area = max(edge.area - sum(hole.area for hole in holes), 0.1)
    around = edge.length + sum(hole.length for hole in holes)
    wide, long = 0.0, 0.0
    if edge.area > 0:
        box = get_coordinates(edge.minimum_rotated_rectangle)
        wide, long = sorted(np.hypot(*np.diff(box[:3], axis=0).T).tolist())
    x0, y0, x1, y1 = edge.bounds
    return Form(
        edge=edge,
        solid=area / max(edge.area, 0.1),
        thick=2 * area / around,
        long=long,
        wide=wide,
        middle=((x0 + x1) / 2, (y0 + y1) / 2),
    )

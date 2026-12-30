"""Draw the maps' symbols as the plain shapes they were printed as.

Lettering and other symbols over them leave their traced fills ragged,
but each kind of symbol has one shape, so what shows of it says where the rest is.
"""

from collections.abc import Sequence

import numpy as np
from scipy.spatial import KDTree
from shapely import Point, Polygon, STRtree, get_coordinates, get_parts, unary_union
from shapely.geometry.base import BaseGeometry

from ibx_deis.geometry import Floats, outline, path_data, rings
from ibx_deis.mapdata import Mark, Shape
from ibx_deis.trace.forms import Form, form

EDGE = 1.0  # pixels: a traced fill stops short of the middle of its printed edge by this much
APART = 20.0  # pixels: how far apart the pieces of one ventilation building can be
FRAME = 4.0  # pixels: how wide its printed edge is
AROUND = 60.0  # pixels: how far around a station to look for its marker's outline
CLOSED = 1.0  # pixels: half the widest break in that outline to close
TRIANGLE = 0.08  # how far from half the box around it a triangle's area can be
BIGGEST = 40.0  # pixels: a marker is narrower than this
SPOTS = 1.5  # pixels between the spots checked along the edge of a dot
ON = 0.8  # pixels: how close to a circle a spot on it is
LEAST = 0.3  # the least of a piece's edge that has to be on the circle it's part of
RADIUS = 9.0  # pixels: of a dot that isn't known
DIAMOND = 1.5  # pixels: how much bigger a diamond is with its printed edge


def rectangle(edge: BaseGeometry) -> Floats:
    """The tightest rectangle around a shape, as far out as the middle of its printed edge."""
    around = edge.minimum_rotated_rectangle.buffer(EDGE, join_style="mitre")
    return get_coordinates(around)[:4]


def rectangles(shapes: Sequence[Shape]) -> list[Shape]:
    """Substations, whose printed shading leaves holes in the traced ones."""
    return [
        {**shape, "d": path_data(rectangle(form(shape["d"]).edge), close=True)} for shape in shapes
    ]


def frames(shapes: Sequence[Shape]) -> list[Shape]:
    """Ventilation buildings, which are printed as an open square with a wide edge."""
    edges = [form(shape["d"]).edge for shape in shapes]
    out: list[Shape] = []
    for near in get_parts(unary_union([edge.buffer(APART / 2) for edge in edges])).tolist():
        corners = unary_union([edge for edge in edges if edge.intersects(near)])
        outer = corners.minimum_rotated_rectangle
        inner = outer.buffer(-FRAME, join_style="mitre")
        both = [get_coordinates(each)[:4] for each in (outer, inner)]
        out.append({"d": path_data(both[0], close=True) + path_data(both[1][::-1], close=True)})
    return out


def upright(x: float, base: float, wide: float, tall: float) -> Floats:
    return np.array([(x - wide / 2, base), (x, base - tall), (x + wide / 2, base)])


def placed(blob: Floats, wide: float, tall: float) -> Floats:
    """An upright triangle of a known size, where it is likeliest to be around a piece of it."""
    base = float(blob[:, 1].max())
    slope = wide / 2 / tall
    lean = slope * (base - blob[:, 1])
    left = float((blob[:, 0] + lean).max()) - wide / 2
    right = float((blob[:, 0] - lean).min()) + wide / 2
    # Any spot in a small triangle would do, from this base down to where the sides meet.
    room = max(0.0, right - left) / (2 * slope)
    return upright((left + right) / 2, base + room / 3, wide, tall)


def triangles(shapes: Sequence[Shape], black: Sequence[str]) -> list[Shape]:
    """The stations' markers, from the triangle that each one's black outline closes in."""
    blobs = [form(shape["d"]) for shape in shapes]
    parts = [[ring for ring in rings(data) if len(ring) > 2] for data in black]
    ink = [Polygon(part[0], part[1:]).buffer(0) for part in parts if part]
    tree = STRtree(ink)
    found: dict[int, Floats] = {}
    for i, blob in enumerate(blobs):
        around = Point(blob.middle).buffer(AROUND)
        near = [ink[j].intersection(around).buffer(CLOSED) for j in tree.query(around).tolist()]
        for part in get_parts(unary_union(near)).tolist():
            for ring in part.interiors if isinstance(part, Polygon) else ():
                hole = Polygon(ring)
                x0, y0, x1, y1 = hole.bounds
                share = hole.area / ((x1 - x0) * (y1 - y0))
                if (
                    hole.contains(Point(blob.middle))
                    and abs(share - 0.5) < TRIANGLE
                    and x1 - x0 < BIGGEST
                ):
                    found[i] = upright((x0 + x1) / 2, y1, x1 - x0, y1 - y0)
    sizes = np.array([np.ptp(each, axis=0) for each in found.values()])
    # The sheets were printed at two scales, so a marker is as big as those of its scale.
    big = sizes[sizes[:, 0] > sizes[:, 0].mean()] if len(sizes) else np.array([[27.0, 24.0]])
    usual = np.median(big, axis=0)
    out: list[Shape] = []
    for i, (shape, blob) in enumerate(zip(shapes, blobs, strict=True)):
        corners = found.get(i)
        if corners is None:
            corners = placed(get_coordinates(blob.edge), float(usual[0]), float(usual[1]))
        whole = Polygon(corners).buffer(CLOSED + EDGE, join_style="mitre")
        out.append({**shape, "d": path_data(outline(whole), close=True)})
    return out


def circle(at: Floats, radius: float) -> Floats:
    turn = np.arange(24) * np.pi / 12
    return at + radius * np.column_stack((np.cos(turn), np.sin(turn)))


def center_of(edge: Polygon, radius: float) -> Floats | None:
    """The middle of the dot that a piece of one is from, by the arc in its edge."""
    dense = get_coordinates(edge.exterior.segmentize(SPOTS))[:-1]
    if len(dense) < 4:
        return None
    first, second = np.triu_indices(len(dense), 3)
    chord = dense[second] - dense[first]
    long = np.linalg.norm(chord, axis=1)
    fits = (long > radius / 2) & (long < 2 * radius)
    first, chord, long = first[fits], chord[fits], long[fits]
    if not len(first):
        return None
    rise = np.sqrt(radius**2 - (long / 2) ** 2)[:, None]
    normal = np.column_stack((-chord[:, 1], chord[:, 0])) / long[:, None]
    middle = dense[first] + chord / 2
    centers = np.vstack((middle + rise * normal, middle - rise * normal))
    far = np.linalg.norm(centers[:, None] - dense[None], axis=2)
    holds = (far < radius + 2 * ON).all(axis=1)
    on = np.where(holds, (np.abs(far - radius) < ON).sum(axis=1), 0)
    best = int(on.argmax())
    if on[best] < LEAST * len(dense):
        return None
    # The mean of the circles that fit as well.
    return centers[on >= on[best] - 1][
        np.linalg.norm(centers[on >= on[best] - 1] - centers[best], axis=1) < 2 * ON
    ].mean(axis=0)


def whole_dots(shapes: Sequence[Shape], marks: Sequence[Mark]) -> list[Shape]:
    """Dots that others are drawn over, whole. The ones over them are drawn after."""
    if not marks:
        return list(shapes)
    near = KDTree(np.array([mark["at"] for mark in marks]))
    out: list[Shape] = []
    for shape in shapes:
        piece = form(shape["d"])
        radius = marks[int(near.query(piece.middle)[1])].get("radius", RADIUS)
        at = center_of(piece.edge, radius)
        if at is not None:
            out.append({**shape, "d": path_data(circle(at, radius), close=True)})
        else:
            # Too little of it shows to tell, so it goes where that is.
            out.append(
                {**shape, "d": path_data(circle(np.array(piece.middle), radius), close=True)}
            )
    return out


def diamonds(shapes: Sequence[Shape]) -> list[Shape]:
    """The markers of indoor impacts, all of one size."""
    pieces: list[Form] = [form(shape["d"]) for shape in shapes]
    if not pieces:
        return []
    bounds = np.array([piece.edge.bounds for piece in pieces])
    wide, tall = (np.median(bounds[:, 2:] - bounds[:, :2], axis=0) / 2 + DIAMOND).tolist()
    points = np.array([(0, -tall), (wide, 0), (0, tall), (-wide, 0)])
    return [
        {**shape, "d": path_data(np.array(piece.middle) + points, close=True)}
        for shape, piece in zip(shapes, pieces, strict=True)
    ]

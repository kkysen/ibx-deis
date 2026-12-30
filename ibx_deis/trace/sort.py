"""Sort the traced shapes, which are grouped by color, into the kinds of things they stand for.

The kinds are those of the DEIS maps' legend, and the limits are in map pixels.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import KDTree
from shapely import MultiPolygon, Point, Polygon, STRtree
from shapely.geometry.base import BaseGeometry

from ibx_deis.geometry import Floats, TracedLayer, rings
from ibx_deis.mapdata import Mark, MarkLayer, Shape
from ibx_deis.sheets.catalog import Box
from ibx_deis.trace.forms import Form, form, outer_edge
from ibx_deis.trace.stations import Proposed, titled
from ibx_deis.trace.traced import Group, Traced

EDGES: dict[TracedLayer, TracedLayer] = {
    "moderate": "moderate-edge",
    "severe": "severe-edge",
    "indoor": "indoor-edge",
}
AS_TRACED: dict[Group, TracedLayer] = {
    "ground": "ground",
    "streets": "streets",
    "parks": "parks",
    "yard": "yard",
    "buildings": "buildings",
    "platforms": "platforms",
    "green": "ventilation",
}

BIGGEST_DOT = 32  # pixels


@dataclass
class Sorted:
    shapes: dict[TracedLayer, list[Shape]] = field(default_factory=dict)
    marks: dict[MarkLayer, list[Mark]] = field(default_factory=dict)

    def add(self, layer: TracedLayer, shape: Shape) -> None:
        self.shapes.setdefault(layer, []).append(shape)

    def paths(self, layer: TracedLayer) -> list[str]:
        return [shape["d"] for shape in self.shapes.get(layer, [])]


@dataclass(frozen=True)
class Around:
    """What is near a black shape, which decides what it is."""

    impacts: KDTree
    impact_layers: list[TracedLayer]
    stations: KDTree
    tracks: KDTree
    substations: list[Polygon | MultiPolygon]


def within(form: Form, box: Box) -> bool:
    x, y = form.middle
    left, top, right, bottom = box
    return left <= x <= right and top <= y <= bottom


def distance(tree: KDTree, form: Form) -> float:
    return float(tree.query(form.middle)[0])


def partly_covered(shapes: Sequence[Form], circles: Sequence[BaseGeometry]) -> set[int]:
    """Which shapes are dots that others are drawn over, in rows that start at a whole one."""
    left = {i for i, shape in enumerate(shapes) if shape.long < BIGGEST_DOT}
    out: set[int] = set()
    fresh: list[BaseGeometry] = list(circles)
    while fresh:
        tree = STRtree(fresh)
        found = {i for i in left if len(tree.query(shapes[i].edge, "dwithin", distance=5))}
        left -= found
        out |= found
        fresh = [shapes[i].edge for i in found]
    return out


def is_diamond(shape: Form) -> bool:
    """Whether a shape is an upright diamond, which marks an indoor impact."""
    x0, y0, x1, y1 = shape.edge.bounds
    x, y = (x0 + x1) / 2, (y0 + y1) / 2
    diamond, edge = Polygon([(x, y0), (x1, y), (x, y1), (x0, y)]), shape.edge.buffer(0)
    shared = diamond.intersection(edge).area
    return y1 - y0 > 1.2 * (x1 - x0) and shared > 0.65 * diamond.union(edge).area


def kind_of_red(shape: Form, *, covered: bool) -> TracedLayer:
    if covered:
        return "severe"
    if shape.long < BIGGEST_DOT and is_diamond(shape):
        return "indoor"
    # A whole dot, with lettering over it. Any other piece is of a track.
    is_dot = shape.long < BIGGEST_DOT and shape.wide > 18
    return "severe" if is_dot else "ibx-tracks"


def kinds_of_orange(shapes: Sequence[Form], parks: STRtree) -> list[TracedLayer]:
    """Dots, the hatching of vibration impacts, and the dots and borders of parks."""
    hatched = [shape.middle for shape in shapes if shape.thick > 2 and shape.long > 25]
    lines = KDTree(np.array(hatched).reshape(-1, 2))

    def kind(shape: Form) -> TracedLayer:
        if len(parks.query(Point(shape.middle), "within")):
            return "park-dots"
        if shape.thick > 3.5 and shape.long < 45:
            return "moderate"
        if distance(lines, shape) < 100:
            return "vibration-impacts"
        # By itself, a thick piece is a dot that others cover, and a thin one is a park's border.
        return "moderate" if shape.thick > 1.75 else "park-dots"

    return [kind(shape) for shape in shapes]


def kind_of_black(shape: Form, around: Around) -> TracedLayer:
    gap, nearest = around.impacts.query(shape.middle)
    edge = EDGES[around.impact_layers[int(nearest)]]
    track = distance(around.tracks, shape)
    long, wide = shape.long, shape.wide
    if any(area.contains(Point(shape.middle)) for area in around.substations):
        return "substations-edge"
    if distance(around.stations, shape) < 30 and long < 42 and shape.thick < 4:
        return "ibx-stations-edge"
    if shape.solid < 0.8 and long < 32 and gap < 12:
        return edge
    if shape.thick > 3.6 and shape.solid > 0.8:
        return "no-impact"
    if gap < 14 and long < 32:
        return edge
    if long < 9 and track < 40:
        return "platform-dots"
    # A platform's outline is a box drawn as a line: twice as much line as it is long.
    line = shape.solid * shape.edge.area / shape.thick
    if track < 60 and 9 < wide < 26 and 60 < long < 260 and line > 1.5 * long:
        return "platform-dots"
    if track < 130 and (long > 24 and long > 4 * wide or long > 90):
        return "freight-tracks"
    if track > 200 and 11 < long < 50 and long > wide * 3:
        return "study-area"
    return "other-lines"


def sort(
    traced: Traced, corridor: Floats, stations: Sequence[Proposed], leftover: Sequence[Box]
) -> Sorted:
    """Shapes and marks by layer. `corridor` is points along the freight line.

    `leftover` is where lettering is left over after its label is replaced with real text.
    """
    found = traced["shapes"]
    out = Sorted()
    for group, layer in AS_TRACED.items():
        for data in found.get(group, []):
            out.add(layer, {"d": data})
    for data in found.get("pink", []):
        out.add("ibx-stations", titled(data, form(data), stations))

    for data in [*found.get("purple", []), *found.get("blue", [])]:
        big = form(data).edge.area > 1200
        out.add("substations" if big else "noise-impacts", {"d": data})

    impacts: list[tuple[tuple[float, float], TracedLayer]] = []
    for dot in traced["dots"]:
        mark: Mark = {"at": dot["at"], "radius": dot["radius"]}
        out.marks.setdefault(dot["impact"], []).append(mark)
        impacts.append((dot["at"], dot["impact"]))
    circles = [Point(dot["at"]).buffer(dot["radius"]) for dot in traced["dots"]]
    red = [(data, form(data)) for data in found.get("red", [])]
    covered = partly_covered([shape for _, shape in red], circles)
    for i, (data, shape) in enumerate(red):
        layer = kind_of_red(shape, covered=i in covered)
        out.add(layer, {"d": data})
        if layer != "ibx-tracks":
            impacts.append((shape.middle, layer))
    parks = STRtree([outer_edge(data).buffer(3) for data in found.get("parks", [])])
    orange = [(data, form(data)) for data in found.get("orange", [])]
    kinds = kinds_of_orange([shape for _, shape in orange], parks)
    for (data, shape), layer in zip(orange, kinds, strict=True):
        out.add(layer, {"d": data})
        if layer == "moderate":
            impacts.append((shape.middle, layer))

    around = Around(
        impacts=KDTree(np.array([at for at, _ in impacts])),
        impact_layers=[layer for _, layer in impacts],
        stations=KDTree(np.array([station["at"] for station in stations], np.float64)),
        tracks=KDTree(np.vstack([corridor, *(rings(d)[0] for d in out.paths("ibx-tracks"))])),
        substations=[outer_edge(data).buffer(8) for data in out.paths("substations")],
    )
    for data in found.get("black", []):
        shape = form(data)
        if shape.long < 90 and any(within(shape, b) for b in leftover):
            continue
        layer = kind_of_black(shape, around)
        is_station = layer == "ibx-stations-edge"
        out.add(layer, titled(data, shape, stations) if is_station else {"d": data})
    return out

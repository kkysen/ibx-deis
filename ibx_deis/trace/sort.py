"""Sort the traced shapes, which are grouped by color, into the kinds of things they stand for.

The kinds are those of the DEIS maps' legend, and the limits are in map pixels.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import KDTree
from shapely import MultiPolygon, Point, Polygon, STRtree

from ibx_deis.geometry import Floats, rings
from ibx_deis.mapdata import Mark, MarkLayer, Shape, ShapeLayer
from ibx_deis.sheets.catalog import Box
from ibx_deis.trace.forms import Form, form, outer_edge
from ibx_deis.trace.stations import Proposed, titled
from ibx_deis.trace.traced import Group, Traced

EDGES: dict[ShapeLayer, ShapeLayer] = {
    "moderate": "moderate-edge",
    "severe": "severe-edge",
    "indoor": "indoor-edge",
}
AS_TRACED: dict[Group, ShapeLayer] = {
    "ground": "ground",
    "streets": "streets",
    "parks": "parks",
    "yard": "yard",
    "buildings": "buildings",
    "platforms": "platforms",
    "green": "ventilation",
}


@dataclass(frozen=True)
class Oddities:
    """Places where the sheets draw something that looks like something else."""

    dotted_tracks: list[Box]
    leftover_lettering: list[Box]


@dataclass
class Sorted:
    shapes: dict[ShapeLayer, list[Shape]] = field(default_factory=dict)
    marks: dict[MarkLayer, list[Mark]] = field(default_factory=dict)

    def add(self, layer: ShapeLayer, shape: Shape) -> None:
        self.shapes.setdefault(layer, []).append(shape)

    def paths(self, layer: ShapeLayer) -> list[str]:
        return [shape["d"] for shape in self.shapes.get(layer, [])]


@dataclass(frozen=True)
class Around:
    """What is near a black shape, which decides what it is."""

    impacts: KDTree
    impact_layers: list[ShapeLayer]
    stations: KDTree
    tracks: KDTree
    substations: list[Polygon | MultiPolygon]


def within(form: Form, box: Box) -> bool:
    x, y = form.middle
    left, top, right, bottom = box
    return left <= x <= right and top <= y <= bottom


def distance(tree: KDTree, form: Form) -> float:
    return float(tree.query(form.middle)[0])


def kind_of_red(shape: Form, rail: KDTree, dotted: Sequence[Box]) -> ShapeLayer:
    x0, y0, x1, y1 = shape.edge.bounds
    width, height = x1 - x0, y1 - y0
    is_dash = any(within(shape, box) for box in dotted) and distance(rail, shape) < 45
    if shape.long > 45 or shape.thick < 3 or is_dash:
        return "ibx-tracks"
    # An indoor impact is a tall diamond, which fills about half of its box.
    filled = shape.edge.area / max(width * height, 1)
    return "indoor" if filled < 0.62 and width * 1.2 < height < 26 else "severe"


def kind_of_orange(shape: Form, parks: STRtree) -> ShapeLayer:
    if len(parks.query(Point(shape.middle), "within")):
        return "park-dots"
    return "moderate" if shape.thick > 3.5 and shape.long < 45 else "vibration-impacts"


def kind_of_black(shape: Form, around: Around) -> ShapeLayer:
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
    if track > 200 and long > 11 and long > wide * 3:
        return "study-area"
    return "other-lines"


def sort(
    traced: Traced, corridor: Floats, stations: Sequence[Proposed], oddities: Oddities
) -> Sorted:
    """Shapes and marks by layer. `corridor` is points along the freight line."""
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

    impacts: list[tuple[tuple[float, float], ShapeLayer]] = []
    for dot in traced["dots"]:
        mark: Mark = {"at": dot["at"], "radius": dot["radius"]}
        out.marks.setdefault(dot["impact"], []).append(mark)
        impacts.append((dot["at"], dot["impact"]))
    rail = KDTree(corridor)
    for data in found.get("red", []):
        shape = form(data)
        layer = kind_of_red(shape, rail, oddities.dotted_tracks)
        out.add(layer, {"d": data})
        if layer != "ibx-tracks":
            impacts.append((shape.middle, layer))
    parks = STRtree([outer_edge(data).buffer(3) for data in found.get("parks", [])])
    for data in found.get("orange", []):
        shape = form(data)
        layer = kind_of_orange(shape, parks)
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
        if shape.long < 90 and any(within(shape, b) for b in oddities.leftover_lettering):
            continue
        layer = kind_of_black(shape, around)
        is_station = layer == "ibx-stations-edge"
        out.add(layer, titled(data, shape, stations) if is_station else {"d": data})
    return out

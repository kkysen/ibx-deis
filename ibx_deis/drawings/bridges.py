"""The bridges in the DEIS's Table 17-3."""

import json
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

import numpy as np
from pyproj import Transformer
from shapely import LineString, Polygon
from shapely import Point as Spot
from shapely.ops import unary_union

from ibx_deis.existing import rail
from ibx_deis.files import load_toml
from ibx_deis.geometry import Affine, Layers, load_affine, path_data, spot
from ibx_deis.mapdata import Mark, MarkLayer, Point, Shape, ShapeLayer
from ibx_deis.sources.bridge_outlines import Rings
from ibx_deis.sources.osm import Way
from ibx_deis.step import Inputs

type Kind = Literal["new", "replace", "parallel", "modify"]

LAYERS: dict[Kind, MarkLayer] = {
    "new": "bridges-new",
    "replace": "bridges-replace",
    "parallel": "bridges-parallel",
    "modify": "bridges-modify",
}
OUTLINED: dict[Kind, ShapeLayer] = {
    "replace": "bridges-replace",
    "parallel": "bridges-parallel",
    "modify": "bridges-modify",
}
TITLES: dict[Kind, str] = {
    "new": "new bridge",
    "replace": "bridge to be replaced",
    "parallel": "partial demolition or new parallel bridge",
    "modify": "bridge to be modified",
}
LAST = 57  # the table's last number


class Bridge(TypedDict):
    number: int
    name: str
    kind: Kind
    street: NotRequired[str]
    at: NotRequired[Point]
    approximate: NotRequired[bool]
    east_of: NotRequired[float]
    west_of: NotRequired[float]
    outline: NotRequired[bool]


class Table(TypedDict):
    omitted: list[int]
    bridge: list[Bridge]


def crossing(ways: list[Way], bridge: Bridge) -> Point:
    """Where a bridge's street crosses the freight line, or the middle if it's more than once."""
    line = unary_union(rail.freight_line(ways))
    west, east = bridge.get("east_of", -np.inf), bridge.get("west_of", np.inf)
    found: list[Point] = []
    for street in rail.streets(ways, bridge.get("street", "")):
        met = LineString(street).intersection(line)
        if not met.is_empty and west < met.centroid.x < east:
            found.append((met.centroid.x, met.centroid.y))
    if not found:
        raise ValueError(f"no crossing for bridge {bridge['number']}")
    x, y = np.mean(found, axis=0).tolist()
    return x, y


def outline(bridges: list[Polygon], at: Point) -> Polygon | None:
    """The bridge at a spot. The smallest is the one, if it's on several."""
    found = [bridge for bridge in bridges if bridge.contains(Spot(at))]
    return min(found, key=lambda bridge: bridge.area, default=None)


def on_map(bridge: Rings, turn: Transformer, affine: Affine) -> Polygon:
    edge, *holes = (
        affine.to_pixels(np.column_stack(turn.transform(*np.transpose(ring)))) for ring in bridge
    )
    return Polygon(edge, holes)


def path(bridge: Polygon) -> str:
    rings = (bridge.exterior, *bridge.interiors)
    return "".join(path_data(np.array(ring.coords), close=True) for ring in rings)


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    ways = rail.load(inputs["osm"])
    table = load_toml(inputs["bridges"], Table)
    numbers = sorted([*table["omitted"], *(b["number"] for b in table["bridge"])])
    if numbers != list(range(1, LAST + 1)):
        raise ValueError("the bridges don't match Table 17-3")
    outlines: list[Rings] = json.loads(inputs["outlines"].read_text())
    turn = Transformer.from_crs(4326, 2263, always_xy=True)
    drawn = [on_map(each, turn, affine) for each in outlines]
    marks: dict[MarkLayer, list[Mark]] = {layer: [] for layer in LAYERS.values()}
    shapes: dict[ShapeLayer, list[Shape]] = {layer: [] for layer in OUTLINED.values()}
    for bridge in table["bridge"]:
        feet = bridge["at"] if "at" in bridge else crossing(ways, bridge)
        number = str(bridge["number"])
        title = f"{number}. {bridge['name']}: {TITLES[bridge['kind']]}"
        mark: Mark = {"at": spot(affine.to_pixels([feet])[0]), "label": number, "title": title}
        if bridge.get("approximate"):
            mark["title"] = f"{title} (approximate spot)"
            mark["approximate"] = True
        marks[LAYERS[bridge["kind"]]].append(mark)
        layer = OUTLINED.get(bridge["kind"])
        if not layer or not bridge.get("outline", True):
            continue
        found = outline(drawn, mark["at"])
        if not found:
            raise ValueError(f"no outline for bridge {number}")
        shapes[layer].append({"d": path(found), "title": title})
    layers: Layers = {"shapes": shapes, "marks": marks}
    (out / "layers.json").write_text(json.dumps(layers))

"""The Metropolitan Avenue and East New York tunnels."""

import json
from pathlib import Path
from typing import TypedDict

import numpy as np
from shapely import LineString, Polygon
from shapely import Point as Dot
from shapely.ops import substring

from ibx_deis.drawings import fit, lots
from ibx_deis.files import load_json
from ibx_deis.geometry import Floats, Layers, load_affine, outline, shape_of
from ibx_deis.mapdata import Point, Shape, ShapeLayer
from ibx_deis.step import Inputs

TRACK = "IBX track, from the tunnel drawing"
WORKS = "Proposed tunnel wall"
BUILDING = "Building to be underpinned or relocated, or new abutment"

TUNNEL = (
    "Outline of the East New York Tunnel, finished in 1915. "
    "It is about 3,530 feet long, with four tubes each 14 feet wide. "
    "Position is from the 2022 planning study's drawings."
)
WALL = (
    "Dividing wall between two tubes of the tunnel. "
    "The position is approximate, worked out from the tube widths."
)
UNSTATED = (
    "track in the tunnel. Approximate: the Draft EIS doesn't say which tubes {} {}, "
    "so this follows where its map draws the tracks at both ends."
)
IBX = "IBX " + UNSTATED.format("IBX", "uses")
FREIGHT = "Freight " + UNSTATED.format("freight", "uses")
PLATFORM = (
    "Atlantic Avenue station's island platform. "
    "The MTA's Final Scoping Document says it is a center platform inside the tunnel. "
    "We drew it 14 feet wide, the width of one tube of the tunnel, "
    "because we assume the platform fills one tube. "
    "The tube and the exact spot under the bus parking lot are estimates. "
    "The length, about 320 feet, is assumed from the other stations."
)
STEP = 40  # feet between points along the tubes


class Metropolitan(TypedDict):
    gaps: list[tuple[float, float]]


def run_metropolitan(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    lines = fit.load(inputs["fitted"])["lines"]
    gaps = load_json(inputs["settings"], Metropolitan)["gaps"]

    def shapes(names: tuple[str, ...], title: str) -> list[Shape]:
        return [shape_of(affine.to_pixels(run), title) for name in names for run in lines[name]]

    middles = [float(np.mean([y for _, y in run])) for run in lines["ibx"]]
    missing = [any(south <= y <= north for south, north in gaps) for y in middles]
    tracks = shapes(("ibx",), TRACK)
    layers: Layers = {
        "shapes": {
            "tunnel-works": shapes(("tunnel", "tunnel-edge"), WORKS),
            "tunnel-buildings": shapes(("building",), BUILDING),
            "tunnel-tracks": [t for t, gap in zip(tracks, missing, strict=True) if gap],
        },
        "marks": {},
    }
    (out / "layers.json").write_text(json.dumps(layers))


class EastNewYork(TypedDict):
    south_portal: tuple[Point, Point]
    north_portal: tuple[Point, Point]
    south_track: Point
    north_track: Point
    tube_width: float
    tube_spacing: float
    tunnel_width: float
    swing: float
    swing_length: float
    platform_length: float


def track_from(fitted: fit.Fitted, start: Point) -> Floats:
    """The existing track with an end nearest to a point on the page, from south to north."""
    [at] = fit.to_feet(fitted, [start])
    runs = [np.array(run) for run in fitted["lines"]["railroad"]]
    best = min(runs, key=lambda run: float(np.linalg.norm(run[[0, -1]] - at, axis=1).min()))
    return best if best[0][1] < best[-1][1] else best[::-1]


def tube_two(south: fit.Fitted, north: fit.Fitted, facts: EastNewYork) -> LineString:
    """The existing track in tube 2, from the south portal to the north one, in feet."""
    first = track_from(south, facts["south_track"])
    second = track_from(north, facts["north_track"])
    line = LineString(np.vstack([first, second[second[:, 1] > first[-1][1] + 20]]))

    def cut(fitted: fit.Fitted, portal: tuple[Point, Point]) -> float:
        west, east = fit.to_feet(fitted, portal)
        across = LineString([2 * west - east, 2 * east - west])
        return line.project(line.intersection(across).centroid)

    ends = cut(south, facts["south_portal"]), cut(north, facts["north_portal"])
    return LineString(substring(line, *ends).coords)


def beside(line: LineString, offset: float, swing: float, swing_length: float) -> Floats:
    """The line moved east by `offset` feet, and by up to `swing` more towards the south portal."""
    at = np.unique([*np.arange(0, line.length, STEP), line.length, swing_length])

    def along(far: Floats) -> Floats:
        return np.array([line.interpolate(d).coords[0] for d in far.clip(0, line.length)])

    ahead = along(at + 15) - along(at - 15)
    east = np.column_stack((ahead[:, 1], -ahead[:, 0])) / np.linalg.norm(ahead, axis=1)[:, None]
    return along(at) + east * (offset + swing * np.clip(1 - at / swing_length, 0, 1))[:, None]


def platform_in(middle: LineString, lot: Polygon, facts: EastNewYork) -> Floats:
    """A platform along the middle of a tube, centered under a tax lot."""
    under = middle.intersection(lot).coords
    center = sum(middle.project(Dot(p)) for p in (under[0], under[-1])) / 2
    half = facts["platform_length"] / 2
    stretch = LineString(substring(middle, center - half, center + half).coords)
    return outline(stretch.buffer(facts["tube_width"] / 2, cap_style="flat"))


def run_east_new_york(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    facts = load_json(inputs["settings"], EastNewYork)
    line = tube_two(fit.load(inputs["south"]), fit.load(inputs["north"]), facts)
    print(f"  the tunnel is {line.length:.0f} ft long")
    space = facts["tube_spacing"]
    edge = (facts["tunnel_width"] - 3 * space) / 2  # from the middle of an outer tube

    def tube(number: float) -> Floats:
        """The middle of a tube, or for a half, the wall after it. The last tube swings out."""
        swing = facts["swing"] if number > 3 else 0
        return beside(line, (number - 2) * space, swing, facts["swing_length"])

    west = beside(line, -space - edge, 0, facts["swing_length"])
    east = beside(line, 2 * space + edge, facts["swing"], facts["swing_length"])
    [lot] = lots.load(inputs["bus_lot"])
    platform = platform_in(LineString(tube(3)), Polygon(lot["rings"][0]), facts)

    def shape(points: Floats, title: str, *, close: bool = False) -> Shape:
        return shape_of(affine.to_pixels(points), title, close=close)

    def estimated(points: Floats, title: str, *, close: bool = False) -> Shape:
        return {**shape(points, title, close=close), "approximate": True}

    shapes: dict[ShapeLayer, list[Shape]] = {
        "eny-tunnel": [shape(np.vstack([west, east[::-1]]), TUNNEL, close=True)],
        "eny-tunnel-walls": [estimated(tube(n), WALL) for n in (1.5, 2.5, 3.5)],
        "eny-tracks": [estimated(tube(n), IBX) for n in (2, 4)],
        "eny-freight": [estimated(tube(1), FREIGHT)],
        "eny-platform": [estimated(platform, PLATFORM, close=True)],
    }
    layers: Layers = {"shapes": shapes, "marks": {}}
    (out / "layers.json").write_text(json.dumps(layers))

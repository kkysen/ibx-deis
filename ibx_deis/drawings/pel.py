"""The 2022 study's tracks and platforms, to show what the DEIS changed."""

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TypedDict

import numpy as np
from scipy.spatial import KDTree
from shapely import LineString, MultiPolygon, Polygon, unary_union
from shapely import Point as Dot

from ibx_deis.drawings import fit
from ibx_deis.files import load_json
from ibx_deis.geometry import Affine, Floats, Layers, load_affine, outline, rings, shape_of
from ibx_deis.mapdata import Point, Shape, ShapeLayer, Station
from ibx_deis.step import Inputs
from ibx_deis.trace.smooth import REDRAWN
from ibx_deis.trace.stations import load_stations, station_of

TRACKS = ("north", "south")
# In feet.
GAP = 40  # a longer jump than this is to another branch, not between dashes
SAME = 10  # a track this close to the same one on another sheet is only drawn twice
SHORTEST = 30
PEN = 2.5  # half of how wide to draw a platform's outline, so that its pieces meet
SMALLEST = 300  # square feet: less than this is only a mark
WIDEST = 14  # a platform's width, with its curve, across which the edge of a sheet can cut it
NEAR = 300  # from the middle of a station to the middles of its platforms
MOVED = 100  # platforms that moved less than this are about where they were

TRACK = "These are the IBX tracks as the 2022 study planned them. The Draft EIS has a newer design."
YARDS = (
    "The 2022 study was still choosing between two sites for a train yard "
    "by Brooklyn Army Terminal, so it drew tracks to both."
)
STREETS = (
    "The 2022 study ran trains on Metropolitan Avenue and 69th Street here. "
    "The Draft EIS instead uses a tunnel under All Faiths Cemetery."
)
STAYED = "The 2022 study put {whose} platforms here, about where the Draft EIS still has them."
MOVED_TO = (
    "The 2022 study put {whose} platforms here. "
    "The Draft EIS moves them about {far:.0f} feet to the {way}."
)
# Stations with platforms that the DEIS's maps don't have, or draw only as an estimate.
NOTES = {
    "Sutter Av": (
        "The 2022 study had a station here at Sutter Av. The Draft EIS does not include one."
    ),
    "Atlantic Av": (
        "The 2022 study put Atlantic Av's platforms here, "
        "outdoors just south of the East New York Tunnel. "
        "The Draft EIS moves the station north, inside the tunnel."
    ),
    "Myrtle Av": (
        "The 2022 study put Myrtle Av's platforms here. "
        "The Draft EIS's maps don't draw a platform at this station, "
        "so we can't say how far it moved."
    ),
}


class Settings(TypedDict):
    stations: dict[str, Point]  # the middle of each station's platforms
    yards_west_of: float
    streets_between: Point  # south, north


def joined(runs: Iterable[Floats]) -> list[Floats]:
    """Dashes joined into lines, which are in order along each branch."""
    lines: list[list[Floats]] = []
    for run in runs:
        if lines and np.linalg.norm(run[0] - lines[-1][-1][-1]) <= GAP:
            lines[-1].append(run)
        else:
            lines.append([run])
    return [np.vstack(line) for line in lines]


def beyond(line: Floats, drawn: list[Floats]) -> list[Floats]:
    """The parts of a line that aren't drawn yet, each reaching back to what is."""
    points = np.array(LineString(line).segmentize(3).coords)
    if not drawn:
        return [points]
    far, _ = KDTree(np.vstack(drawn)).query(points)
    edges = np.flatnonzero(np.diff([False, *(far > SAME), False])).reshape(-1, 2)
    parts = [points[max(start - 1, 0) : stop + 1] for start, stop in edges.tolist()]
    return [part for part in parts if LineString(part).length > SHORTEST]


def closed(run: Floats) -> Floats:
    """A platform's outline, with an end that the edge of a sheet cut off."""
    if len(run) > 3 and np.linalg.norm(run[0] - run[-1]) < WIDEST:
        return np.vstack((run, run[:1]))
    return run


def width(shape: Polygon) -> float:
    corners = outline(shape.minimum_rotated_rectangle)
    return float(np.linalg.norm(corners[1:3] - corners[:2], axis=1).min())


def platforms(runs: Iterable[Floats]) -> list[Polygon]:
    """Whole platforms from their outlines, which overlap where two sheets have parts of one."""
    ink = unary_union([LineString(closed(run)).buffer(PEN) for run in runs])
    blots = ink.geoms if isinstance(ink, MultiPolygon) else [ink]
    filled = [Polygon(blot.exterior).buffer(-PEN) for blot in blots if isinstance(blot, Polygon)]
    return [each for each in filled if isinstance(each, Polygon) and each.area > SMALLEST]


def middle(shapes: Iterable[Polygon]) -> Floats:
    return np.mean([(each.centroid.x, each.centroid.y) for each in shapes], axis=0)


COMPASS = ("east", "northeast", "north", "northwest", "west", "southwest", "south", "southeast")


def way(move: Floats) -> str:
    turn = np.degrees(np.arctan2(move[1], move[0]))
    return COMPASS[round(float(turn) / 45) % 8]


def title_of(name: str, here: Floats, now: Mapping[str, Floats]) -> str:
    """What to say of a station's platforms, by how far the DEIS has moved them."""
    if name in NOTES:
        return NOTES[name]
    move = now[name] - here
    far = float(np.linalg.norm(move))
    print(f"  {name}: moved {far:.0f} feet {way(move)}")
    whose = f"{name}'" if name.endswith("s") else f"{name}'s"
    if far < MOVED:
        return STAYED.format(whose=whose)
    return MOVED_TO.format(whose=whose, far=round(far, -1), way=way(move))


def stretches(line: Floats, settings: Settings) -> list[tuple[Floats, str]]:
    """A track cut where its hover text changes, with the text of each part."""
    south, north = settings["streets_between"]
    texts = np.full(len(line), TRACK, dtype=object)
    texts[(line[:, 1] > south) & (line[:, 1] < north)] = STREETS
    texts[line[:, 0] < settings["yards_west_of"]] = YARDS
    cuts = np.flatnonzero(texts[1:] != texts[:-1]) + 1
    starts, stops = [0, *cuts.tolist()], [*cuts.tolist(), len(line)]
    return [
        (line[start : stop + 1], str(texts[start]))
        for start, stop in zip(starts, stops, strict=True)
        if len(line[start : stop + 1]) > 1
    ]


def places_now(
    platforms: list[Shape], stations: list[Station], affine: Affine
) -> dict[str, Floats]:
    """The middle of each station's platforms in the DEIS, in feet."""
    at = affine.to_feet([station["at"] for station in stations])
    found: dict[str, list[Polygon]] = {}
    for shape in platforms:
        ring = Polygon(affine.to_feet(rings(shape["d"])[0]))
        far = np.linalg.norm(at - middle([ring]), axis=1)
        found.setdefault(stations[int(far.argmin())]["name"], []).append(ring)
    return {name: middle(shapes) for name, shapes in found.items()}


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    settings = load_json(inputs["settings"], Settings)
    redrawn = load_json(inputs["redrawn"] / REDRAWN, dict[ShapeLayer, list[Shape]])
    now = places_now(
        redrawn["platforms"],
        [station_of(each) for each in load_stations(inputs["stations"])],
        affine,
    )
    sheets = [fit.load(inputs[name]) for name in sorted(inputs) if name.startswith("pel-")]
    tracks: list[Shape] = []
    for track in TRACKS:
        drawn: list[Floats] = []
        for sheet in sheets:
            lines = joined(np.array(run) for run in sheet["lines"][track])
            drawn += [part for line in lines for part in beyond(line, drawn)]
        for part, text in [each for line in drawn for each in stretches(line, settings)]:
            smooth = np.array(LineString(part).simplify(0.3).coords)
            tracks.append(shape_of(affine.to_pixels(smooth), text))
    outlines = [np.array(run) for sheet in sheets for run in sheet["lines"].get("platform", [])]
    found = platforms(outlines)
    drawn_platforms: list[Shape] = []
    for name, at in settings["stations"].items():
        its = [each for each in found if each.centroid.distance(Dot(at)) < NEAR]
        if not its:
            raise RuntimeError(f"the study's sheets have no platform at {name}")
        title = title_of(name, middle(its), now)
        for each in its:
            print(f"    {each.length / 2:.0f} by {width(each):.0f} feet")
            ring = affine.to_pixels(outline(each))
            drawn_platforms.append(shape_of(ring, title, close=True))
    if len(drawn_platforms) != len(found):
        raise RuntimeError("some of the study's platforms are at no station")
    layers: Layers = {
        "shapes": {"pel-tracks": tracks, "pel-platforms": drawn_platforms},
        "marks": {},
    }
    (out / "layers.json").write_text(json.dumps(layers))

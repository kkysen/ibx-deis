"""Existing subway and LIRR tracks, platforms, and station outlines.

The subway's come from the MTA app's map, which has tracks only near stations.
OpenStreetMap has the rest, and the LIRR.
Both have small jogs and coarse corners, which `eased` takes out.
"""

import json
import math
from collections import defaultdict
from itertools import groupby
from pathlib import Path
from typing import Literal

import numpy as np
import shapely
from scipy.linalg import solveh_banded
from scipy.spatial import cKDTree
from shapely import LineString, Point, Polygon, STRtree, box, prepare
from shapely.geometry.base import BaseGeometry
from shapely.ops import substring, unary_union

from ibx_deis.existing import app, rail
from ibx_deis.geometry import (
    MARGIN,
    Affine,
    Floats,
    Layers,
    dense,
    joined_lines,
    load_affine,
    load_registration,
    page_size,
    shape_of,
    touches_page,
)
from ibx_deis.mapdata import Shape, ShapeLayer
from ibx_deis.sources import rail_routes
from ibx_deis.sources.osm import Way
from ibx_deis.sources.rail_routes import LIRR
from ibx_deis.step import Inputs
from ibx_deis.trace.centerline import corners_of
from ibx_deis.trace.tracks import Key, chains

type Lines = list[LineString]
type System = Literal["subway", "lirr"]

NEAR = 16  # map pixels: tracks this close to each other are the same one
ABOVE_NEAR = 6  # how close an OpenStreetMap track has to be to say that the app's is above ground
SHORTEST = 30  # map pixels, of OpenStreetMap track that the app is missing
SAMPLE = 6  # map pixels between the places where the closest track is looked up
USED_REACH = 24  # how close that has to be
SHORTEST_USE = 60  # a shorter part is of the same trains as what it's in

# All in map pixels, except the angle and the stiffness.
TOUCH = 0.6  # ends this close to a track are on it
THROUGH = np.radians(35)  # the most that a track turns where it goes on past a junction
AHEAD = 15.0  # how far along a track to look for the way it leaves a junction
STEP = 2.0  # between the points that are smoothed
STIFF = 1.5e4  # how much bending costs, against moving away from the source line
MOST = 3.8  # how far a point can move
TAPER = 40.0  # over which a branch is bent to meet the track that it leaves
FINE = 0.25  # how closely the lines that are kept follow the smooth ones


def is_path(tags: dict[str, str]) -> bool:
    """PATH to New Jersey, which OpenStreetMap calls a subway too."""
    who = " ".join(tags.get(key, "") for key in ("operator", "network", "name"))
    return "PATH" in who.split() or "Port Authority" in who


def system(tags: dict[str, str]) -> System | None:
    if tags.get("railway") == "subway" or tags.get("subway") == "yes":
        return "subway"
    owners = (tags.get("operator", ""), tags.get("network", ""))
    if "Long Island Rail Road" in owners and tags.get("electrified", "rail") != "no":
        return "lirr"
    return None


def is_under(tags: dict[str, str]) -> bool:
    return tags.get("tunnel") in {"yes", "covered"} or tags.get("layer", "0").startswith("-")


def along(points: Floats) -> Floats:
    """How far along the line each of its points is."""
    steps = points[1:] - points[:-1]
    return np.concatenate(([0.0], np.hypot(steps[:, 0], steps[:, 1]).cumsum()))


def at_distance(points: Floats, far: Floats, distances: Floats) -> Floats:
    return np.column_stack([np.interp(distances, far, points[:, k]) for k in (0, 1)])


def split_at_touches(lines: list[Floats]) -> list[list[Floats]]:
    """Each line in pieces, which end wherever another line's end is on it."""
    # All at once: GEOS is far faster over arrays.
    shapes = np.array([LineString(line) for line in lines])
    ends = np.array([Point(line[k]) for line in lines for k in (0, -1)])
    found, on = STRtree(shapes).query(ends, predicate="dwithin", distance=TOUCH)
    other = found // 2 != on
    cuts: defaultdict[int, list[float]] = defaultdict(list)
    where = shapely.line_locate_point(shapes[on[other]], ends[found[other]])
    for j, cut in zip(on[other].tolist(), where.tolist(), strict=True):
        cuts[j].append(cut)
    out: list[list[Floats]] = []
    for i, line in enumerate(lines):
        far = along(line)
        marks = [0.0]
        for cut in sorted(cuts[i]):
            if cut - marks[-1] > TOUCH and far[-1] - cut > TOUCH:
                marks.append(cut)
        marks.append(float(far[-1]))
        if len(marks) == 2:
            out.append([line])
            continue
        pieces: list[Floats] = []
        for a, b in zip(marks, marks[1:], strict=False):
            ends = at_distance(line, far, np.array([a, b]))
            pieces.append(np.vstack((ends[:1], line[(far > a) & (far < b)], ends[1:])))
        out.append(pieces)
    return out


def joints(pieces: list[Floats]) -> dict[Key, int]:
    """Which junction each end of each piece is at."""
    keys = [(i, last) for i in range(len(pieces)) for last in (False, True)]
    ends = np.array([pieces[i][-1 if last else 0] for i, last in keys])
    group = list(range(len(keys)))

    def find(k: int) -> int:
        while group[k] != k:
            group[k] = k = group[group[k]]
        return k

    for a, b in cKDTree(ends).query_pairs(TOUCH):
        group[find(a)] = find(b)
    return {key: find(k) for k, key in enumerate(keys)}


def through(pieces: list[Floats], node: dict[Key, int]) -> dict[Key, Key]:
    """The end that each end goes on into, the straightest pairs first."""
    arms: defaultdict[int, list[Key]] = defaultdict(list)
    for key, joint in node.items():
        arms[joint].append(key)
    out: dict[Key, Key] = {}
    for keys in arms.values():
        if len(keys) < 2:
            continue
        ways: list[tuple[float, float]] = []
        for i, last in keys:
            line = pieces[i][::-1] if last else pieces[i]
            far = along(line)
            ahead = min(AHEAD, far[-1])
            x = float(np.interp(ahead, far, line[:, 0]) - line[0, 0])
            y = float(np.interp(ahead, far, line[:, 1]) - line[0, 1])
            long = max(math.hypot(x, y), 1e-9)
            ways.append((x / long, y / long))
        turns = sorted(
            (math.acos(max(-1.0, min(1.0, -math.sumprod(ways[a], ways[b])))), a, b)
            for a in range(len(keys))
            for b in range(a + 1, len(keys))
            if keys[a][0] != keys[b][0]
        )
        for turn, a, b in turns:
            if turn < THROUGH and keys[a] not in out and keys[b] not in out:
                out[keys[a]], out[keys[b]] = keys[b], keys[a]
    return out


def relaxed(points: Floats) -> Floats:
    """Evenly spaced points pulled as straight as they can be without going far, ends fixed.

    It minimizes how far they move plus `STIFF` times how much they bend.
    """
    n = len(points)
    if n < 3:
        return points
    bends = np.zeros((3, n))  # the upper bands of the second differences' squares
    bends[2, :-2] += 1
    bends[2, 1:-1] += 4
    bends[2, 2:] += 1
    bends[1, 1:-1] -= 2
    bends[1, 2:] -= 2
    bends[0, 2:] += 1
    weights = np.ones(n)
    weights[[0, -1]] = 1e9
    out = points
    for _ in range(8):
        bands = STIFF * bends
        bands[2] += weights
        out = np.asarray(solveh_banded(bands, weights[:, None] * points), float)
        far = np.linalg.norm(out - points, axis=1) > MOST
        if not far.any():
            break
        weights[far] *= 4
    moved = out - points
    share = MOST / np.maximum(np.linalg.norm(moved, axis=1), MOST)
    return points + moved * share[:, None]


def eased(lines: list[Floats]) -> list[Floats]:
    """The same tracks without their small jogs, and with round curves.

    Pieces that go on into each other are smoothed as one,
    and ends that touched still touch.
    """
    if not lines:
        return []
    split = split_at_touches(lines)
    pieces = [piece for parts in split for piece in parts]
    node = joints(pieces)
    mates = through(pieces, node)
    spot: defaultdict[int, list[Floats]] = defaultdict(list)
    for (i, last), joint in node.items():
        spot[joint].append(pieces[i][-1 if last else 0])
    fixed = {joint: np.mean(ends, axis=0) for joint, ends in spot.items()}

    done: dict[int, Floats] = {}
    passed: defaultdict[int, list[Floats]] = defaultdict(list)
    for chain in chains(range(len(pieces)), mates):
        parts = [pieces[i][::-1] if last else pieces[i] for i, last in chain]
        line = np.concatenate(parts)
        line[0] = fixed[node[chain[0]]]
        line[-1] = fixed[node[chain[-1][0], not chain[-1][1]]]
        far = along(line)
        breaks = far[np.cumsum([0] + [len(part) for part in parts[:-1]])]
        breaks = np.append(breaks, far[-1])
        grid = np.linspace(0, far[-1], max(2, round(far[-1] / STEP) + 1))
        smooth = relaxed(at_distance(line, far, grid))
        ends = at_distance(smooth, grid, breaks)
        for k, (i, last) in enumerate(chain):
            a, b = breaks[k], breaks[k + 1]
            part = np.vstack((ends[k], smooth[(grid > a) & (grid < b)], ends[k + 1]))
            done[i] = part[::-1] if last else part
            if k:
                passed[node[i, last]].append(ends[k])

    meet = {joint: np.mean(passed[joint], axis=0) if joint in passed else fixed[joint]
            for joint in fixed}  # fmt: skip
    for i, part in done.items():
        far = along(part)
        start, end = meet[node[i, False]] - part[0], meet[node[i, True]] - part[-1]
        reach = max(min(TAPER, float(far[-1])), 1e-9)
        part = part + np.clip(1 - far / reach, 0, 1)[:, None] * start
        part += np.clip(1 - (far[-1] - far) / reach, 0, 1)[:, None] * end
        part[0], part[-1] = meet[node[i, False]], meet[node[i, True]]
        done[i] = part[corners_of(part, FINE)]

    out: list[Floats] = []
    used = 0
    for found in split:
        mine = [done[i] for i in range(used, used + len(found))]
        used += len(found)
        out.append(np.concatenate([mine[0], *(part[1:] for part in mine[1:])]))
    return out


class Users:
    """Which trains use each part of a track, going by the closest one in OpenStreetMap."""

    def __init__(self, tracks: list[tuple[list[str], Floats]]) -> None:
        points = [dense(line, SAMPLE) for _, line in tracks]
        self.routes = [routes for routes, _ in tracks]
        self.whose = np.repeat(np.arange(len(tracks)), [len(each) for each in points])
        self.tree = cKDTree(np.vstack(points)) if points else None

    def split(self, line: LineString) -> list[tuple[list[str], LineString]]:
        """The line's parts, each with its routes."""
        if self.tree is None:
            return [([], line)]
        count = max(1, round(line.length / SAMPLE))
        spots = [line.interpolate((i + 0.5) / count, normalized=True) for i in range(count)]
        far, near = self.tree.query([(spot.x, spot.y) for spot in spots])
        found = [
            self.routes[self.whose[k]] if away < USED_REACH else []
            for away, k in zip(far.tolist(), near.tolist(), strict=True)
        ]
        # Where tracks cross or part, a few points are closer to the other one.
        runs = [(routes, len(list(same))) for routes, same in groupby(found)]
        least = SHORTEST_USE / SAMPLE
        kept: list[tuple[list[str], int]] = []
        for i, (routes, length) in enumerate(runs):
            if kept and (routes == kept[-1][0] or (length < least and i < len(runs) - 1)):
                kept[-1] = (kept[-1][0], kept[-1][1] + length)
            elif len(kept) == 1 and kept[0][1] < least:
                kept[0] = (routes, kept[0][1] + length)
            else:
                kept.append((routes, length))
        ends = np.cumsum([0] + [length for _, length in kept]) / count
        return [
            (routes, LineString(substring(line, start, end, normalized=True).coords))
            for (routes, _), start, end in zip(kept, ends, ends[1:], strict=False)
        ]


def used(shape: Shape, routes: list[str]) -> Shape:
    return {**shape, "routes": routes} if routes else shape


def line_shapes(lines: Lines, users: Users, title: str = "") -> list[Shape]:
    return [
        used(shape_of(np.array(part.coords), title), routes)
        for line in lines
        for routes, part in users.split(line)
    ]


def lirr_line(tags: dict[str, str], routes: list[str]) -> str:
    """The LIRR line that a track is of. Some have other names, or none."""
    name = tags.get("name", "").removeprefix("LIRR ")
    return name if name in LIRR.values() else next(iter(routes), "")


def subway_tracks(
    tracks: list[app.Track],
    affine: Affine,
    size: tuple[int, int],
    above: Lines,
    below: Lines,
    users: Users,
) -> tuple[list[Shape], list[Shape]]:
    """The app's tracks, with OpenStreetMap's where it has none, above ground and under it.

    OpenStreetMap also says which of the app's are underground.
    """
    out_above: list[Shape] = []
    out_below: list[Shape] = []
    page = box(0, 0, *size)
    under = unary_union([line.buffer(NEAR, quad_segs=2) for line in below]).difference(
        unary_union([line.buffer(ABOVE_NEAR, quad_segs=2) for line in above])
    )
    prepare(under)
    covered: list[BaseGeometry] = []
    smooth = eased([affine.to_pixels(track["line"]) for track in tracks])
    for track, points in zip(tracks, smooth, strict=True):
        line = LineString(points)
        if line.intersects(page):
            covered.append(line.buffer(NEAR, quad_segs=2))
            title = f"Track {track['route']}"
            # Most tracks are wholly above ground or under it, which is quicker to ask.
            if not under.intersects(line):
                split = [(out_above, line)]
            elif under.contains_properly(line):
                split = [(out_below, line)]
            else:
                split = [
                    (out_below, line.intersection(under)),
                    (out_above, line.difference(under)),
                ]
            for out, part in split:
                out += line_shapes([p for p in joined_lines(part) if p.length > 1], users, title)
    near = unary_union(covered)
    prepare(near)
    for out, lines in ((out_above, above), (out_below, below)):
        for line in lines:
            parts = joined_lines(line.difference(near))
            out += line_shapes([p for p in parts if p.length > SHORTEST], users)
    return out_above, out_below


def outlines(found: list[app.Outline], affine: Affine) -> list[tuple[str, Floats]]:
    return [(each["name"], affine.to_pixels(each["outline"])) for each in found]


def is_rail_platform(way: Way) -> bool:
    tags = way["tags"]
    kept = tags.get("railway") == "platform" or tags.get("subway") or tags.get("train")
    return way["kind"] == "platform" and way["xy"][0] == way["xy"][-1] and bool(kept)


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    size = page_size(load_registration(inputs["registration"]))
    known = app.load(inputs["app"])
    shapes: dict[ShapeLayer, list[Shape]] = {"existing-lirr": [], "existing-lirr-under": []}
    subway: list[tuple[Way, Floats]] = []
    routes = rail_routes.load(inputs["routes"])
    lirr: list[tuple[Way, Floats]] = []

    platforms = outlines(known["platforms"], affine)
    taken = unary_union([Polygon(points).buffer(5) for _, points in platforms])
    drawn: list[Shape] = []
    for way in rail.load(inputs["osm"]):
        points, tags = affine.to_pixels(way["xy"]), way["tags"]
        # The web page shows some of what's around the map, where tracks go on too.
        margin = MARGIN if way["kind"] == "track" else 0
        if way["kind"] == "street" or is_path(tags) or not touches_page(points, size, margin):
            continue
        name = tags.get("name", "")
        if way["kind"] == "track":
            owner = system(tags)
            if owner == "subway":
                subway.append((way, points))
            elif owner == "lirr":
                lirr.append((way, points))
        elif is_rail_platform(way):
            spot = Polygon(points).buffer(0)
            # LIRR platforms cross over some of the subway's.
            if spot.intersection(taken).area < 0.25 * spot.area:
                drawn.append(shape_of(points[:-1], name, close=True))
    for (way, _), points in zip(lirr, eased([points for _, points in lirr]), strict=True):
        closed = way["xy"][0] == way["xy"][-1]
        layer: ShapeLayer = "existing-lirr-under" if is_under(way["tags"]) else "existing-lirr"
        ends = points[:-1] if closed else points
        line = lirr_line(way["tags"], routes.get(way["id"], []))
        title = line or way["tags"].get("name", "")
        shapes[layer].append(used(shape_of(ends, title, close=closed), [line] if line else []))
    drawn += [shape_of(points, name, close=True) for name, points in platforms]
    shapes["existing-platforms"] = drawn
    shapes["existing-boxes"] = [
        shape_of(points, name, close=True) for name, points in outlines(known["stations"], affine)
    ]
    ground: dict[bool, Lines] = {False: [], True: []}
    smooth = eased([points for _, points in subway])
    for (way, _), points in zip(subway, smooth, strict=True):
        ground[is_under(way["tags"])].append(LineString(points))
    users = Users(
        [
            (routes.get(way["id"], []), points)
            for (way, _), points in zip(subway, smooth, strict=True)
        ]
    )
    above, below = subway_tracks(known["tracks"], affine, size, ground[False], ground[True], users)
    shapes["existing-subway"], shapes["existing-subway-under"] = above, below
    layers: Layers = {"shapes": shapes, "marks": {}}
    (out / "layers.json").write_text(json.dumps(layers))

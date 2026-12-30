"""Redraw what the maps show as the simple shapes it stands for, in place of its traced pixels."""

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

import cv2
import numpy as np
from scipy.spatial import KDTree
from shapely import (
    LineString,
    Point,
    Polygon,
    STRtree,
    box,
    get_coordinates,
    get_parts,
    prepare,
    unary_union,
)
from shapely.geometry.base import BaseGeometry

from ibx_deis.files import load_json
from ibx_deis.geometry import Floats, TracedLayer, load_sheet_map, path_data, rings
from ibx_deis.labels.placed import Lettering, load_unread
from ibx_deis.mapdata import Shape, ShapeLayer
from ibx_deis.sheets.catalog import Box
from ibx_deis.step import Inputs
from ibx_deis.trace.black import joined, squares, thick_lines
from ibx_deis.trace.cover import BLACK, dots, polygon_of, symbols
from ibx_deis.trace.footprints import outline_of
from ibx_deis.trace.forms import Form, form
from ibx_deis.trace.tracks import (
    GAP,
    Key,
    chains,
    dense,
    end_of,
    ink_of,
    inward,
    mismatch,
    smoothed,
    spot_of,
    tracks_of,
)

HIDDEN = 110  # pixels: the longest stretch of track that lettering or a symbol can hide
WIDEST = 200  # pixels: the longest stretch of track that a street can hide
CURVES = np.radians(20)  # the most that a track turns in a gap
ASIDE = 8.0  # pixels: the most that it steps aside
MOSTLY = 0.4  # the least of a stretch that has to be covered
LONGEST_WALL = 200  # pixels
BITE = 14  # pixels: the widest bite that a letter takes out of a shape
OUTLINE = 1.5  # pixels: how exact the outline of a platform or yard is
NICK = 3  # pixels: half the widest nick in the side of a street or park
BLOT = 200  # square pixels: a smaller piece or hole is only a speck
STIPPLE = 9  # pixels: the size of the dots on a platform
NEAR = 5.0  # pixels: ink this close to the edge of something known is part of it
THIN = 1.0  # pixels: half the width of a line that is only a wall or an outline
SPECK = 12.0  # square pixels: less ink than this is nothing
REDRAWN = "redrawn.json"

DASH = 45  # pixels: shorter pieces of an IBX track are dashes, where it is in a tunnel
SQUARISH = 1.6  # a dash shorter than this many times its width could point either way
BESIDE = 130  # pixels: how far from the IBX's tracks the freight tracks can be
SHORTEST = 48  # pixels: a shorter piece of freight track is something else, such as a letter
PIECE = 22  # pixels: the shortest piece of freight track that is by itself
PIECE_WIDE = 3.5
PIECE_THICK = 1.8  # by `form`
PARALLEL = np.cos(np.radians(25))
OUTLINED: tuple[TracedLayer, ...] = (
    "substations",
    "severe",
    "moderate",
    "indoor",
    "ibx-stations",
)


class Settings(TypedDict):
    dotted: list[Box]  # where the DEIS draws one dotted line for all the tracks


def touching(near: Sequence[BaseGeometry]) -> list[list[int]]:
    """Which shapes are close enough to be parts of one line."""
    first, second = STRtree(near).query(near, predicate="intersects")
    links: dict[int, list[int]] = {}
    for a, b in zip(first.tolist(), second.tolist(), strict=True):
        links.setdefault(a, []).append(b)
    seen: set[int] = set()
    out: list[list[int]] = []
    for start in range(len(near)):
        if start in seen:
            continue
        seen.add(start)
        group = [start]
        for here in group:
            fresh = [other for other in links[here] if other not in seen]
            seen.update(fresh)
            group += fresh
        out.append(group)
    return out


def dash_of(shape: Form, way: Floats | None = None) -> str:
    """A short, straight piece of line, down its middle and to its ends.

    It points along its longer sides, or the way it's given.
    """
    corners = get_coordinates(shape.edge.minimum_rotated_rectangle)[:4]
    middle = corners.mean(axis=0)
    if way is None:
        sides = np.roll(corners, -1, axis=0) - corners
        way = sides[np.linalg.norm(sides, axis=1).argmax()]
    way = way / np.linalg.norm(way)
    points = get_coordinates(shape.edge)
    reach = (points - middle) @ way
    return path_data(middle + way * np.array([[reach.min()], [reach.max()]]))


def dashes(forms: Sequence[Form]) -> list[str]:
    """The dashes of dotted lines. A square one points to those beside it."""
    middles = np.array([shape.middle for shape in forms])
    out: list[str] = []
    for i, shape in enumerate(forms):
        way: Floats | None = None
        if shape.long < SQUARISH * shape.wide:
            far = np.linalg.norm(middles - middles[i], axis=1)
            near = [j for j in np.argsort(far)[1:3].tolist() if far[j] < 2 * DASH]
            if near:
                ways = middles[near] - middles[i]
                # The one before is behind it, and the one after is ahead.
                way = ways[0] - ways[1] if len(near) > 1 and ways[0] @ ways[1] < 0 else ways[0]
        out.append(dash_of(shape, way))
    return out


def ibx_tracks(shapes: Iterable[Shape]) -> tuple[list[str], list[Floats]]:
    """The dashes of the IBX's tracks in tunnels, and the middles of the other tracks."""
    outlines = [shape["d"] for shape in shapes]
    forms = [form(data) for data in outlines]
    long = [i for i, each in enumerate(forms) if each.long >= DASH]
    lines: list[Floats] = []
    for group in touching([forms[i].edge.buffer(GAP / 2) for i in long]):
        parts = [rings(outlines[long[i]]) for i in group]
        points = np.vstack([ring for part in parts for ring in part])
        corner = np.floor(points.min(axis=0)) - 4
        wide, tall = (np.ceil(points.max(axis=0)) - corner + 5).astype(int).tolist()
        lines += [line + corner for line in tracks_of(ink_of(parts, corner, (wide, tall)))]
    return dashes([each for each in forms if each.long < DASH]), lines


def corners_of(lettering: Lettering) -> Floats:
    x, y, width, height, angle = lettering
    return np.asarray(cv2.boxPoints(((x, y), (width, height), angle)), float)


def boxed(corner: Floats, side: float) -> str:
    return path_data(corner + side * np.array([[0, 0], [1, 0], [1, 1], [0, 1]]), close=True)


def freight(black: Sequence[str], beside: Floats) -> list[Floats]:
    """The thick black lines that run along the IBX's tracks."""
    near = KDTree(beside)
    pieces = [each for each in thick_lines(black) if near.query(each.places())[0].min() < BESIDE]
    out: list[Floats] = []
    for group in touching([box(*each.bounds()).buffer(GAP / 2) for each in pieces]):
        whole = joined([pieces[i] for i in group])
        lines = [line + whole.corner for line in tracks_of(whole.mask)]
        out += [line for line in lines if runs_along(line, beside, near)]
    return out


def short_freight(tracks: Iterable[Shape], beside: Floats) -> list[Floats]:
    """The pieces of freight track between two streets that are by themselves, and clearly lines."""
    near = KDTree(beside)
    forms = [form(shape["d"]) for shape in tracks]
    lines = [
        rings(dash_of(each))[0]
        for each in forms
        if PIECE < each.long < SHORTEST and each.wide < PIECE_WIDE and each.thick > PIECE_THICK
    ]
    return [line for line in lines if runs_along(line, beside, near, PIECE)]


def in_any(shape: Shape, boxes: Sequence[Box]) -> bool:
    x, y = form(shape["d"]).middle
    return any(left < x < right and top < y < bottom for left, top, right, bottom in boxes)


@dataclass(frozen=True)
class Tracks:
    seen: list[Floats]
    under: list[Floats]  # the stretches under streets, which the DEIS leaves out


def bridged(lines: list[Floats], over: BaseGeometry, streets: BaseGeometry) -> Tracks:
    """The tracks with their gaps filled, where something else is drawn over them."""
    lines = [dense(line) for line in lines]
    prepare(over)
    prepare(streets)
    keys = [(i, last) for i in range(len(lines)) for last in (False, True)]
    ends = {key: end_of(lines, key, 0) for key in keys}
    spots = np.array([spot_of(lines, key) for key in keys])
    pairs: list[tuple[float, bool, Key, Key]] = []
    for i, j in KDTree(spots).query_pairs(WIDEST):
        worse = mismatch(ends[keys[i]], ends[keys[j]], CURVES, ASIDE)
        if keys[i][0] == keys[j][0] or worse == np.inf:
            continue
        gap = LineString([spots[i], spots[j]])
        is_under = gap.intersection(streets).length > MOSTLY * gap.length
        is_hidden = gap.length < HIDDEN and gap.intersection(over).length > MOSTLY * gap.length
        if is_under or is_hidden:
            # The nearest of the ends that line up is the same track.
            pairs.append((worse + gap.length / GAP, is_under, keys[i], keys[j]))
    mates: dict[Key, Key] = {}
    under: list[Floats] = []
    used: set[Key] = set()
    for _, is_under, a, b in sorted(pairs):
        if a in used or b in used:
            continue
        used |= {a, b}
        if is_under:
            under.append(np.array([spot_of(lines, a), spot_of(lines, b)]))
        else:
            mates[a], mates[b] = b, a
    seen = [
        smoothed(np.concatenate([inward(lines[i], last=last) for i, last in chain]))
        for chain in chains(range(len(lines)), mates)
    ]
    return Tracks(seen, under)


def off_walls(lines: list[Floats], walls: BaseGeometry, yard: BaseGeometry) -> list[Floats]:
    """The lines that aren't a wall, or the edge of the yard, that was printed thick."""
    prepare(walls)
    prepare(yard)

    def is_on(line: LineString, edges: BaseGeometry) -> bool:
        return line.intersection(edges).length > MOSTLY * line.length

    drawn = [LineString(line) for line in lines]
    return [
        line
        for line, each in zip(lines, drawn, strict=True)
        if not is_on(each, yard) and (each.length > LONGEST_WALL or not is_on(each, walls))
    ]


def without_bites(shape: Shape) -> Polygon:
    """A platform or yard, without the holes and bites that lettering over it left."""
    grown = polygon_of(shape["d"]).buffer(BITE / 2, join_style="mitre")
    whole = max(get_parts(grown).tolist(), key=lambda part: part.area)
    back = Polygon(whole.exterior).buffer(-BITE / 2, join_style="mitre").simplify(OUTLINE)
    return max(get_parts(back).tolist(), key=lambda part: part.area)


def cleaned(shapes: Sequence[Shape]) -> list[Shape]:
    """Streets or parks with smooth sides, without the nicks and specks that lettering left."""
    whole = unary_union([polygon_of(shape["d"]) for shape in shapes])
    filled = whole.buffer(NICK, join_style="mitre").buffer(-2 * NICK, join_style="mitre")
    even = filled.buffer(NICK, join_style="mitre").simplify(OUTLINE)
    out: list[Shape] = []
    for part in get_parts(even).tolist():
        if isinstance(part, Polygon) and part.area > BLOT:
            holes = [hole for hole in part.interiors if Polygon(hole).area > BLOT]
            out.append({"d": outline_of(Polygon(part.exterior, holes))})
    return out


def runs_along(line: Floats, beside: Floats, near: KDTree, shortest: int = SHORTEST) -> bool:
    """Whether a line is long, and near and parallel to the others."""
    line = dense(line)
    if len(line) < shortest:
        return False
    at = line[:: shortest // 4]
    ways = np.gradient(at, axis=0)
    far, spots = near.query(at)
    theirs = beside[np.minimum(spots + 5, len(beside) - 1)] - beside[np.maximum(spots - 5, 0)]
    cosines = np.abs((ways * theirs).sum(axis=1)) / np.maximum(
        np.linalg.norm(ways, axis=1) * np.linalg.norm(theirs, axis=1), 1e-9
    )
    return bool(np.mean((cosines > PARALLEL) & (far < BESIDE)) > 0.6)


def leftover(black: Sequence[str], known: BaseGeometry, unread: Sequence[Polygon]) -> list[Shape]:
    """What is black but isn't part of anything known, mostly lettering that couldn't be read."""
    known_parts, letterings = STRtree(get_parts(known)), STRtree(unread)
    out: list[Shape] = []
    for data in black:
        whole = polygon_of(data)
        # Lettering stays as it is, even where it runs over something else.
        letters = unary_union(
            [whole.intersection(unread[i]) for i in letterings.query(whole, "intersects").tolist()]
        )
        rest = whole.difference(letters)
        for i in known_parts.query(rest, predicate="intersects").tolist():
            rest = rest.difference(known_parts.geometries[i])
        out += [
            {"d": outline_of(part)}
            for part in get_parts(letters.union(rest)).tolist()
            if isinstance(part, Polygon) and part.area > SPECK and part.buffer(-THIN).area > 0
        ]
    return out


def run(inputs: Inputs, out: Path) -> None:
    sheet_map = load_sheet_map(inputs["sheet_map"])
    shapes = sheet_map["shapes"]
    buildings = load_json(inputs["buildings"] / "buildings.json", list[Shape])
    black = [shape["d"] for name in BLACK for shape in shapes.get(name, [])]
    over, markers = symbols(sheet_map), dots(sheet_map)
    prepare(markers)
    red_shapes = [
        shape
        for shape in shapes["ibx-tracks"]
        if not markers.contains(Point(form(shape["d"]).middle))
    ]
    # One dotted line stands for all the tracks there, and other layers draw each of them.
    dotted = load_json(inputs["settings"], Settings)["dotted"]
    dashed, ibx = ibx_tracks(
        shape
        for shape in red_shapes
        if form(shape["d"]).long >= DASH / 2 or not in_any(shape, dotted)
    )
    beside = np.vstack([dense(line) for line in ibx])
    yard = [without_bites(shape) for shape in shapes["yard"]]
    platforms = [without_bites(shape) for shape in shapes["platforms"]]
    walls = [polygon_of(shape["d"]).boundary for shape in buildings]
    edges = [each.boundary.buffer(NEAR + 1) for each in (*yard, *platforms)]
    lines = off_walls(
        freight(black, beside) + short_freight(shapes["freight-tracks"], beside),
        unary_union([wall.buffer(NEAR) for wall in walls]),
        unary_union(edges),
    )
    streets = unary_union([polygon_of(shape["d"]) for shape in shapes["streets"]])
    red, dark = bridged(ibx, over, streets), bridged(lines, over, streets)
    boxes = squares(black)
    unread = [Polygon(corners_of(each)) for each in load_unread(inputs["text"])]
    outlined = [polygon_of(shape["d"]).boundary for name in OUTLINED for shape in shapes[name]]
    known = unary_union(
        [
            over,
            *(wall.buffer(NEAR) for wall in (*walls, *outlined)),
            *edges,
            *(LineString(line).buffer(NEAR) for line in (*red.seen, *dark.seen)),
            *(box(*corner, *(corner + side)).buffer(NEAR) for corner, side in boxes),
        ]
    )
    done: dict[ShapeLayer, list[Shape]] = {
        "ibx-tracks": [{"d": data} for data in [*dashed, *map(path_data, red.seen)]],
        "freight-tracks": [{"d": path_data(line)} for line in dark.seen],
        "ibx-tracks-under": [{"d": path_data(line)} for line in red.under],
        "freight-tracks-under": [{"d": path_data(line)} for line in dark.under],
        "study-area": [{"d": dash_of(form(shape["d"]))} for shape in shapes["study-area"]],
        "no-impact": [{"d": boxed(corner, side)} for corner, side in boxes],
        "other-lines": leftover(black, known, unread),
        "buildings": buildings,
        "yard": [{"d": outline_of(each)} for each in yard],
        "streets": cleaned(shapes["streets"]),
        "parks": cleaned(shapes["parks"]),
        "platforms": [{"d": outline_of(each)} for each in platforms],
        # Without what is left of the parks' borders, which the smooth ones don't follow exactly.
        "park-dots": [shape for shape in shapes["park-dots"] if form(shape["d"]).long < STIPPLE],
        "platform-dots": [
            shape for shape in shapes["platform-dots"] if form(shape["d"]).long < STIPPLE
        ],
    }
    (out / REDRAWN).write_text(json.dumps(done))

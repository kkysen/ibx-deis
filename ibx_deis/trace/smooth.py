"""Redraw what the maps show as the simple shapes it stands for, in place of its traced pixels."""

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations
from pathlib import Path
from typing import TypedDict

import cv2
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import KDTree
from shapely import (
    LinearRing,
    LineString,
    Point,
    Polygon,
    STRtree,
    box,
    get_coordinates,
    get_parts,
    intersects_xy,
    prepare,
    unary_union,
)
from shapely.geometry.base import BaseGeometry

from ibx_deis.existing.tracks import eased
from ibx_deis.files import load_json, load_toml
from ibx_deis.geometry import Floats, TracedLayer, lines_in, load_sheet_map, path_data, rings
from ibx_deis.labels.placed import Lettering, load_unread
from ibx_deis.mapdata import Label, Shape, ShapeLayer
from ibx_deis.mapdata import Point as Spot
from ibx_deis.sheets.catalog import Box
from ibx_deis.step import Inputs
from ibx_deis.trace.black import joined, squares, thick_lines
from ibx_deis.trace.cover import BLACK, dots, polygon_of, symbols
from ibx_deis.trace.footprints import outline_of
from ibx_deis.trace.forms import Form, form
from ibx_deis.trace.hatching import hatched
from ibx_deis.trace.platforms import island, platforms_of
from ibx_deis.trace.signs import diamonds, frames, rectangles, triangles, whole_dots
from ibx_deis.trace.straighten import (
    completed,
    evened,
    straighten,
    without_chamfers,
    without_spikes,
)
from ibx_deis.trace.streets import Name, mended
from ibx_deis.trace.tracks import (
    GAP,
    LOOK,
    End,
    Key,
    between,
    chains,
    dense,
    end_of,
    ink_of,
    inward,
    mismatch,
    smoothed,
    spot_of,
    tracks_of,
    with_true_ends,
)

HIDDEN = 110  # pixels: the longest stretch of track that lettering or a symbol can hide
WIDEST = 240  # pixels: the longest stretch of track that a street can hide
CURVES = np.radians(20)  # the most that a track turns in a gap
ASIDE = 8.0  # pixels: the most that it steps aside in a short gap
SLANT = 0.06  # and in a long one, for each pixel of it
ACROSS = 0.12  # and under a platform, where an end on each side already shows that it goes on
THINNED = 20  # pixels: how much of a track's end a platform that is drawn partly over it thins
EASE = 120  # pixels past a platform that a track led around it takes to get back to its own line
LEVEL = 0.3  # pixels: how much closer to a platform than its farthest a track beside it can be
MOSTLY = 0.4  # the least of a stretch that has to be covered
LONGEST_WALL = 200  # pixels
BITE = 14  # pixels: the widest bite that a letter takes out of a shape
OUTLINE = 1.5  # pixels: how exact the outline of a street or park is
EXACT = 0.5  # and before its hidden sides are worked out from the others
EDGE = 2.0  # pixels: how far around a platform its own black edge is
CHAMFER = 7.0  # pixels: a shorter side across a square corner is only its trace
WALL = 3.0  # pixels: how exact the walls of a yard are
NICK = 3  # pixels: half the widest nick in the side of a street or park
UNSURE = 2.5  # pixels: how much farther than that what's beside lettering was traced wrong
BLOT = 200  # square pixels: a smaller piece or hole is only a speck
STIPPLE = 9  # pixels: the size of the dots on a park
LETTER = 7.0  # pixels: half the widest bite that a letter takes out of the side of a park
FRINGE = 6.0  # pixels: how far around a platform its white and its edge were traced as other things
SCRAP = 500.0  # square pixels: a bigger building beside a platform is a real one
LINE = 2.7  # by `form`: a thicker piece of black isn't a line
BIT = 12  # pixels: the shortest piece of a track that was cut up by something over it
BIT_WIDE = 4.0
BIT_SOLID = 0.6  # the least of its box that a straight piece fills
VIBRATION = 3.3  # pixels: how wide the lines of its hatching are
NOISE = 2.0
NEAR = 5.0  # pixels: ink this close to the edge of something known is part of it
THIN = 1.0  # pixels: half the width of a line that is only a wall or an outline
SPECK = 12.0  # square pixels: less ink than this is nothing
REDRAWN = "redrawn.json"
AROUND = (
    "This is the IBX's track, and the dashed stretch is our estimate. "
    "The Draft EIS maps draw the track running through the station's platform, "
    "which can't be right. "
    "The MTA's Final Scoping Document describes a center platform here, between the two tracks, "
    "so we moved this track to run beside it."
)

DASH = 45  # pixels: shorter pieces of an IBX track are dashes, where it is in a tunnel
SQUARE = 12  # pixels: the longest mark of a dotted line, which can be as wide as it is long
WIDEST = 8  # pixels: wider than any longer mark
SQUARISH = 1.6  # a dash shorter than this many times its width could point either way
BESIDE = 130  # pixels: how far from the IBX's tracks the freight tracks can be
SHORTEST = 48  # pixels: a shorter piece of freight track is something else, such as a letter
PIECE = 22  # pixels: the shortest piece of freight track that is by itself
PIECE_WIDE = 3.5
PIECE_THICK = 1.8  # by `form`
OUTER = 1.3  # pixels: half the width of the outline of a building
BORDER_LONG = (9.0, 40.0)  # pixels: how long the dashes of the study area's border are
BORDER_WIDE = 6.0
BORDER_THICK = 2.5  # by `form`: on most sheets, no wall is this thick
BORDER_APART = 100.0  # pixels: how far from the middle of one dash the next one's can be
BORDER_LINE = 4  # walls don't line up in this many pieces
IN_LINE = np.cos(np.radians(15))
PARALLEL = np.cos(np.radians(25))
# What closes platforms in, besides what is black.
MARKED: tuple[TracedLayer, ...] = ("ibx-stations-edge", "ibx-tracks")
OUTLINED: tuple[TracedLayer, ...] = (
    "substations",
    "severe",
    "moderate",
    "indoor",
)


class Settings(TypedDict):
    dotted: list[Box]  # where the DEIS draws one dotted line for all the tracks
    unprinted: list[tuple[Spot, Spot]]  # where the platforms that it doesn't draw are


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


def is_scrap_of_dot(shape: Form) -> bool:
    """Whether a red mark is what shows of a noise impact's dot under others, and not a dash."""
    return shape.long > SQUARE and shape.wide > WIDEST


def ibx_tracks(
    shapes: Iterable[Shape], dotted: Sequence[Box], replaced: Sequence[Box]
) -> tuple[list[str], list[Floats], list[Floats]]:
    """The dashes of the IBX's tracks in tunnels, and the middles of the other tracks.

    Between those are the short pieces of track that show next to a dotted line.
    """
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
    short = [each for each in forms if each.long < DASH and not in_any(each, replaced)]
    pieces = [each for each in short if each.long >= DASH / 2 and in_any(each, dotted)]
    marks = [each for each in short if not in_any(each, dotted) and not is_scrap_of_dot(each)]
    return dashes(marks), [rings(dash_of(each))[0] for each in pieces], lines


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


def in_any(shape: Form, boxes: Sequence[Box]) -> bool:
    x, y = shape.middle
    return any(left < x < right and top < y < bottom for left, top, right, bottom in boxes)


@dataclass(frozen=True)
class Tracks:
    seen: list[Floats]
    under: list[Floats]  # stretches covered by streets or platforms
    around: list[Floats] = field(default_factory=list)  # led around a platform drawn over them


class InferredTrack(TypedDict):
    line: list[Spot]
    title: str


class TrackDetail(TypedDict):
    box: Box
    seen: list[list[Spot]]
    inferred: list[InferredTrack]
    yard: list[list[Spot]]  # buildings of it, in place of those traced there


class TrackDetails(TypedDict):
    detail: list[TrackDetail]


def with_detail(tracks: Tracks, detail: TrackDetail) -> Tracks:
    """Replace an ambiguous stretch of tracks with the lines read off the original sheets."""
    area = box(*detail["box"])
    prepare(area)
    ends: list[Floats] = []

    def outside(lines: list[Floats]) -> list[Floats]:
        kept: list[Floats] = []
        for line in lines:
            edge = LineString(line)
            if not area.intersects(edge):
                kept.append(line)
                continue
            for piece in lines_in(edge.difference(area)):
                points = get_coordinates(piece)
                kept.append(points)
                ends.extend(point for point in points[[0, -1]] if area.covers(Point(point)))
        return kept

    seen, under = outside(tracks.seen), outside(tracks.under)
    for points in detail["seen"]:
        line = np.asarray(points, float)
        for end in (0, -1):
            if not area.boundary.covers(Point(line[end])):
                continue
            # A small change in sheet alignment can move the cut along the edge.
            near = [point for point in ends if np.linalg.norm(point - line[end]) < NEAR]
            if len(near) == 1:
                line[end] = near[0]
        seen.append(line)
    # The lines from both sides go on into each other without a kink.
    near = [area.distance(LineString(line)) < NEAR for line in seen]
    smooth = iter(eased([line for line, is_near in zip(seen, near, strict=True) if is_near]))
    return Tracks(
        [next(smooth) if is_near else line for line, is_near in zip(seen, near, strict=True)],
        under,
        tracks.around,
    )


def bridged(lines: list[Floats], over: BaseGeometry, streets: BaseGeometry) -> Tracks:
    """The tracks with their gaps filled, where something else is drawn over them."""
    lines = [with_true_ends(line) for line in lines]
    prepare(over)
    prepare(streets)
    keys = [(i, last) for i in range(len(lines)) for last in (False, True)]
    ends = {key: end_of(lines, key, 0) for key in keys}
    spots = np.array([spot_of(lines, key) for key in keys])
    pairs: list[tuple[float, bool, Key, Key]] = []
    for i, j in KDTree(spots).query_pairs(WIDEST):
        step = max(ASIDE, SLANT * float(np.linalg.norm(spots[i] - spots[j])))
        worse = mismatch(ends[keys[i]], ends[keys[j]], CURVES, step)
        if keys[i][0] == keys[j][0] or worse == np.inf:
            continue
        gap = LineString([spots[i], spots[j]])
        is_under = gap.intersection(streets).length > MOSTLY * gap.length
        is_hidden = gap.length < HIDDEN and gap.intersection(over).length > MOSTLY * gap.length
        # What was traced in two parts is cut this far apart.
        is_cut = gap.length < 2 * NEAR
        if is_under or is_hidden or is_cut:
            # The nearest of the ends that line up is the same track.
            pairs.append((worse + gap.length / GAP, is_under, keys[i], keys[j]))
    mates: dict[Key, Key] = {}
    hidden: list[tuple[Key, Key]] = []
    used: set[Key] = set()
    for _, is_under, a, b in sorted(pairs):
        if a in used or b in used:
            continue
        used |= {a, b}
        if is_under:
            hidden.append((a, b))
        else:
            mates[a], mates[b] = b, a
    seen: list[Floats] = []
    finished: dict[Key, End] = {}
    for chain in chains(range(len(lines)), mates):
        line = smoothed(np.concatenate([inward(lines[i], last=last) for i, last in chain]))
        whole = [dense(line)]
        end, last = chain[-1]
        for key, at_last, spot in ((chain[0], False, line[0]), ((end, not last), True, line[-1])):
            finished[key] = replace(end_of(whole, (0, at_last), 0), at=spot)
        seen.append(line)
    return Tracks(seen, [between(finished[a], finished[b]) for a, b in hidden])


def led_around(
    platform: Polygon, first: Floats, second: Floats
) -> tuple[Floats, Floats, Floats] | None:
    """What to keep of two tracks that a platform is drawn between, and the way around its side.

    Each track starts at the platform, and one of them has to run beside it for a while,
    which shows the side to go on along, and how far from it.
    """
    corners = get_coordinates(platform.minimum_rotated_rectangle)[:3]
    sides = np.diff(corners, axis=0)
    size = np.linalg.norm(sides, axis=1)
    way = sides[size.argmax()] / size.max()
    middle = (corners[0] + corners[2]) / 2
    long, half = float(size.max()) / 2, float(size.min()) / 2
    for beside, other, is_first in ((first, second, True), (second, first, False)):
        ahead = way if (other[-1] - beside[-1]) @ way > 0 else -way
        aside = np.array([-ahead[1], ahead[0]])
        along, off = (beside - middle) @ ahead, (beside - middle) @ aside
        clear = (np.abs(along) < long) & (np.abs(off) > half)
        if np.count_nonzero(clear) < LOOK:
            continue
        far = float(off[clear][np.abs(off[clear]).argmax()])
        start = int(np.flatnonzero(clear & (np.abs(off - far) < LEVEL))[0])
        past = np.flatnonzero((other - middle) @ ahead > long + EASE)
        if not len(past):
            continue
        kept, rest = beside[start:], other[past[0] :]
        corner = middle + ahead * long + aside * far
        turn = End((0, True), corner, ahead)
        path = np.vstack((kept[:1], between(turn, end_of([rest], (0, False), 0)), rest[:1]))
        return (kept, rest, path) if is_first else (rest, kept, path[::-1])
    return None


def carried_across(tracks: Tracks, platforms: Sequence[Polygon]) -> Tracks:
    """The tracks with their gaps filled where the DEIS draws a platform on top of one.

    One that runs beside the platform before it crosses it is led around it,
    since a track can't go through a platform. Any other goes on under it.
    """
    lines = [dense(line) for line in tracks.seen]
    under, around = list(tracks.under), list(tracks.around)
    # These already go on, under a street.
    bridged_ends = [Point(line[end]) for line in under for end in (0, -1)]
    joined_up: set[int] = set()
    for platform in platforms:
        beside = [
            (i, last)
            for i, line in enumerate(lines)
            for last in (False, True)
            if len(line) > 2 * THINNED
            and platform.distance(spot := Point(spot_of(lines, (i, last)))) < NEAR
            and not any(spot.distance(end) < 1 for end in bridged_ends)
        ]
        for a, b in combinations(beside, 2):
            gap = LineString([spot_of(lines, a), spot_of(lines, b)])
            if a[0] == b[0] or gap.intersection(platform).length < MOSTLY * gap.length:
                continue
            first, second = (inward(lines[i], last=last)[THINNED:] for i, last in (a, b))
            ends = end_of([first, second], (0, False), 0), end_of([first, second], (1, False), 0)
            if mismatch(*ends, CURVES, max(ASIDE, ACROSS * gap.length)) == np.inf:
                continue
            detour = led_around(platform, first, second)
            if detour is not None:
                for (i, last), whole in zip((a, b), detour[:2], strict=True):
                    lines[i] = inward(whole, last=last)
                joined_up |= {a[0], b[0]}
                around.append(detour[2])
                break
            path = dense(between(*ends))
            covered = np.flatnonzero(intersects_xy(platform, path[:, 0], path[:, 1]))
            if not len(covered):
                continue
            start, stop = int(covered[0]), int(covered[-1])
            for (i, last), whole in (
                (a, np.vstack((path[: start + 1][::-1], first))),
                (b, np.vstack((path[stop:], second))),
            ):
                lines[i] = inward(whole, last=last)
            joined_up |= {a[0], b[0]}
            under.append(path[start : stop + 1])
            break
    # Those that nothing changed keep the few points they had.
    for i in range(len(lines)):
        if i not in joined_up:
            lines[i] = tracks.seen[i]
    return Tracks(lines, under, around)


def off_walls(lines: list[Floats], walls: STRtree, yard: STRtree) -> list[Floats]:
    """The lines that aren't a wall, or the edge of the yard, that was printed thick."""

    def is_on(line: LineString, edges: STRtree) -> bool:
        near = edges.geometries[edges.query(line, "intersects")]
        return line.intersection(unary_union(near)).length > MOSTLY * line.length

    drawn = [LineString(line) for line in lines]
    return [
        line
        for line, each in zip(lines, drawn, strict=True)
        if not is_on(each, yard) and (each.length > LONGEST_WALL or not is_on(each, walls))
    ]


def is_scrap(shape: BaseGeometry, fringe: BaseGeometry) -> bool:
    """Whether a shape is only part of a platform that was traced as something else."""
    return shape.area < SCRAP and shape.intersection(fringe).area > shape.area / 2


def thin_freight(pieces: Sequence[Shape], beside: Floats) -> list[Floats]:
    """The freight tracks on the sheets that printed them no thicker than walls."""
    near = KDTree(beside)
    thin = [
        shape["d"]
        for shape in pieces
        if (each := form(shape["d"])).long > SHORTEST and each.thick < LINE
    ]
    out: list[Floats] = []
    for data in thin:
        parts = [rings(data)]
        corner = np.floor(parts[0][0].min(axis=0)) - 4
        wide, tall = (np.ceil(parts[0][0].max(axis=0)) - corner + 5).astype(int).tolist()
        lines = [line + corner for line in tracks_of(ink_of(parts, corner, (wide, tall)))]
        out += [line for line in lines if runs_along(line, beside, near)]
    bits = [
        rings(dash_of(each))[0]
        for shape in pieces
        if BIT < (each := form(shape["d"])).long <= SHORTEST
        and each.wide < BIT_WIDE
        and each.thick < LINE
        and each.edge.area > BIT_SOLID * each.long * each.wide
    ]
    return out + [line for line in bits if runs_along(line, beside, near, BIT)]


def border_dashes(traced: Sequence[Shape], black: Sequence[Shape]) -> list[str]:
    """The dashes of the study area's border, without the walls that were taken for some.

    Some of the dashes were traced together with buildings, so they are among what is black.
    """
    forms = [form(shape["d"]) for shape in traced]
    for shape in black:
        # Without the outlines of the buildings that a dash touches.
        thick = polygon_of(shape["d"]).buffer(-OUTER).buffer(OUTER)
        for part in get_parts(thick).tolist():
            if not isinstance(part, Polygon) or part.is_empty:
                continue
            each = form(outline_of(part))
            is_dash = BORDER_LONG[0] < each.long < BORDER_LONG[1] and each.wide < BORDER_WIDE
            if is_dash and part.area > BIT_SOLID * each.long * each.wide:
                forms.append(each)
    if not forms:
        return []
    paths = [dash_of(each) for each in forms]
    lines = [rings(path)[0] for path in paths]
    near = KDTree(np.array([line.mean(axis=0) for line in lines])).query_pairs(BORDER_APART)
    pairs = [(i, j) for i, j in near if lines_up(lines[i], lines[j])]
    first, second = np.array(pairs, int).reshape(-1, 2).T
    links = coo_matrix((np.ones(len(pairs)), (first, second)), (len(lines), len(lines)))
    _, line_of = connected_components(links, directed=False)
    count = np.bincount(line_of)[line_of]
    return [
        path
        for path, each, others in zip(paths, forms, count.tolist(), strict=True)
        if others >= BORDER_LINE or (others > 1 and each.thick > BORDER_THICK)
    ]


def lines_up(dash: Floats, other: Floats) -> bool:
    """Whether two dashes are parts of one line."""
    gap = other.mean(axis=0) - dash.mean(axis=0)
    far = float(np.linalg.norm(gap))
    ways = [(each[-1] - each[0]) / np.linalg.norm(each[-1] - each[0]) for each in (dash, other)]
    return far > 0 and all(abs(way @ gap) > IN_LINE * far for way in ways)


def squared(shape: Shape) -> Polygon:
    """A yard, with the straight walls and square corners it was printed with."""
    edge = without_bites(shape).exterior.segmentize(1)
    ring = np.round(get_coordinates(edge)[:-1]).astype(np.int32)
    return Polygon(without_chamfers(straighten(ring, WALL), CHAMFER))


def without_bites(shape: Shape) -> Polygon:
    """A yard, without the holes and bites that lettering over it left."""
    grown = polygon_of(shape["d"]).buffer(BITE / 2, join_style="mitre")
    whole = max(get_parts(grown).tolist(), key=lambda part: part.area)
    back = Polygon(whole.exterior).buffer(-BITE / 2, join_style="mitre").simplify(OUTLINE)
    return max(get_parts(back).tolist(), key=lambda part: part.area)


def without_nicks(parks: BaseGeometry) -> BaseGeometry:
    """Parks without the nicks that their own dots left in their sides."""
    closed = parks.buffer(LETTER, join_style="mitre").buffer(-LETTER, join_style="mitre")
    nicks = [part for part in get_parts(closed.difference(parks)).tolist() if part.area < BLOT]
    return unary_union([parks, *nicks])


def closed_near(shapes: BaseGeometry, letters: BaseGeometry) -> BaseGeometry:
    """Shapes without the bites that lettering took out of them."""
    near = shapes.intersection(letters.buffer(2 * LETTER))
    closed = near.buffer(LETTER, join_style="mitre").buffer(-LETTER, join_style="mitre")
    return shapes.union(closed.intersection(letters))


def names_in(labels: Sequence[Label], unread: Sequence[Lettering]) -> list[Name]:
    """All the lettering, read or not, that could be over a street."""
    out: list[Name] = []
    for label in labels:
        turn = np.radians(label["angle"])
        way = np.array([np.cos(turn), np.sin(turn)])
        out.append(Name(np.array(label["at"], float), way, label["length"], label["size"]))
    for x, y, width, height, angle in unread:
        turn = np.radians(angle if width > height else angle + 90)
        way = np.array([np.cos(turn), np.sin(turn)])
        long, tall = max(width, height), min(width, height)
        out.append(Name(np.array([x, y]) - way * long / 2, way, long, tall))
    return out


def cleaned(whole: BaseGeometry, hidden: BaseGeometry) -> list[Shape]:
    """Streets or parks with smooth sides, without the nicks and specks that lettering left."""
    filled = (
        whole.simplify(EXACT).buffer(NICK, join_style="mitre").buffer(-2 * NICK, join_style="mitre")
    )
    even = filled.buffer(NICK, join_style="mitre").simplify(EXACT)
    out: list[Shape] = []
    for part in get_parts(even).tolist():
        if isinstance(part, Polygon) and part.area > BLOT:
            edge, *holes = (
                get_coordinates(
                    LinearRing(
                        completed(without_spikes(evened(get_coordinates(ring)[:-1])), hidden)
                    ).simplify(OUTLINE)
                )
                for ring in (part.exterior, *part.interiors)
                if Polygon(ring).area > BLOT
            )
            out.append({"d": outline_of(Polygon(edge, holes).buffer(0))})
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


def leftover(black: Sequence[str], known: STRtree, unread: Sequence[Polygon]) -> list[Shape]:
    """What is black but isn't part of anything known, mostly lettering that couldn't be read."""
    letterings = STRtree(unread)
    out: list[Shape] = []
    for data in black:
        whole = polygon_of(data)
        # Lettering stays as it is, even where it runs over something else.
        letters = unary_union(
            [whole.intersection(unread[i]) for i in letterings.query(whole, "intersects").tolist()]
        )
        rest = whole.difference(letters)
        for i in known.query(rest, predicate="intersects").tolist():
            rest = rest.difference(known.geometries[i])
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
    settings = load_json(inputs["settings"], Settings)
    dotted = settings["dotted"]
    details = load_toml(inputs["details"], TrackDetails)["detail"]
    replaced = [detail["box"] for detail in details]
    dashed, pieces, ibx = ibx_tracks(red_shapes, dotted, replaced)
    beside = np.vstack([dense(line) for line in ibx])
    yard = [squared(shape) for shape in shapes["yard"]]
    streets = unary_union([polygon_of(shape["d"]) for shape in shapes["streets"]])
    red = bridged([*ibx, *pieces], over, streets)
    outlines = [*black, *(shape["d"] for name in MARKED for shape in shapes.get(name, []))]
    at_stations = [station["at"] for station in sheet_map["stations"]]
    platforms = platforms_of(outlines, [*red.seen, *red.under], unary_union(yard), at_stations)
    red = carried_across(red, [each.outline() for each in platforms])
    for detail in details:
        red = with_detail(red, detail)
        yard = [each for each in yard if not box(*detail["box"]).contains(each.centroid)]
        yard += [Polygon(corners) for corners in detail["yard"]]
    blocks = [polygon_of(shape["d"]) for shape in buildings]
    walls = [each.boundary.buffer(NEAR) for each in blocks]
    edges = [each.boundary.buffer(NEAR + 1) for each in yard]
    strips = [each.outline(EDGE) for each in platforms]
    thick = off_walls(
        freight(black, beside) + short_freight(shapes["freight-tracks"], beside),
        STRtree(walls),
        STRtree([*edges, *strips]),
    )
    boxes = squares(black)
    letterings = load_unread(inputs["text"])
    unread = [Polygon(corners_of(each)) for each in letterings]
    # The stations' markers aren't drawn, since the platforms and names show where they are.
    stations = triangles(shapes["ibx-stations"], outlines[: -len(shapes["ibx-tracks"])])
    outlined = [
        polygon_of(shape["d"]).boundary
        for each in (*(shapes[name] for name in OUTLINED), stations)
        for shape in each
    ]
    known = STRtree(
        [
            *get_parts(over),
            *walls,
            *(wall.buffer(NEAR) for wall in outlined),
            *edges,
            *strips,
            *(LineString(line).buffer(NEAR) for line in (*red.seen, *thick)),
            *(box(*corner, *(corner + side)).buffer(NEAR) for corner, side in boxes),
        ]
    )
    rest = leftover(black, known, unread)
    dark = bridged(thick + thin_freight(rest, beside), over, streets)
    freights = STRtree([LineString(line).buffer(NEAR) for line in dark.seen])
    unknown_black = leftover([shape["d"] for shape in rest], freights, unread)
    letters = unary_union([over, *unread]).buffer(NICK)
    lines = [LineString(line) for line in (*red.seen, *dark.seen)]
    ink = unary_union([*(polygon_of(shape["d"]) for shape in rest), *lines])
    hidden = letters.buffer(UNSURE).union(ink.buffer(NICK + UNSURE))
    prepare(hidden)
    fringe = unary_union([each.outline(FRINGE) for each in platforms])
    prepare(fringe)
    marks = sheet_map["marks"]
    paved = [polygon_of(shape["d"]) for shape in shapes["streets"]]
    greens = [polygon_of(shape["d"]) for shape in shapes["parks"]]
    roads, stretches = mended(
        [each for each in paved if not is_scrap(each, fringe)],
        names_in(sheet_map["labels"], letterings),
        greens,
    )
    parks = unary_union(greens)
    # The sides that were made straight are known, though lettering covers them.
    unknown = hidden.difference(stretches.boundary.buffer(OUTLINE))
    prepare(unknown)
    tree = STRtree(blocks)
    gaps: list[Shape] = [{"d": outline_of(part)} for part in get_parts(fringe).tolist()]
    under: list[Shape] = [{"d": path_data(line)} for line in red.under]
    under += [{"d": path_data(line), "title": AROUND, "approximate": True} for line in red.around]
    for detail in details:
        for inferred in detail["inferred"]:
            under.append(
                {"d": path_data(inferred["line"]), "title": inferred["title"], "approximate": True}
            )
    done: dict[ShapeLayer, list[Shape]] = {
        # Under the platforms too, whose white was traced as gaps in the ground.
        "ground": [*shapes["ground"], *gaps],
        "ibx-tracks": [{"d": data} for data in [*dashed, *map(path_data, red.seen)]],
        "freight-tracks": [{"d": path_data(line)} for line in dark.seen],
        "ibx-tracks-under": under,
        "freight-tracks-under": [{"d": path_data(line)} for line in dark.under],
        "study-area": [{"d": data} for data in border_dashes(shapes["study-area"], unknown_black)],
        "no-impact": [{"d": boxed(corner, side)} for corner, side in boxes],
        "buildings": [
            shape
            for shape, block in zip(buildings, blocks, strict=True)
            if not is_scrap(block, fringe)
        ],
        "yard": [{"d": outline_of(each)} for each in yard],
        "streets": cleaned(roads, unknown),
        "parks": cleaned(closed_near(without_nicks(parks), letters).difference(stretches), hidden),
        "platforms": [{"d": outline_of(each.outline())} for each in platforms],
        # Without what is left of the parks' borders, which the smooth ones don't follow exactly.
        "park-dots": [shape for shape in shapes["park-dots"] if form(shape["d"]).long < STIPPLE],
        "platforms-estimated": [
            {"d": outline_of(island([*red.seen, *red.under], *ends)), "approximate": True}
            for ends in settings["unprinted"]
        ],
        "platform-dots": [{"d": each.dots()} for each in platforms],
        "ventilation": frames(shapes["ventilation"]),
        "substations": rectangles(shapes["substations"]),
        "moderate": whole_dots(shapes["moderate"], marks.get("moderate", [])),
        "severe": whole_dots(shapes["severe"], marks.get("severe", [])),
        "indoor": diamonds(shapes["indoor"]),
        "vibration-impacts": hatched(shapes["vibration-impacts"], tree, (-1,), VIBRATION),
        "noise-impacts": hatched(shapes["noise-impacts"], tree, (-1, 1), NOISE),
    }
    (out / REDRAWN).write_text(json.dumps(done))

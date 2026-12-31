"""Rebuild the stations' platforms from their printed outlines.

A platform is printed as a white box with rows of dots, so its fill is traced in scraps,
but its black outline and the red tracks beside it still close it in.
Each one is drawn as what it is: a strip of one width, straight or gently curved, with square ends.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np
from shapely import LineString, Point, Polygon, STRtree, get_coordinates, get_parts, unary_union
from shapely.geometry.base import BaseGeometry
from shapely.ops import substring

from ibx_deis.geometry import Floats, path_data, rings
from ibx_deis.mapdata import Point as Spot

BREAK = 1.3  # pixels: half the widest break in a printed outline to close
STROKE = 1.3  # pixels: half the width of a printed outline
BESIDE = 14.0  # pixels: how far from a track a platform can be
AROUND = 30.0  # pixels: how far from a track its outline can be
FULL = (185.0, 240.0)  # pixels: how long a platform is
PART = 75.0  # pixels: the shortest piece of one to look for the rest of
STATION = 300.0  # pixels: how far from a station's marker the middle of its platform can be
WIDE = (4.1, 21.0)  # pixels: how wide it is
NARROW = 3.5  # pixels: the same for a piece of one, which dots can cut lengthwise
FILLED = 0.55  # the least of a strip that has to be inside the outline
BIT = 25.0  # square pixels: a smaller hole in the ink isn't a piece of a platform
NEXT = 70.0  # pixels: how far past the ends of what's known of one to look for more
INSIDE = 0.7  # the least of a piece that has to be in line with the others
SAG = 0.6  # pixels: a strip that bends less than this is straight
STEP = 8.0  # pixels between the points of a curved side
FINE = 2  # pixels of the masks here to one of the map's
INWARD = 0.15  # how much a spot inside the sides counts: dots bite in, and nothing bulges out
STRAY = 2.5  # pixels: a spot farther out than this isn't on the side at all
DOT = 1.1  # pixels: the radius of the dots on a platform
PITCH = 11.0  # pixels from each dot to the next
USUAL = 206.0  # pixels: how long the platforms are that the DEIS draws straight
CLEARANCE = 2.8  # pixels from the middle of a track to an island platform, as at 4 Av
ROW = 0.22  # how far from the middle a row of dots is, as a share of the width


@dataclass(frozen=True)
class Strip:
    """A strip along a parabola, which is as good as an arc for a bend this slight."""

    middle: Floats
    way: Floats
    bend: tuple[float, float, float]
    half: float
    start: float
    stop: float
    filled: float

    @property
    def long(self) -> float:
        return self.stop - self.start

    def at(self, along: Floats, aside: float) -> Floats:
        """Spots on the map, at a distance to the side of the strip's middle."""
        a, b, c = self.bend
        slope = b + 2 * c * along
        size = np.hypot(1, slope)
        x = along - aside * slope / size
        y = a + b * along + c * along**2 + aside / size
        return (
            self.middle + x[:, None] * self.way + y[:, None] * np.array([-self.way[1], self.way[0]])
        )

    def outline(self, more: float = 0.0, *, reach: float | None = None) -> Polygon:
        """Its outline, perhaps wider and longer by some."""
        reach = more if reach is None else reach
        count = 2 if self.bend[2] == 0 else max(3, round(self.long / STEP))
        along = np.linspace(self.start - reach, self.stop + reach, count)
        side = self.half + more
        return Polygon(np.vstack((self.at(along, side), self.at(along, -side)[::-1])))

    def dots(self) -> str:
        """The two rows of dots printed on it."""
        turn = np.arange(12) * np.pi / 6
        circle = DOT * np.column_stack((np.cos(turn), np.sin(turn)))
        count = int((self.long - PITCH) // PITCH)
        first = (self.start + self.stop - count * PITCH) / 2
        along = first + PITCH * (np.arange(count) + 0.25)
        side = 2 * ROW * self.half
        spots = np.vstack((self.at(along, side), self.at(along + PITCH / 2, -side)))
        return "".join(path_data(spot + circle, close=True) for spot in spots)


def strip_of(pieces: Sequence[Polygon]) -> Strip | None:
    """The strip whose sides the pieces touch."""
    corners = get_coordinates(unary_union(pieces).minimum_rotated_rectangle)[:3]
    sides = np.diff(corners, axis=0)
    way = sides[np.linalg.norm(sides, axis=1).argmax()]
    way = way / np.linalg.norm(way)
    middle = (corners[0] + corners[2]) / 2
    turn = np.column_stack((way, [-way[1], way[0]]))
    turned = [(get_coordinates(piece.exterior) - middle) @ turn for piece in pieces]
    every = np.vstack(turned)
    low: Floats = np.floor(every.min(axis=0)) - 1
    size = ((every.max(axis=0) - low + 2) * FINE).astype(int)
    mask = np.zeros((size[1], size[0]), np.uint8)
    cv2.fillPoly(mask, [np.round((each - low) * FINE).astype(np.int32) for each in turned], (1,))
    left, above = low.tolist()
    at = np.flatnonzero(mask.any(axis=0))
    if len(at) < 8:
        return None
    top = mask[:, at].argmax(axis=0)
    bottom = len(mask) - 1 - mask[::-1, at].argmax(axis=0)
    x = np.tile(at / FINE + left, 2)
    y = np.concatenate((bottom, top)) / FINE + above
    side = np.repeat([1.0, -1.0], len(at))

    def fitted(terms: Floats) -> Floats:
        weight = np.ones(len(x))
        found = np.zeros(terms.shape[1])
        for _ in range(12):
            root = np.sqrt(weight)
            found = np.linalg.lstsq(terms * root[:, None], y * root, rcond=None)[0]
            out = side * (y - terms @ found)
            weight = np.where((out < 0) | (out > STRAY), INWARD, 1.0)
        return found

    a, b, half, c = fitted(np.column_stack((np.ones(len(x)), x, side, x**2))).tolist()
    if abs(c) * (float(np.ptp(x)) / 2) ** 2 < SAG:
        a, b, half = fitted(np.column_stack((np.ones(len(x)), x, side))).tolist()
        c = 0.0
    if half <= 0:
        return None
    ends = at[bottom - top > half * FINE] / FINE + left
    if not len(ends):
        return None
    start, stop = float(ends[0]), float(ends[-1])
    area = float(np.count_nonzero(mask)) / FINE**2
    share = area / max(2 * half * (stop - start), 1e-9)
    return Strip(middle, way, (a, b, c), half, start, stop, share)


def grown(strip: Strip, by: float) -> Strip:
    return Strip(
        strip.middle,
        strip.way,
        strip.bend,
        strip.half + by,
        strip.start - by,
        strip.stop + by,
        strip.filled,
    )


def enclosed(outlines: Sequence[str], tracks: STRtree) -> list[Polygon]:
    """Every space that ink near the tracks closes in."""
    ink: list[BaseGeometry] = []
    for data in outlines:
        whole = [ring for ring in rings(data) if len(ring) > 2]
        if whole and len(tracks.query(LineString(whole[0]), "dwithin", distance=AROUND)):
            ink.append(Polygon(whole[0], whole[1:]).buffer(BREAK))
    holes = [
        Polygon(hole)
        for part in get_parts(unary_union(ink)).tolist()
        if isinstance(part, Polygon)
        for hole in part.interiors
    ]
    return [
        hole
        for hole in holes
        if hole.area > BIT and len(tracks.query(hole, "dwithin", distance=BESIDE))
    ]


def whole_strip(piece: Polygon, spaces: STRtree) -> Strip | None:
    """The platform that a piece is of, with the pieces that a symbol cut off from it."""
    strip = strip_of([piece])
    if strip is None or strip.long < PART or strip.filled < FILLED or 2 * strip.half < NARROW:
        return None
    pieces = [piece]
    while strip.long < FULL[0]:
        # A step at a time, since a short piece doesn't show the exact direction of the rest.
        line = strip.outline(STROKE, reach=min(NEXT, FULL[1] - strip.long))
        others = [spaces.geometries[i] for i in spaces.query(line, "intersects").tolist()]
        fresh = [
            each
            for each in others
            if each.intersection(line).area > INSIDE * each.area
            and all(each is not known for known in pieces)
        ]
        if not fresh:
            break
        pieces += fresh
        strip = strip_of(pieces)
        if strip is None:
            return None
    fits = WIDE[0] < 2 * strip.half < WIDE[1] and FULL[0] < strip.long + 2 * BREAK < FULL[1]
    return strip if fits else None


def platforms_of(
    outlines: Sequence[str],
    tracks: Sequence[Floats],
    yard: BaseGeometry,
    stations: Sequence[Spot],
) -> list[Strip]:
    """Every platform along the tracks, from what is printed in black and red."""
    near = STRtree([LineString(line) for line in tracks])
    spaces = [
        space for space in enclosed(outlines, near) if not yard.intersects(Point(space.centroid))
    ]
    tree = STRtree(spaces)
    out: list[Strip] = []
    taken: list[Polygon] = []
    for space in sorted(spaces, key=lambda each: -each.length):
        if any(done.contains(space.representative_point()) for done in taken):
            continue
        strip = whole_strip(space, tree)
        if strip is None:
            continue
        # The space between two tracks can be as long and wide as a platform.
        middle = strip.outline().centroid
        if any(middle.distance(Point(at)) < STATION for at in stations):
            out.append(grown(strip, BREAK + STROKE))
            taken.append(out[-1].outline())
    return out


def island(tracks: Sequence[Floats], first: Spot, last: Spot) -> Polygon:
    """A platform between two tracks, as wide as they allow, and midway between two places."""
    begin, end = np.array(first, float), np.array(last, float)
    way = (end - begin) / np.linalg.norm(end - begin)
    aside = np.array([-way[1], way[0]])
    lines = unary_union([LineString(track) for track in tracks])
    spots: list[Floats] = []
    apart: list[float] = []
    for share in np.linspace(0, 1, 40).tolist():
        at = begin + (end - begin) * share
        across = LineString([at - AROUND * aside, at + AROUND * aside])
        reached = (get_coordinates(across.intersection(lines)) - at) @ aside
        if len(reached) > 1:
            spots.append(at + aside * (reached.min() + reached.max()) / 2)
            apart.append(float(np.ptp(reached)))
    if len(spots) < 2:
        raise ValueError(f"there are no two tracks between {first} and {last}")
    # Without the wiggles of the traced tracks.
    middle = LineString(LineString(spots).simplify(SAG).coords)
    start = (middle.length - USUAL) / 2
    stretch = LineString(substring(middle, start, start + USUAL).coords)
    half = float(np.median(apart)) / 2 - CLEARANCE
    whole = stretch.buffer(half, cap_style="flat", join_style="mitre")
    if not isinstance(whole, Polygon):
        raise TypeError("the platform isn't one shape")
    return whole

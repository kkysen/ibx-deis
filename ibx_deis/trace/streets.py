"""Give streets back their straight sides where their names are printed over them.

The letters reach across a street's side, which leaves it with a bite from each one.
The street is whole before and after its name, so its sides go straight from one to the other.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from shapely import (
    LineString,
    Polygon,
    STRtree,
    box,
    clip_by_rect,
    get_coordinates,
    get_parts,
    intersection,
    linestrings,
    unary_union,
)
from shapely.geometry.base import BaseGeometry

from ibx_deis.geometry import Floats

OUTWARD = range(4, 60, 4)  # pixels past the end of a name to look for the street's sides
REACH = 45.0  # pixels: how far to each side of the name to look
LOOK = 60.0  # pixels: how far past its ends
NARROWEST = 8.0  # pixels: of a street
WIDEST = 60.0
CLEAR = 6  # places at one end where the street has two sides, for it to be enough
ALIKE = 2.5  # pixels: how much wider a street can be at one end of its name
PAVED = 0.65  # the least of a stretch that has to be traced as street already
BOTH_ENDS = 0.45  # and where the street is seen to go on the same past both ends of its name
GREEN = 0.1  # the most of it that can be traced as park
LETTERS = 0.5  # of a name's size: how far its letters go to each side of its middle
HALO = 5.0  # pixels: how far around letters what's traced is a guess
UNPAVED = 0.09  # the most of a stretch that can be seen not to be street
TRIES = 8  # how many pairs of places to try at the ends of a name
SWERVE = 6.0  # pixels: how far its middle can be aside of straight on, along the name
SLANT = 0.04  # and along a long name, for each pixel of it
ASIDE = 8.0  # pixels: how far beside a name's middle the nearest side of its street can be
BUMP = 200.0  # square pixels: what a letter adds to the side of a street is smaller than this
AROUND = 6.0  # pixels: how far from a name such a bump can be


@dataclass(frozen=True)
class Name:
    """Where lettering is: the middle of its left end, its direction, and its size."""

    at: Floats
    way: Floats
    length: float
    size: float

    def spots(self, spots: Sequence[tuple[float, float]]) -> Floats:
        """Spots on the map, given along the name and to the side of it."""
        there = np.array(spots, float)
        return self.at + there @ np.array([self.way, [-self.way[1], self.way[0]]])

    def box(self, half: float) -> BaseGeometry:
        """The strip that goes this far to each side of the middle of the letters."""
        middle = LineString(self.spots([(0, 0), (self.length, 0)]))
        return middle.buffer(half, cap_style="flat")


type Sides = tuple[float, float, float]  # how far along a name, and to its street's two sides


def sides_at(name: Name, alongs: Sequence[float], streets: BaseGeometry) -> list[Sides]:
    """How far to each side of a name its street goes, at the places along it that have one."""
    lines = linestrings([name.spots([(along, -REACH), (along, REACH)]) for along in alongs])
    side = np.array([-name.way[1], name.way[0]])
    parts, of = get_parts(intersection(lines, streets), return_index=True)
    out: dict[int, Sides] = {}
    for part, i in zip(parts.tolist(), of.tolist(), strict=True):
        if i in out or not isinstance(part, LineString) or part.is_empty:
            continue
        low, high = np.sort((get_coordinates(part) - name.at) @ side)[[0, -1]].tolist()
        if low < ASIDE and high > -ASIDE and NARROWEST < high - low < WIDEST:
            out[i] = (alongs[i], low, high)
    return list(out.values())


def steady(sides: Sequence[Sides]) -> list[Sides]:
    """The places at one end of a name where its street is as wide as at most others."""
    if not sides:
        return []
    _, low, high = sorted(sides, key=lambda place: place[2] - place[1])[len(sides) // 2]
    return [place for place in sides if max(abs(place[1] - low), abs(place[2] - high)) < ALIKE]


def under(name: Name, streets: BaseGeometry, parks: BaseGeometry) -> Polygon | None:
    """The stretch of street that a name is printed over, if it is over one."""
    before = sides_at(name, [-out for out in OUTWARD], streets)
    after = sides_at(name, [name.length + out for out in OUTWARD], streets)
    swerve = max(SWERVE, SLANT * name.length)
    # A bite or a crossing changes a street's width, so where it's the same, its sides are whole.
    pairs = [
        (abs((b - a) - (d - c)) + abs(a - c) / 4 + (y - x) / 100, (x, a, b), (y, c, d))
        for x, a, b in before
        for y, c, d in after
        if abs((b - a) - (d - c)) < ALIKE and abs(a + b - c - d) / 2 < swerve
    ]
    # The letters hide less than their boxes, and what's traced beside them is right.
    letters = name.box(LETTERS * name.size + HALO)
    for _, (first, low, high), (last, lower, higher) in sorted(pairs)[:TRIES]:
        ends = [(first, low), (last, lower), (last, higher), (first, high)]
        stretch = Polygon(name.spots(ends))
        if fits(stretch, streets, parks, letters, BOTH_ENDS):
            return stretch
    # Where one end is at a crossing, the sides go on the way the name does.
    clear = max(steady(before), steady(after), key=len)
    if len(clear) < CLEAR:
        return None
    along, low, high = clear[0]
    first, last = min(along, 0.0), max(along, name.length)
    stretch = Polygon(name.spots([(first, low), (last, low), (last, high), (first, high)]))
    # Elsewhere, it's a name beside a street, or one that a street only crosses.
    return stretch if fits(stretch, streets, parks, letters, PAVED) else None


def fits(
    stretch: Polygon,
    streets: BaseGeometry,
    parks: BaseGeometry,
    letters: BaseGeometry,
    paved: float,
) -> bool:
    """Whether a stretch is mostly street already, and nearly all of it where that is seen."""
    missing = stretch.difference(streets)
    if missing.area > (1 - paved) * stretch.area:
        return False
    if stretch.intersection(parks).area > GREEN * stretch.area:
        return False
    return missing.difference(letters).area < UNPAVED * stretch.area


def mended(
    streets: Sequence[BaseGeometry], names: Sequence[Name], parks: Sequence[BaseGeometry] = ()
) -> tuple[BaseGeometry, BaseGeometry]:
    """The streets with straight sides along their names, and only the stretches that are new."""
    tree = STRtree(streets)
    greens = STRtree(parks)
    boxes = [name.box(name.size / 2 + AROUND) for name in names]
    printed = STRtree(boxes)
    stretches: list[Polygon] = []
    bumps: list[BaseGeometry] = []
    for name, beside in zip(names, boxes, strict=True):
        around = LineString(name.spots([(-LOOK, 0), (name.length + LOOK, 0)])).buffer(REACH)
        those = [streets[i] for i in tree.query(around, "intersects").tolist()]
        near = unary_union([clip_by_rect(each, *around.bounds) for each in those])
        green = [parks[i] for i in greens.query(around, "intersects").tolist()]
        stretch = under(name, near, unary_union([clip_by_rect(e, *around.bounds) for e in green]))
        if stretch is None:
            continue
        stretches.append(stretch)
        letters = unary_union([boxes[i] for i in printed.query(around, "intersects").tolist()])
        edge = box(*around.bounds).exterior.buffer(1)
        # Whole pieces, so that a street that crosses isn't cut.
        bumps += [
            part
            for part in get_parts(near.difference(stretch)).tolist()
            if (part.area < BUMP or letters.covers(part))
            and part.intersects(beside)
            and not part.intersects(edge)
        ]
    whole, new = unary_union(streets), unary_union(stretches)
    return whole.difference(unary_union(bumps)).union(new), new

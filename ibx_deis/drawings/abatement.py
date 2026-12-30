"""Noise walls, decks, and 50 mph stretches, traced from the option sheets of App. 11E.

Each option sheet has the frame of the "No Mitigation" sheet of its area,
which the joined map placed.
"""

import itertools
import json
import re
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR
from shapely import Polygon
from shapely.ops import unary_union

from ibx_deis.drawings import pictures
from ibx_deis.files import load_json
from ibx_deis.geometry import (
    Affine,
    Bools,
    Floats,
    Layers,
    from_sheet,
    length,
    load_affine,
    load_registration,
    outline,
    shape_of,
    spot,
    spots,
)
from ibx_deis.mapdata import Mark, MarkLayer, Point, Shape, ShapeLayer
from ibx_deis.raster import Bytes
from ibx_deis.step import Inputs

type Color = tuple[int, int, int]
type Wall = Literal["reflective", "absorptive", "cantilever"]
type Kind = Literal[Wall, "deck", "50mph"]

# In pixels of a sheet's image.
TILE = 320
SPECK = 6  # how many pixels are too few for a dot
LONG = 11  # a dash longer than this shows which way it goes
WIDE = 14  # a dash wider than this has a corner in it
SHORT = 30  # longer dashes are only in absorptive walls
RUN = "---"  # this many short dashes in a row are only in reflective walls
CORNER = 17  # the most between two dashes around a corner
LINK = 32  # the most between two dashes of a line
STRETCH = 60  # how much of a line's end shows which way it goes
NAMED = 12  # how far from a name's glow its letters are
GAP = 75  # a bigger hole in a wall, such as one a name covers
# In map pixels.
SAME = 9  # two sheets drawing one wall
SHORTEST = 22  # of the parts of a wall that another sheet doesn't draw
APART = 150  # one name's spots on different sheets
ASIDE = 60  # from the middle of a 50 mph stretch to its label, right and down

GLOW: Color = (255, 255, 190)  # around the names

TITLES: dict[Wall, str] = {
    "reflective": "Standard reflective noise barrier",
    "absorptive": "Standard absorptive noise barrier",
    "cantilever": "Cantilever noise barrier",
}
WALLS: dict[int, dict[Wall, ShapeLayer]] = {
    1: {
        "reflective": "option-1-reflective",
        "absorptive": "option-1-absorptive",
        "cantilever": "option-1-cantilever",
    },
    2: {
        "reflective": "option-2-reflective",
        "absorptive": "option-2-absorptive",
        "cantilever": "option-2-cantilever",
    },
}
DECKS: dict[int, ShapeLayer] = {1: "option-1-deck", 2: "option-2-deck"}
NAMES: dict[int, MarkLayer] = {1: "option-1-names", 2: "option-2-names"}
NAME = re.compile(r"NW\d+|DS\d+(_NW\d+)?")


class Traced(TypedDict):
    """A shape on one sheet, in pixels of its image."""

    page: int
    option: int
    kind: Kind
    xy: list[Point]


@dataclass(frozen=True, eq=False)
class Dash:
    """A dash or dot of a line, in pixels of a sheet's image."""

    path: Floats  # along its middle, from end to end, or only the center of a dot
    size: float  # its length

    @property
    def dot(self) -> bool:
        """Whether it's too short to show which way its line goes."""
        return len(self.path) == 1

    def turned(self) -> "Dash":
        return Dash(self.path[::-1], self.size)


@dataclass(frozen=True, eq=False)
class Names:
    """Where a sheet's names may hide a line, and the dashes that are left of all lines."""

    glow: Bytes
    dashes: Bytes


type Chain = list[Dash]  # in order, each turned the same way along the line


class Named(TypedDict):
    page: int
    option: int
    text: str
    at: Point


class Area(TypedDict):
    """Everything traced on an area's sheets."""

    base: int  # the page of its "No Mitigation" sheet
    shapes: list[Traced]
    names: list[Named]


class AreaSettings(TypedDict):
    base: int
    frame: tuple[int, int, int, int]


def near(image: Bytes, rgb: Color, off: int) -> Bytes:
    """Which pixels are at most so far off a color in any channel."""
    color = np.array(rgb[::-1])
    low, high = (np.clip(color + by, 0, 255).astype(np.uint8) for by in (-off, off))
    return cv2.inRange(image, low, high).astype(np.uint8, copy=False) & 1


def disk(size: int) -> Bytes:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)).astype(np.uint8)


def morph(mask: Bytes, how: int, size: int) -> Bytes:
    """Open or close a mask, a tile at a time, without those that nothing is near."""
    brush = disk(size)
    out = np.zeros_like(mask)
    height, width = mask.shape
    for top in range(0, height, TILE):
        for left in range(0, width, TILE):
            # Each of the two passes reaches half of the brush's size.
            y, x = max(0, top - size), max(0, left - size)
            around = mask[y : top + TILE + size, x : left + TILE + size]
            if around.any():
                done = cv2.morphologyEx(around, how, brush)
                target = out[top : top + TILE, left : left + TILE]
                target[:] = done[top - y :, left - x :][: target.shape[0], : target.shape[1]]
    return out


def pieces(mask: Bytes, least: int) -> list[Floats]:
    """The pixels of each blob of at least so many."""
    count, ids, stats, _ = cv2.connectedComponentsWithStats(mask)
    found: list[Floats] = []
    for i in range(1, count):
        x, y, w, h, area = stats[i].tolist()
        if area >= least:
            ys, xs = np.nonzero(ids[y : y + h, x : x + w] == i)
            found.append(np.column_stack((xs + x, ys + y)).astype(float))
    return found


def steps_from(start: int, blob: Floats) -> Floats:
    """How many steps through a blob each of its pixels is from one of them."""
    places = {(int(x), int(y)): i for i, (x, y) in enumerate(blob.tolist())}
    steps = np.full(len(blob), -1.0)
    steps[start] = 0
    queue = deque([start])
    while queue:
        i = queue.popleft()
        x, y = int(blob[i, 0]), int(blob[i, 1])
        for near_by in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            j = places.get(near_by)
            if j is not None and steps[j] < 0:
                steps[j] = steps[i] + 1
                queue.append(j)
    return steps


def bent(blob: Floats) -> Floats:
    """The path along the middle of a dash that turns a corner."""
    # What's farthest from anywhere in it is at one end.
    along = steps_from(int(steps_from(0, blob).argmax()), blob)
    slices = (along // 6).astype(int)
    path = np.array([blob[slices == i].mean(axis=0) for i in np.unique(slices)])
    return cv2.approxPolyDP(path.astype(np.float32)[:, None], 2.5, False)[:, 0].astype(float)


def dash_of(ink: Floats, blob: Floats) -> Dash:
    center = ink.mean(axis=0)
    _, ways = np.linalg.eigh(np.cov((ink - center).T))
    along, across = ((ink - center) @ ways[:, i] for i in (1, 0))
    low, high = float(along.min()), float(along.max())
    size, wide = high - low, float(np.ptp(across))
    # Around a corner, a dash leaves most of its box empty.
    if size > LONG and wide > WIDE and len(ink) < size * wide / 2:
        path = bent(blob)
        if len(path) > 1:
            return Dash(path, length(path))
    if size > LONG and size > 1.8 * wide:
        return Dash(center + np.array([[low], [high]]) * ways[:, 1], size)
    return Dash(center[None], size)


def dashes_of(mask: Bytes) -> list[Dash]:
    """A mask's dashes and dots, longest first, each with the crumbs right at its edge."""
    out: list[Dash] = []
    for blob in pieces(cv2.dilate(mask, disk(3)).astype(np.uint8), 12):
        at = blob.astype(int)
        ink = blob[mask[at[:, 1], at[:, 0]] > 0]
        if len(ink) >= SPECK:
            out.append(dash_of(ink, blob))
    return sorted(out, key=lambda dash: -dash.size)


def heading(line: Floats) -> Floats:
    along = line[-1] - line[0]
    return along / max(float(np.linalg.norm(along)), 1e-9)


def ending(line: Floats) -> Floats:
    """The last part of a line, after any corner, long enough to tell which way it goes."""
    first = len(line) - 2
    while first > 0 and np.linalg.norm(line[first] - line[-1]) < STRETCH:
        if heading(line[first - 1 : first + 1]) @ heading(line[first:]) < 0.8:
            break
        first -= 1
    return line[max(first, 0) :]


def points_of(chain: Chain) -> Floats:
    """The points of a line through dashes: short ones' middles, which are surer than their ends."""
    parts = [
        dash.path if dash.size > SHORT or len(dash.path) > 2 else dash.path.mean(axis=0)[None]
        for dash in chain
    ]
    return np.vstack(parts)


def way_on(chain: Chain) -> Floats | None:
    """Which way a chain of dashes goes on from its last one, unless it's only a dot."""
    last = chain[-1]
    own = None if last.dot else heading(last.path[-2:])
    if len(chain) == 1 or (own is not None and last.size > SHORT):
        return own
    along = heading(ending(points_of(chain)))
    return along if own is None or own @ along > 0.93 else own


def back(chain: Chain) -> Chain:
    return [dash.turned() for dash in reversed(chain)]


def following(chain: Chain, free: list[Dash]) -> tuple[int, Dash] | None:
    """The nearest dash that continues a chain, and which of the free ones it is."""
    way = way_on(chain)
    if way is None:
        return None
    end = chain[-1].path[-1] + (way * chain[-1].size / 2 if chain[-1].dot else 0)
    best: tuple[int, Dash] | None = None
    nearest = float(LINK)
    for i, dash in enumerate(free):
        if np.abs(dash.path[0] - end).max() > LINK + dash.size:
            continue
        for turned in (dash,) if dash.dot else (dash, dash.turned()):
            own = way if dash.dot else heading(turned.path[:2])
            step = turned.path[0] - end - (way * dash.size / 2 if dash.dot else 0)
            ahead = float(step @ way)
            side = abs(float(way[0] * step[1] - way[1] * step[0]))
            # A line beside this one is further to the side than any bend goes in one gap.
            if -4 < ahead < nearest and side < 4 + 0.35 * max(ahead, 0) and own @ way > 0.85:
                best, nearest = (i, turned), ahead
    return best


def extend(chain: Chain, free: list[Dash]) -> None:
    while (found := following(chain, free)) is not None:
        i, dash = found
        chain.append(dash)
        del free[i]


def chains(dashes: list[Dash]) -> list[Chain]:
    """Dashes in the order their lines run, by starting at the longest and following both ways.

    Joining all dashes near each other instead would also join lines that run side by side.
    """
    free = list(dashes)
    out: list[Chain] = []
    while free:
        chain = [free.pop(0)]
        extend(chain, free)
        chain = back(chain)
        extend(chain, free)
        out.append(chain)
    return out


def alike(a: Chain, b: Chain) -> bool:
    """Whether two chains can be one wall. Dots by themselves can be part of either kind."""
    sizes = [max(dash.size for dash in chain) for chain in (a, b) if any(not d.dot for d in chain)]
    return len(sizes) < 2 or (sizes[0] > SHORT) == (sizes[1] > SHORT)


def doubles_back(first: Chain, second: Chain) -> bool:
    """Whether one chain and then another would turn around, as between lines side by side."""
    out, into = way_on(first), way_on(back(second))
    return out is not None and into is not None and float(out @ into) > 0.8


def around_corners(found: list[Chain]) -> list[Chain]:
    """Chains, linked where one ends right at another's end, whichever way that one goes."""
    found = list(found)
    while True:
        best: tuple[int, int, Chain] | None = None
        nearest = float(CORNER)
        for i, a in enumerate(found):
            for j, b in enumerate(found[:i]):
                for first in (a, back(a)):
                    for second in (b, back(b)):
                        out, into = first[-1], second[0]
                        gap = float(np.linalg.norm(into.path[0] - out.path[-1]))
                        gap -= sum(dash.size / 2 for dash in (out, into) if dash.dot)
                        if gap < nearest and alike(a, b) and not doubles_back(first, second):
                            best, nearest = (i, j, first + second), gap
        if best is None:
            return found
        i, j, both = best
        found[j] = both
        del found[i]


def trimmed(chain: Chain) -> Chain:
    """A chain without a dot at its end that's off to a side, such as a crumb of something else."""
    while len(chain) > 2 and chain[-1].dot:
        way = way_on(chain[:-1])
        step = heading(np.array([chain[-2].path[-1], chain[-1].path[0]]))
        if way is None or way @ step > 0.8:
            break
        chain = chain[:-1]
    return chain


def end_of(chain: Chain) -> Floats:
    """The last point of a chain's line.

    A dot's center is off to a side when something covers half of it,
    and so close to the end even a little would look like a turn,
    so a last dot only says how far the line goes.
    """
    last = chain[-1]
    way = way_on(chain[:-1]) if last.dot and len(chain) > 1 else None
    if way is None:
        return last.path[-1]
    before = points_of(chain[:-1])[-1]
    return before + way * ((last.path[0] - before) @ way + last.size / 2)


def before_end(chain: Chain) -> Floats:
    """The points of a chain's last dash, except the one that `end_of` finds."""
    points = points_of(chain[-1:])
    return points[:-1] if len(points) > 1 or chain[-1].dot else points


def center_line(chain: Chain) -> Floats:
    """A line through a chain's dashes, or a point twice for a dot by itself."""
    chain = back(trimmed(back(trimmed(chain))))
    if len(chain) == 1:
        return np.vstack((chain[0].path[0], chain[0].path[1:-1], chain[0].path[-1]))
    turned = back(chain)
    middle = [points_of([dash]) for dash in chain[1:-1]]
    return np.vstack(
        (end_of(turned), before_end(turned)[::-1], *middle, before_end(chain), end_of(chain))
    )


def around(mask: Bytes, x: int, y: int, reach: int) -> bool:
    """Whether a mask has anything near a point."""
    left, top = max(0, x - reach), max(0, y - reach)
    return bool(mask[top : y + reach + 1, left : x + reach + 1].any())


def covered(a: Floats, b: Floats, names: Names) -> bool:
    """Whether names cover the whole way between two points, with no other line's dashes there."""
    count = max(2, int(np.linalg.norm(b - a) / 5))
    way: list[tuple[int, int]] = np.linspace(a, b, count).round().astype(int).tolist()
    return all(around(names.glow, x, y, NAMED) for x, y in way) and not any(
        around(names.dashes, x, y, SAME) for x, y in way[3:-3]
    )


def connected(a: Floats, b: Floats, names: Names | None = None) -> Floats | None:
    """Two pieces as one, if one continues the other across a small gap, or one that names cover."""
    if length(a) < LONG:
        return None
    for first, second in ((a, b), (a, b[::-1]), (a[::-1], b), (a[::-1], b[::-1])):
        step = second[0] - first[-1]
        gap = float(np.linalg.norm(step))
        ahead = heading(ending(first))
        side = abs(ahead[0] * step[1] - ahead[1] * step[0])
        small = np.linalg.norm(second[-1] - second[0]) < 25
        in_line = small or ahead @ -heading(ending(second[::-1])) > 0.93
        if gap > 2 * GAP or side > 7 + gap * 0.12 or step @ ahead < -8 or not in_line:
            continue
        if gap < GAP or (names is not None and covered(first[-1], second[0], names)):
            return np.vstack((first, second[-1:] if small else second))
    return None


def join(parts: list[Floats], names: Names | None = None) -> list[Floats]:
    """Connect pieces of lines, each to the nearest one that continues it."""
    parts = sorted(parts, key=lambda p: -float(np.linalg.norm(p[-1] - p[0])))
    i = 0
    while i < len(parts):
        whole = length(parts[i])
        both = [
            (length(line) - whole - length(parts[j]), j, line)
            for j in range(i + 1, len(parts))
            if (line := connected(parts[i], parts[j], names)) is not None
        ]
        if both:
            _, j, parts[i] = min(both, key=lambda found: found[:2])
            del parts[j]
            # A longer piece may now meet one that was passed over.
            i = -1
        i += 1
    return parts


def reaching(side: Floats, long: list[Floats]) -> Floats | None:
    """A short line, up to the ends of the long ones it meets, if it meets any."""
    ends = np.array([line[i] for line in long for i in (0, -1)]).reshape(-1, 2)
    met = False
    for _ in range(2):
        side = side[::-1]
        steps = ends - side[-1]
        far = np.linalg.norm(steps, axis=1)
        far[steps @ heading(side) <= 0] = np.inf
        if len(ends) and far.min() < LINK:
            met = True
            side = np.vstack((side, ends[far.argmin()]))
    return side if met else None


def pattern(chain: Chain) -> Wall | None:
    """Which kind of wall a chain's dashes are for, if there are enough to tell."""
    if any(dash.size > SHORT for dash in chain):
        return "absorptive"
    plain = "".join("." if dash.dot else "-" for dash in chain)
    return "reflective" if RUN in plain else None


def by_pattern(chain: Chain) -> list[Chain]:
    """A chain's parts of one kind each. Walls of both kinds continue each other on some sheets."""
    signs = "".join("." if d.dot else "=" if d.size > SHORT else "-" for d in chain)
    if "=" not in signs:
        return [chain]
    cuts = [0]
    for run in re.finditer(rf"{RUN}+(\.*{RUN}+)*", signs):
        # Only dots before or after a run are the last dashes of the same wall, partly covered.
        start = run.start() if "=" in signs[: run.start()] else 0
        end = run.end() if "=" in signs[run.end() :] else len(signs)
        cuts += [start, end]
    cuts = sorted({*cuts, len(signs)})
    return [chain[a:b] for a, b in itertools.pairwise(cuts)]


def split_lines(chain: Chain) -> list[tuple[Wall | None, Floats]]:
    """A chain's lines by kind, each up to where the next one starts."""
    parts = by_pattern(chain)
    found = [center_line(part) for part in parts]
    for i, (a, b) in enumerate(itertools.pairwise(found)):
        between = (a[-1:] + b[:1]) / 2
        found[i], found[i + 1] = np.vstack((a, between)), np.vstack((between, b))
    return [(pattern(part), line) for part, line in zip(parts, found, strict=True)]


def lines(mask: Bytes, least_length: float, glow: Bytes | None = None) -> list[Floats]:
    """The center lines of a mask's dashed lines, which the names' glow may cover parts of."""
    parts = [
        part for chain in around_corners(chains(dashes_of(mask))) for part in split_lines(chain)
    ]
    names = None if glow is None else Names(glow, mask)
    unsure = [line for kind, line in parts if kind is None]
    found = join([line for kind, line in parts if kind == "absorptive"] + unsure, names)
    left = [line for line in found if any(line is other for other in unsure)]
    found = [line for line in found if not any(line is other for other in left)]
    found += join([line for kind, line in parts if kind == "reflective"] + left, names)
    long = [line for line in found if length(line) >= least_length]
    # A short side of a wall, whose corners went to the sides it meets.
    sides = [line for line in found if SHORT < length(line) < least_length]
    return long + [side for short in sides if (side := reaching(short, long)) is not None]


def read(engine: RapidOCR, image: Bytes) -> list[tuple[str, Point]]:
    """The NW and DS names: black on a pale yellow glow, turned along the wall."""
    glow = morph(near(image, GLOW, 22), cv2.MORPH_CLOSE, 15)
    out: list[tuple[str, Point]] = []
    for blob in pieces(glow, 700):
        (cx, cy), (w, h), angle = cv2.minAreaRect(blob.astype(np.float32))
        if w < h:
            w, h, angle = h, w, angle - 90
        if not (20 < h < 70 and 50 < w < 260):
            continue
        texts: list[tuple[float, str]] = []
        for turn in (angle, angle + 180):
            m = cv2.getRotationMatrix2D((cx, cy), turn, 2.5)
            m[0, 2] += w * 1.25 + 30 - cx
            m[1, 2] += h * 1.25 + 30 - cy
            size = (round(w * 2.5 + 60), round(h * 2.5 + 60))
            crop = cv2.warpAffine(image, m, size, borderValue=(204, 204, 204))
            result, _ = engine(crop, use_det=False, use_cls=False)
            for text, score in result or []:
                plain = re.sub(r"[^A-Z0-9_]", "", text.upper().replace("O", "0"))
                texts.append((float(score), plain))
        good = [found for found in texts if NAME.fullmatch(found[1])]
        out.append((max(good or texts)[1], (cx, cy)))
    return out


def distance(point: Floats, line: Floats) -> float:
    a, b = line[:-1], line[1:]
    whole = np.maximum(((b - a) ** 2).sum(axis=1), 1e-9)
    t = np.clip(((point - a) * (b - a)).sum(axis=1) / whole, 0, 1)
    return float(np.linalg.norm(a + t[:, None] * (b - a) - point, axis=1).min())


def trace(image: Bytes, plain: Bytes) -> list[tuple[Kind, Floats]]:
    """What an option sheet draws that the same area's plain sheet doesn't."""

    def only_here(rgb: Color, off: int) -> Bytes:
        there = cv2.dilate(near(plain, rgb, off + 15), disk(7))
        return near(image, rgb, off) & (1 - there).astype(np.uint8)

    out: list[tuple[Kind, Floats]] = []
    teal = only_here((0, 255, 197), 45) | only_here((115, 240, 222), 30)
    _, _, stats, centers = cv2.connectedComponentsWithStats(teal)
    dashes = [
        (max(w, h), center)
        for (_, _, w, h, area), center in zip(stats[1:].tolist(), centers[1:], strict=True)
        if area >= 6
    ]
    for line in lines(teal, 60, near(image, GLOW, 22)):
        # Absorptive walls have long dashes, and reflective ones only dots.
        longest = max((size for size, at in dashes if distance(at, line) < 6), default=0)
        out.append(("absorptive" if longest >= SHORT else "reflective", line))
    out += [("cantilever", line) for line in lines(only_here((85, 255, 0), 40), 60)]
    out += [("50mph", line) for line in lines(only_here((230, 230, 0), 28), 250)]
    deck = morph(only_here((255, 170, 0), 40), cv2.MORPH_CLOSE, 61)
    deck = morph(deck, cv2.MORPH_OPEN, 41)
    for contour in cv2.findContours(deck, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        if cv2.contourArea(contour) > 15000:
            out.append(("deck", cv2.approxPolyDP(contour, 5, True)[:, 0].astype(float)))
    return out


def run_area(inputs: Inputs, out: Path) -> None:
    settings = load_json(inputs["settings"], AreaSettings)
    base = settings["base"]
    left, top, right, bottom = settings["frame"]
    engine = RapidOCR(intra_op_num_threads=1)

    def load(page: int) -> Bytes:
        return pictures.load(inputs["pictures"], page)[top:bottom, left:right]

    def on_sheet(points: Floats) -> list[Point]:
        return [(round(x + left, 3), round(y + top, 3)) for x, y in points.tolist()]

    area: Area = {"base": base, "shapes": [], "names": []}
    plain = load(base)
    for option in (1, 2):
        page = base + option
        image = load(page)
        for text, at in read(engine, image):
            [place] = on_sheet(np.array([at]))
            area["names"].append({"page": page, "option": option, "text": text, "at": place})
        for kind, line in trace(image, plain):
            area["shapes"].append(
                {"page": page, "option": option, "kind": kind, "xy": on_sheet(line)}
            )
    (out / "area.json").write_text(json.dumps(area))


def merge(shapes: list[Traced]) -> list[Traced]:
    """Drop the parts of a wall another sheet already draws, keeping the longest."""
    kept: list[Traced] = []
    for shape in sorted(shapes, key=lambda s: -length(np.array(s["xy"]))):
        line = np.array(shape["xy"])
        steps = [
            np.linspace(a, b, max(2, int(np.linalg.norm(b - a) / 6)))
            for a, b in zip(line, line[1:], strict=False)
        ]
        points = np.vstack(steps)
        rivals = [
            np.array(other["xy"])
            for other in kept
            if other["option"] == shape["option"]
            and (other["kind"] == "50mph") == (shape["kind"] == "50mph")
        ]
        new: Bools = np.array([all(distance(p, r) > SAME for r in rivals) for p in points])
        runs = np.split(np.arange(len(points)), np.flatnonzero(np.diff(new)) + 1)
        for run in runs:
            if new[run[0]] and len(run) > 1 and length(points[run]) > SHORTEST:
                part = points[run].astype(np.float32)[:, None]
                simple = cv2.approxPolyDP(part, 0.7, False)[:, 0].astype(float)
                kept.append({**shape, "xy": spots(simple)})
    return kept


class PartlyAbsorptive(TypedDict):
    pages: list[int]
    south_of: float


class Settings(TypedDict):
    deck_pages: tuple[int, int]
    absorptive_pages: list[int]
    partly_absorptive: PartlyAbsorptive
    names: dict[str, str]


def kinds_of(
    kind: Wall, page: int, line: Floats, affine: Affine, settings: Settings
) -> list[tuple[Wall, Floats]]:
    """A wall's parts by kind, by the DEIS's tables where its sheets don't show it well."""
    if page in settings["absorptive_pages"]:
        return [("absorptive", line)]
    partly = settings["partly_absorptive"]
    if page in partly["pages"]:
        # With a point right where the kind changes, which both parts keep.
        north = affine.to_feet(line)[:, 1] - partly["south_of"]
        for i in np.flatnonzero(north[:-1] * north[1:] < 0)[::-1].tolist():
            at = line[i] + (line[i + 1] - line[i]) * north[i] / (north[i] - north[i + 1])
            line, north = np.insert(line, i + 1, at, axis=0), np.insert(north, i + 1, 0)
        return [("reflective", line[north >= 0]), ("absorptive", line[north <= 0])]
    return [(kind, line)]


def decks(shapes: list[Traced], pages: tuple[int, int]) -> list[Shape]:
    """Decks, joined where two sheets draw parts of one."""
    first, last = pages
    found = [
        Polygon(shape["xy"]).buffer(4)
        for shape in shapes
        if shape["kind"] == "deck" and first <= shape["page"] <= last
    ]
    whole = unary_union(found)
    parts = getattr(whole, "geoms", [whole]) if found else []
    outlines = (outline(part.buffer(-4).simplify(2)) for part in parts)
    return [shape_of(points, "Deck structure", close=True) for points in outlines]


def name_marks(names: list[Named], corrections: dict[str, str]) -> list[Mark]:
    """The names, once for each wall. Every sheet that shows a wall repeats its name."""
    found: dict[str, list[Floats]] = {}
    for named in names:
        text = corrections.get(named["text"], named["text"])
        text = re.sub(r"^(DS\d+)(NW\d+)$", r"\1_\2", text)
        at = np.array(named["at"])
        if NAME.fullmatch(text):
            others = found.setdefault(text, [])
            if all(np.linalg.norm(at - other) > APART for other in others):
                others.append(at)
    return [{"at": spot(at), "label": text} for text, places in found.items() for at in places]


def run_layers(inputs: Inputs, out: Path) -> None:
    settings = load_json(inputs["settings"], Settings)
    affine = load_affine(inputs["affine"])
    registration = load_registration(inputs["registration"])
    traced: list[Traced] = []
    names: list[Named] = []
    areas = [
        load_json(path / "area.json", Area)
        for name, path in inputs.items()
        if name.startswith("area-")
    ]
    for area in sorted(areas, key=lambda area: area["base"]):

        def on_map(xy: list[Point], base: int = area["base"]) -> Floats:
            return from_sheet(registration, "11E", base, xy)

        traced += [{**shape, "xy": spots(on_map(shape["xy"]))} for shape in area["shapes"]]
        names += [{**name, "at": spot(on_map([name["at"]])[0])} for name in area["names"]]

    shapes: dict[ShapeLayer, list[Shape]] = {"speed-limit": []}
    marks: dict[MarkLayer, list[Mark]] = {"speed-limit": []}
    merged = merge([shape for shape in traced if shape["kind"] != "deck"])
    for option in (1, 2):
        shapes[DECKS[option]] = decks(
            [shape for shape in traced if shape["option"] == option], settings["deck_pages"]
        )
        walls: dict[Wall, list[Shape]] = {kind: [] for kind in TITLES}
        for shape in merged:
            kind = shape["kind"]
            if shape["option"] != option or kind == "deck" or kind == "50mph":
                continue
            line = np.array(shape["xy"])
            for each, part in kinds_of(kind, shape["page"], line, affine, settings):
                if len(part) > 1:
                    walls[each].append(shape_of(part, TITLES[each]))
        for kind, drawn in walls.items():
            shapes[WALLS[option][kind]] = drawn
        marks[NAMES[option]] = name_marks(
            [name for name in names if name["option"] == option], settings["names"]
        )
    for shape in merged:
        if shape["kind"] == "50mph" and shape["option"] == 1:
            line = np.array(shape["xy"])
            shapes["speed-limit"].append(shape_of(line, "50 mph speed limit"))
            marks["speed-limit"].append(
                {"at": spot(line[len(line) // 2] + ASIDE), "label": "50 MPH"}
            )
    layers: Layers = {"shapes": shapes, "marks": marks}
    (out / "layers.json").write_text(json.dumps(layers))

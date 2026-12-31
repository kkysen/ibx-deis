"""Give a traced building the straight walls and square corners that its pixels only suggest."""

import cv2
import numpy as np
from numpy.typing import NDArray
from shapely import LinearRing, LineString, Point, Polygon, contains_xy, get_coordinates
from shapely.geometry.base import BaseGeometry

from ibx_deis.geometry import Floats
from ibx_deis.raster import Bytes

type Side = tuple[Floats, Floats]  # a point on it and its direction

SQUARE = np.radians(
    14
)  # how far from the building's own direction a wall is still made square to it
JOG = 1.2  # pixels: parallel walls closer than this are one wall
DENT = 7  # pixels: nicks in a wall narrower than this are filled
STRAY = 3.0  # pixels: how far a fitted corner may be from the traced one
STEP = 3.0  # pixels: between the points that tell whether a side is hidden
SEEN = 45.0  # pixels: how much of a side to look at, beside where it's hidden
LEAST = 9.0  # pixels: the least of a side that tells its direction
WOBBLE = 0.8  # pixels: how far from straight what's seen of a side can be
TURN = np.radians(7)  # two sides that differ by less than this are one side
SHIFT = 3.0  # pixels: how far beside each other they can be
MOVED = 16.0  # pixels: how far a hidden side can be from where it was traced
EVERY = 2.0  # pixels: between the points that tell how straight a side is
ROUGH = 5.0  # pixels: how far a trace can stray from a straight side
LONG = 40  # pixels: the least length of a side to make straight
FLAT = 1.2  # pixels: how close to straight most of it is
BOWED = 0.7  # pixels: how far the middle of a side can be from in line with its ends
SPIKE = 200.0  # square pixels: a bump or bite in a side is smaller than this
SKIPPED = 4  # the most points beside a hidden stretch that can be wrong too
PAST = 6.0  # pixels: how far outside of what hides it a corner can be


def corners_of(ring: NDArray[np.int32], tolerance: float) -> list[int]:
    """The places in the ring where it turns."""
    simple = cv2.approxPolyDP(ring[:, None, :], tolerance, True)[:, 0, :]
    where = {(x, y): i for i, (x, y) in reversed(list(enumerate(ring.tolist())))}
    return sorted({where[x, y] for x, y in simple.tolist()})


def direction_of(sides: Floats) -> float:
    """The direction, of two at right angles, that most of the walls' length runs in."""
    angles = np.arctan2(sides[:, 1], sides[:, 0])
    lengths = np.hypot(*sides.T)
    # Four times an angle is the same for walls at right angles.
    return float(np.angle((lengths**2 * np.exp(4j * angles)).sum()) / 4)


def cross(a: Floats, b: Floats) -> float:
    return float(a[0] * b[1] - a[1] * b[0])


def straighten(ring: NDArray[np.int32], tolerance: float) -> Floats:
    """The corners of the walls that fit a traced outline best."""
    at = corners_of(ring, tolerance)
    points = ring.astype(float)
    corners = points[at]
    if len(at) < 4:
        return corners
    runs = [
        points[a : b + 1] if a < b else np.vstack((points[a:], points[: b + 1]))
        for a, b in zip(at, [*at[1:], at[0]], strict=True)
    ]
    main = direction_of(np.array([run[-1] - run[0] for run in runs]))
    walls: list[tuple[Floats, Floats, float]] = []  # a point on it, its direction, and its length
    for run in runs:
        # The pixels at a corner belong to both of its walls.
        inner = run[1:-1] if len(run) > 5 else run
        middle = inner.mean(axis=0)
        chord = run[-1] - run[0]
        length = float(np.hypot(*chord))
        ahead = chord / length
        if len(inner) > 3:
            axis = np.linalg.svd(inner - middle, full_matrices=False)[2][0]
            ahead = axis if axis @ chord > 0 else -axis
        angle = float(np.arctan2(ahead[1], ahead[0]))
        square = main + round((angle - main) / (np.pi / 2)) * np.pi / 2
        if abs(angle - square) < SQUARE or length < 4:
            ahead = np.array([np.cos(square), np.sin(square)])
        if walls:
            before, way, long = walls[-1]
            if way @ ahead > 0.99 and abs(cross(way, middle - before)) < JOG:
                share = length / (length + long)
                walls[-1] = (before + share * (middle - before), way, length + long)
                continue
        walls.append((middle, ahead, length))
    out: list[Floats] = []
    for (a, u, _), (b, v, _) in zip([walls[-1], *walls[:-1]], walls, strict=True):
        turn = cross(u, v)
        if abs(turn) > 0.2:
            out.append(a + u * cross(b - a, v) / turn)
        else:  # nearly parallel: step from one wall to the other halfway between them
            halfway = (a + b) / 2
            out += [a + u * ((halfway - a) @ u), b + v * ((halfway - b) @ v)]
    fitted = np.array(out)
    # Where two walls meet far from anything traced, the traced corner is better.
    apart = np.linalg.norm(fitted[:, None] - points[None], axis=2).min(axis=1)
    nearest = np.linalg.norm(fitted[:, None] - corners[None], axis=2).argmin(axis=1)
    return np.where((apart < STRAY)[:, None], fitted, corners[nearest])


def without_dents(mask: Bytes) -> Bytes:
    """Fill the narrow nicks that lettering and other symbols leave in one building's edge."""
    brush = np.ones((DENT, DENT), np.uint8)
    room = cv2.copyMakeBorder(mask, DENT, DENT, DENT, DENT, cv2.BORDER_CONSTANT, value=[0])
    closed = cv2.morphologyEx(room, cv2.MORPH_CLOSE, brush)
    return closed[DENT:-DENT, DENT:-DENT].astype(np.uint8, copy=False)


def without_chamfers(corners: Floats, short: float) -> Floats:
    """Square corners, where a trace cut across them with a short side."""
    out: list[Floats] = []
    count = len(corners)
    done = 0
    for i in range(count):
        if i < done:
            continue
        a, b, c, d = (corners[(i + k) % count] for k in (-1, 0, 1, 2))
        u, v = b - a, d - c
        long = float(np.hypot(*u)), float(np.hypot(*v))
        square = abs(cross(u, v)) > 0.9 * long[0] * long[1]
        if square and i + 1 < count and np.hypot(*(c - b)) < short and min(long) > 2 * short:
            out.append(a + u * cross(c - a, v) / cross(u, v))
            done = i + 2
        else:
            out.append(b)
    return np.array(out)


def line_of(points: Floats) -> Side:
    """The line that fits points best, from the middle of them."""
    middle = points.mean(axis=0)
    x, y = (points - middle).T
    turn = float(np.arctan2(2 * (x @ y), x @ x - y @ y)) / 2
    return middle, np.array([np.cos(turn), np.sin(turn)])


def aside(points: Floats, side: Side) -> Floats:
    """How far points are to the left or right of a line."""
    middle, way = side
    return (points - middle) @ np.array([-way[1], way[0]])


def evened(ring: Floats) -> Floats:
    """A closed outline whose long sides are straight, where most of each already is."""
    ahead = np.roll(ring, -1, axis=0) - ring
    if np.hypot(*ahead.T).sum() < LONG:
        return ring
    counts = np.maximum(np.ceil(np.hypot(*ahead.T) / EVERY), 1).astype(np.intp)
    begins = np.concatenate(([0], np.cumsum(counts)))
    owner = np.repeat(np.arange(len(ring)), counts)
    share = (np.arange(begins[-1]) - begins[owner]) / counts[owner]
    points = ring[owner] + ahead[owner] * share[:, None]
    places = {(x, y): i for i, (x, y) in enumerate(ring.tolist())}
    simple = get_coordinates(LinearRing(ring).simplify(ROUGH))[:-1]
    at = sorted({int(begins[places[x, y]]) for x, y in simple.tolist()})
    points = np.roll(points, -at[0], axis=0)
    starts = np.array(at) - at[0]
    for first, last in zip(starts, [*starts[1:], len(points)], strict=True):
        part = points[first:last]
        if len(part) * EVERY < LONG:
            continue
        chord = part[-1] - part[0]
        if np.abs(aside(part, (part[0], chord / np.hypot(*chord)))).max() < WOBBLE:
            continue
        kept = part
        for near in (ROUGH, ROUGH / 2, FLAT, FLAT):
            side = line_of(kept)
            kept = part[np.abs(aside(part, side)) < near]
            if len(kept) * EVERY < LONG / 4:
                break
        else:
            off = aside(part, line_of(kept))
            # A curve is to one side of the line at its ends, and to the other in its middle.
            third = -(-len(off) // 3)
            parts = [np.sort(off[at : at + third]) for at in range(0, len(off), third)]
            one, two, three = (float(each[len(each) // 2]) for each in parts)
            if max(abs(one), abs(two), abs(three), abs(two - (one + three) / 2) / BOWED) < 1:
                _, way = line_of(kept)
                moved = np.where(np.abs(off) < ROUGH, off, 0)
                points[first:last] = part - moved[:, None] * np.array([-way[1], way[0]])
    return points


def without_spikes(ring: Floats) -> Floats:
    """A closed outline without the short bumps and bites between two parts of one straight side."""
    corners = get_coordinates(LinearRing(ring).simplify(WOBBLE))[:-1]
    ahead = np.roll(corners, -1, axis=0) - corners
    long = np.flatnonzero(np.hypot(*ahead.T) > LONG / 2).tolist()
    count = len(corners)
    if len(long) < 2:
        return ring
    gone = np.zeros(count, np.bool_)
    for i, j in zip(long, [*long[1:], *long[:1]], strict=True):
        start, stop = i + 1, j if j > i else j + count
        if stop - start < 2:
            continue
        a, b = corners[start % count], corners[j]
        if np.hypot(*(b - a)) > LONG:
            continue
        u, v = (ahead[k] / np.hypot(*ahead[k]) for k in (i, j))
        between_them = np.arange(start, stop + 1) % count
        if (
            u @ v > np.cos(TURN)
            and between((a, u), (b, -v)) is not None
            and Polygon(corners[between_them]).buffer(0).area < SPIKE
        ):
            gone[between_them[1:-1]] = True
    return corners[~gone]


def side_at(points: Floats) -> Side | None:
    """The straight side that a line starts with, pointing along it, if it does."""
    far = np.linalg.norm(points - points[0], axis=1)
    reach = SEEN
    while reach >= LEAST:
        part = points[: int(np.argmax(far > reach)) or len(points)]
        ahead = part[-1] - part[0]
        length = float(np.hypot(*ahead))
        if length < LEAST:
            return None
        middle, way = line_of(part)
        way = way if way @ ahead > 0 else -way
        if np.abs(aside(part, (middle, way))).max() < WOBBLE:
            return middle + way * ((points[0] - middle) @ way), way
        reach *= 0.7
    return None


def between(before: Side, after: Side) -> Floats | None:
    """How an outline goes on from one side to the next: straight, or with one corner.

    The sides point toward what's hidden between them.
    """
    (a, u), (b, v) = before, after
    gap = b - a
    length = float(np.hypot(*gap))
    turn = cross(u, -v)
    if u @ v < -np.cos(TURN):
        # The side between them is as straight as what's seen of it.
        shift = max(abs(cross(u, gap)), abs(cross(v, gap)))
        straight = u @ gap > 0 and shift < SHIFT + length * np.sin(TURN) / 2
        return np.array([a, b]) if straight else None
    if abs(turn) < np.sin(2 * TURN):
        return None
    along, back = cross(gap, -v) / turn, cross(u, gap) / turn
    if along < -LEAST or back < -LEAST:
        return None
    return np.array([a + u * min(along, 0), a + u * along, b + v * min(back, 0)])


def first_straight(points: Floats) -> int | None:
    """How many points to skip for a straight side to start, if it's only a few."""
    skips = range(min(SKIPPED, len(points) - 1))
    return next((skip for skip in skips if side_at(points[skip:]) is not None), None)


def completed(ring: Floats, hidden: BaseGeometry) -> Floats:
    """A closed outline whose hidden stretches go on from the sides that are seen beside them.

    What's traced there is only a guess at what the lettering or symbols cover.
    `hidden` has to be prepared, or this is slow.
    """
    points = get_coordinates(LinearRing(ring).segmentize(STEP))[:-1]
    covered = contains_xy(hidden, points)
    if covered.all() or not covered.any():
        return ring
    # Start where one is seen, so that no stretch runs past the end.
    start = int(np.argmax(covered & ~np.roll(covered, 1)))
    points, covered = np.roll(points, -start, axis=0), np.roll(covered, -start)
    edges = np.flatnonzero(np.diff(covered.astype(np.int8), append=1)) + 1
    for begin, stop in edges.reshape(-1, 2).tolist():
        seen = points[begin:stop]
        # What's traced just past the lettering can still be the end of a bite.
        skips = [first_straight(seen), first_straight(seen[::-1])]
        if None in skips and len(seen) * STEP < SEEN:
            # A little between two hidden stretches says nothing, unless it's straight.
            covered[begin:stop] = True
        else:
            covered[begin : begin + (skips[0] or 0)] = True
            covered[stop - (skips[1] or 0) : stop] = True
    if covered.all():
        return ring
    turns = np.flatnonzero(np.diff(covered.astype(np.int8), append=1))
    ends = (turns + 1).reshape(-1, 2).tolist()  # where each hidden stretch ends, and the next seen
    starts = [0, *(stop for _, stop in ends[:-1])]
    twice = np.concatenate((points, points))
    count = len(points)
    out: list[Floats] = []
    for first, (last, stop) in zip(starts, ends, strict=True):
        traced = points[first:last]
        seen = points[last:stop]
        out += [traced, seen]
        earlier = twice[first + count - 1 : max(first + count - 1 - round(2 * SEEN), 0) : -1]
        before, after = side_at(earlier), side_at(twice[last : last + round(2 * SEEN)])
        if before is None or after is None:
            continue
        path = between((before[0], -before[1]), (after[0], -after[1]))
        if path is None:
            continue
        new, old = LineString(path), LineString(traced) if len(traced) > 1 else Point(traced[0])
        middle = new.interpolate(0.5, normalized=True)
        if old.hausdorff_distance(new) < MOVED and hidden.dwithin(middle, PAST):
            out[-2] = path
    return np.concatenate(out)

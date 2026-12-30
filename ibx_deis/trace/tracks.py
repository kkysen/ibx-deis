"""Follow the tracks that a map printed as thick lines, through the switches where they meet."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

import cv2
import numpy as np
from shapely import Polygon
from skimage.morphology import skeletonize

from ibx_deis.geometry import Bools, Floats
from ibx_deis.trace.centerline import corners_of, fit, rounded, smooth

type Pixel = tuple[int, int]  # row and column
type Key = tuple[int, bool]  # a branch, and whether it's its last point, not its first

SPUR = 16  # pixels: a loose branch shorter than this is a bump on the line's edge
INNER = 28  # a stretch between two junctions shorter than this is only a piece of one switch
GAP = 20  # the longest break in a track to carry on over
BLUR = 26  # how much of each track to leave out at a switch, where the printed lines run together
LOOK = 45  # how much of a track to take its direction from
STRAIGHT = np.radians(9)  # the most that a track turns while going straight through a switch
ASIDE = 5.0  # pixels: how far off the other's line a track that goes straight through can be
SMOOTH = 10.0
SPECK = 80  # pixels: a smaller hole in a line is a flaw in the picture
CORNER = np.radians(50)  # a sharper turn is a corner, not a curve
SIDE = 9.0  # pixels: how long both sides of a corner have to be
TOLERANCE = 0.7
CUT = 16  # pixels: how far from its end a line that is cut at a slant bends toward the cut's tip
CURVED = 40  # points: how much of a line it takes to tell how it curves


def neighbors(p: Pixel, on: set[Pixel]) -> list[Pixel]:
    y, x = p
    out = [q for q in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)) if q in on]
    for dy in (-1, 1):
        for dx in (-1, 1):
            q = (y + dy, x + dx)
            if q in on and (y + dy, x) not in on and (y, x + dx) not in on:
                out.append(q)
    return out


def branches_of(lines: Bools) -> list[Floats]:
    """The middle of each stretch between ends and junctions, as x and y."""
    ys, xs = np.nonzero(skeletonize(lines))
    on: set[Pixel] = {(int(y), int(x)) for y, x in zip(ys, xs, strict=True)}
    links = {p: neighbors(p, on) for p in on}
    nodes = {p for p, near in links.items() if len(near) != 2}
    if on and not nodes:  # a loop
        nodes = {min(on)}
    used: set[tuple[Pixel, Pixel]] = set()
    out: list[Floats] = []
    for node in sorted(nodes):
        for step in links[node]:
            if (node, step) in used:
                continue
            path = [node, step]
            while path[-1] not in nodes:
                path.append(next(q for q in links[path[-1]] if q != path[-2]))
            used |= {(path[-1], path[-2]), (node, step)}
            loose = any(len(links[end]) <= 1 for end in (path[0], path[-1]))
            joins = any(len(links[end]) > 2 for end in (path[0], path[-1]))
            if not (loose and joins and len(path) <= SPUR):
                out.append(np.array([(x, y) for y, x in path], dtype=float))
    return out


@dataclass(frozen=True)
class End:
    """One end of a branch, seen from the switch it goes to."""

    key: Key
    at: Floats  # the nearest point that isn't blurred
    ahead: Floats  # the direction from there toward the switch


def inward(branch: Floats, *, last: bool) -> Floats:
    """The branch from this end on."""
    return branch[::-1] if last else branch


def end_of(branches: Sequence[Floats], key: Key, blur: int) -> End:
    path = inward(branches[key[0]], last=key[1])
    cut = min(blur, len(path) // 2)
    seen = path[cut : cut + LOOK]
    if len(seen) < 2:
        seen = path[-2:]
    middle = seen.mean(axis=0)
    axis = np.linalg.svd(seen - middle, full_matrices=False)[2][0]
    out = seen[0] - seen[-1]
    ahead = axis if axis @ out > 0 else -axis
    at = middle + ahead * ((seen[0] - middle) @ ahead)
    return End(key, at, ahead)


def spot_of(branches: Sequence[Floats], end: Key) -> Floats:
    return branches[end[0]][-1 if end[1] else 0]


def switches(branches: Sequence[Floats]) -> list[list[Key]]:
    """Which ends meet, by the junctions of the lines they are in."""
    at: dict[tuple[float, float], list[Key]] = {}
    for key in [(i, last) for i in range(len(branches)) for last in (False, True)]:
        x, y = spot_of(branches, key).tolist()
        at.setdefault((x, y), []).append(key)
    group = {key: spot for spot, keys in at.items() for key in keys}
    for i, branch in enumerate(branches):
        first, second = group[i, False], group[i, True]
        inner = len(at[first]) > 1 and len(at[second]) > 1
        if first != second and inner and len(branch) < INNER:
            for key in at[second]:
                group[key] = first
            at[first] += at.pop(second)
    return [keys for keys in at.values() if len(keys) > 1]


def mismatch(a: End, b: End, bend: float = STRAIGHT, step: float = ASIDE) -> float:
    """How badly two ends make one straight track, or infinity if they don't."""
    turn = float(np.arccos(np.clip(-a.ahead @ b.ahead, -1, 1)))
    gap = b.at - a.at
    aside = max(abs(float(gap[0] * way[1] - gap[1] * way[0])) for way in (a.ahead, b.ahead))
    if turn > bend or aside > step or gap @ a.ahead < 0:
        return float("inf")
    return turn / bend + aside / step


def meet(end: End, line: Floats) -> Floats:
    """A curve from an end that turns into a line where its own direction meets it."""
    # The spot on the line straight ahead of the end.
    side = np.array([-end.ahead[1], end.ahead[0]])
    off = (line - end.at) @ side
    ahead = (line - end.at) @ end.ahead
    crossing = [
        i
        for i in np.flatnonzero(np.sign(off[1:]) != np.sign(off[:-1])).tolist()
        if 0 < ahead[i] < 6 * BLUR
    ]
    i = (
        min(crossing, key=lambda i: float(ahead[i]))
        if crossing
        else int(np.linalg.norm(line - (end.at + end.ahead * BLUR), axis=1).argmin())
    )
    corner = line[i]
    reach = float(np.linalg.norm(corner - end.at))
    along = np.concatenate(([0.0], np.linalg.norm(np.diff(line, axis=0), axis=1).cumsum()))
    forward = (line[min(i + 1, len(line) - 1)] - line[max(i - 1, 0)]) @ end.ahead >= 0
    to = along[i] + (reach if forward else -reach)
    target = np.array([np.interp(to, along, line[:, k]) for k in (0, 1)])
    t = np.linspace(0, 1, 16)[1:, None]
    return (1 - t) ** 2 * end.at + 2 * t * (1 - t) * corner + t**2 * target


def dense(path: Floats) -> Floats:
    """Points a pixel apart, which smoothing needs."""
    long = np.linalg.norm(np.diff(path, axis=0), axis=1)
    path = path[np.concatenate(([True], long > 0))]
    along = np.concatenate(([0.0], long[long > 0].cumsum()))
    at = np.linspace(0, along[-1], max(2, round(along[-1]) + 1))
    return np.column_stack([np.interp(at, along, path[:, k]) for k in (0, 1)])


def carried_on(path: Floats) -> Floats:
    """A path whose first points go on the way that those after them do.

    A street cuts a track off at a slant, to a point at one side of it,
    and the middle of what is left bends that way.
    """
    seen = path[CUT : CUT + LOOK]
    if len(seen) < CUT:
        return path
    middle = seen.mean(axis=0)
    axis = np.linalg.svd(seen - middle, full_matrices=False)[2][0]
    aside = np.array([-axis[1], axis[0]])
    along, off = (seen - middle) @ axis, (seen - middle) @ aside
    bend = np.polynomial.Polynomial.fit(along, off, 2 if len(seen) >= CURVED else 1)
    ends = (path[0] - middle) @ axis, along[0]
    at = np.linspace(*ends, CUT, endpoint=False)
    return np.vstack((middle + at[:, None] * axis + bend(at)[:, None] * aside, path[CUT:]))


def with_true_ends(path: Floats) -> Floats:
    path = carried_on(dense(path))
    return carried_on(path[::-1])[::-1]


def between(a: End, b: End) -> Floats:
    """The smooth line from one end to another, which leaves both the way that they head."""
    far = float(np.linalg.norm(b.at - a.at))
    t = np.linspace(0, 1, max(2, round(far / 6)))[:, None]
    start, stop = a.at + a.ahead * far / 3, b.at + b.ahead * far / 3
    rest = 1 - t
    return rest**3 * a.at + 3 * rest**2 * t * start + 3 * rest * t**2 * stop + t**3 * b.at


def pair(branches: Sequence[Floats], groups: list[list[Key]]) -> dict[Key, Key]:
    """The ends that carry straight on into each other."""
    mates: dict[Key, Key] = {}

    def match(ends: dict[Key, End], within: float) -> None:
        keys = sorted(ends)
        pairs = sorted(
            (mismatch(ends[a], ends[b]), a, b)
            for a in keys
            for b in keys
            if a[0] < b[0] and np.linalg.norm(spot_of(branches, a) - spot_of(branches, b)) <= within
        )
        for worse, a, b in pairs:
            if worse < np.inf and a not in mates and b not in mates:
                mates[a], mates[b] = b, a

    for group in groups:
        match({key: end_of(branches, key, BLUR) for key in group}, np.inf)
    inside = {key for group in groups for key in group}
    every = {(i, last) for i in range(len(branches)) for last in (False, True)}
    match({key: end_of(branches, key, 0) for key in every - inside}, GAP)
    return mates


def smoothed(path: Floats) -> Floats:
    """A path without its pixels' staircase, but with its sharp corners."""
    path = dense(path)
    at = corners_of(path, 3)
    turns = [0]
    for a, b, c in zip(at, at[1:], at[2:], strict=False):
        back, on = path[b] - path[a], path[c] - path[b]
        long = np.linalg.norm(back), np.linalg.norm(on)
        if min(long) > SIDE and np.arccos(np.clip(back @ on / (long[0] * long[1]), -1, 1)) > CORNER:
            turns.append(b)
    turns.append(len(path) - 1)
    parts = [
        rounded(fit(smooth(path[a : b + 1], SMOOTH), TOLERANCE))
        for a, b in zip(turns, turns[1:], strict=False)
    ]
    return np.concatenate([parts[0], *(part[1:] for part in parts[1:])])


def chains(lines: Iterable[int], mates: Mapping[Key, Key]) -> list[list[Key]]:
    """The lines in the order that their ends join in, each from the end it starts at."""
    lines = list(lines)
    loose = [(i, last) for i in lines for last in (False, True) if (i, last) not in mates]
    seen: set[int] = set()
    out: list[list[Key]] = []
    for start in [*loose, *((i, False) for i in lines)]:
        here: Key | None = start
        chain: list[Key] = []
        while here is not None and here[0] not in seen:
            seen.add(here[0])
            chain.append(here)
            here = mates.get((here[0], not here[1]))
        if chain:
            out.append(chain)
    return out


def tracks_of(mask: Bools) -> list[Floats]:
    """Every track in a mask: straight through each switch, or curving into the one that is."""
    branches = branches_of(mask)
    groups = switches(branches)
    short = {i for group in groups for i, last in group if (i, not last) in group}
    dropped = {i for i in short if len(branches[i]) < INNER}
    groups = [[key for key in group if key[0] not in dropped] for group in groups]
    mates = pair(branches, groups)
    # Only where a track goes straight through is there something to join.
    groups = [group for group in groups if any(key in mates for key in group)]
    at_switch = {key for group in groups for key in group}

    def trimmed(i: int) -> Floats:
        path = branches[i]
        room = min(BLUR, len(path) // 2 - 1)
        start = room if (i, False) in at_switch else 0
        stop = len(path) - (room if (i, True) in at_switch else 0)
        return path[start:stop] if stop - start > 1 else path

    left = [i for i in range(len(branches)) if i not in dropped]
    whole = chains(left, mates)
    owner = {key[0]: k for k, chain in enumerate(whole) for key in chain}
    paths = [
        dense(np.concatenate([inward(trimmed(i), last=last) for i, last in chain]))
        for chain in whole
    ]
    out = list(paths)
    for group in groups:
        through = sorted({owner[key[0]] for key in group if key in mates})
        for key in group:
            others = [paths[j] for j in through if j != owner[key[0]]]
            if key in mates or not others:
                continue
            end = end_of(branches, key, BLUR)
            curve = meet(
                end, min(others, key=lambda line: np.linalg.norm(line - end.at, axis=1).min())
            )
            mine = owner[key[0]]
            starts = whole[mine][0] == key
            out[mine] = np.vstack((curve[::-1], out[mine]) if starts else (out[mine], curve))
    return [smoothed(path) for path in out]


def ink_of(outlines: Sequence[Sequence[Floats]], corner: Floats, size: tuple[int, int]) -> Bools:
    """A mask of traced outlines, each an outer edge and its holes."""
    mask = np.zeros((size[1], size[0]), np.uint8)
    for rings in outlines:
        whole = [rings[0], *(hole for hole in rings[1:] if Polygon(hole).area > SPECK)]
        pixels = [np.round(ring - corner).astype(np.int32) for ring in whole]
        one = np.zeros_like(mask)
        cv2.fillPoly(one, pixels, (1,))
        cv2.polylines(one, pixels, True, (1,))
        mask |= one
    return mask > 0

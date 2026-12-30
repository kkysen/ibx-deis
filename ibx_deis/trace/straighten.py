"""Give a traced building the straight walls and square corners that its pixels only suggest."""

import cv2
import numpy as np
from numpy.typing import NDArray

from ibx_deis.geometry import Floats
from ibx_deis.raster import Bytes

SQUARE = np.radians(
    14
)  # how far from the building's own direction a wall is still made square to it
JOG = 1.2  # pixels: parallel walls closer than this are one wall
DENT = 7  # pixels: nicks in a wall narrower than this are filled
STRAY = 3.0  # pixels: how far a fitted corner may be from the traced one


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

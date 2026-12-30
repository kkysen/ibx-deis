"""Turn a line that was printed with some width into the smooth line down its middle."""

import cv2
import numpy as np
from scipy.linalg import solveh_banded
from scipy.ndimage import gaussian_filter1d

from ibx_deis.geometry import Floats

BEND = np.radians(25)  # corners sharper than this stay corners
ROUND = 4  # points in place of a corner that is rounded off


def smooth(points: Floats, sigma: float) -> Floats:
    """Even out the pixels' staircase along a line, without pulling in its ends."""
    n = min(round(4 * sigma), len(points) - 1)
    if n < 1:
        return points
    before = 2 * points[0] - points[n:0:-1]
    after = 2 * points[-1] - points[-2 : -n - 2 : -1]
    longer = np.concatenate((before, points, after))
    return gaussian_filter1d(longer, sigma, axis=0)[n : n + len(points)]


def corners_of(points: Floats, tolerance: float) -> list[int]:
    """Which of the points along a path are its corners, always with both ends."""
    if len(points) > 3 and np.array_equal(points[0], points[-1]):
        # OpenCV misses corners of a path that ends where it starts, so do each half.
        half = int(np.linalg.norm(points - points[0], axis=1).argmax())
        rest = corners_of(points[half:], tolerance)
        return [*corners_of(points[: half + 1], tolerance), *(half + i for i in rest[1:])]
    simple = cv2.approxPolyDP(points[:, None, :].astype(np.float32), tolerance, False)[:, 0, :]
    # The corners are some of the points, in order.
    at = [0]
    single = points.astype(np.float32)
    for corner in simple[1:-1]:
        rest = np.abs(single[at[-1] + 1 :] - corner).sum(axis=1)
        at.append(at[-1] + 1 + int(rest.argmin()))
    return [*at, len(points) - 1]


def fit(points: Floats, tolerance: float) -> Floats:
    """The vertices of the connected straight lines that fit points along a path best."""
    if len(points) < 3:
        return points
    at = np.unique(corners_of(points, tolerance))
    along = np.concatenate(([0.0], np.linalg.norm(np.diff(points, axis=0), axis=1).cumsum()))
    # How far along each point is, counted in vertices: 1.5 is halfway from vertex 1 to 2.
    place = np.interp(along, along[at], np.arange(len(at)))
    before = np.minimum(place.astype(int), len(at) - 2)
    share = place - before
    # Least squares. A point depends only on the vertices around it, so few sums aren't zero.
    n = len(at)
    bands = np.zeros((2, n))
    np.add.at(bands[1], before, (1 - share) ** 2)
    np.add.at(bands[1], before + 1, share**2)
    np.add.at(bands[0], before + 1, share * (1 - share))
    sums = np.zeros((n, 2))
    np.add.at(sums, before, (1 - share)[:, None] * points)
    np.add.at(sums, before + 1, share[:, None] * points)
    return np.asarray(solveh_banded(bands, sums), float)


def fit_ring(points: Floats, tolerance: float) -> Floats:
    """The same for a closed outline."""
    # Start at a corner: the point farthest from the middle.
    start = int(np.linalg.norm(points - points.mean(axis=0), axis=1).argmax())
    turned = np.roll(points, -start, axis=0)
    fitted = fit(np.vstack((turned, turned[:1])), tolerance)
    return np.vstack(((fitted[0] + fitted[-1]) / 2, fitted[1:-1]))


def rounded(corners: Floats) -> Floats:
    """The same line with its slight bends made into curves, which touch the middle of each side."""
    out: list[Floats] = [corners[:1]]
    for a, b, c in zip(corners, corners[1:], corners[2:], strict=False):
        back, on = a - b, c - b
        near = min(float(np.linalg.norm(back)), float(np.linalg.norm(on))) / 2
        if near < 1e-6:
            continue
        back, on = back / np.linalg.norm(back), on / np.linalg.norm(on)
        if np.arccos(np.clip(-back @ on, -1, 1)) > BEND:
            out.append(b[None])
            continue
        t = np.linspace(0, 1, ROUND)[:, None]
        start, end = b + back * near, b + on * near
        out.append((1 - t) ** 2 * start + 2 * t * (1 - t) * b + t**2 * end)
    out.append(corners[-1:])
    return np.concatenate(out)

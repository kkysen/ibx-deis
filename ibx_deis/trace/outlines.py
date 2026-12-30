"""Turn a mask of one window of the map into SVG path data.

Windows overlap by `PAD` on every side, so that each shape is traced once and whole:
by the window whose core its top left corner is in.
"""

from collections.abc import Callable, Iterator

import cv2
import numpy as np
from numpy.typing import NDArray

from ibx_deis.geometry import Floats
from ibx_deis.raster import Bytes
from ibx_deis.trace.centerline import fit_ring
from ibx_deis.trace.straighten import straighten

type Contour = NDArray[np.int32]

CORE = 1500  # side of the square each window is responsible for
PAD = 800


def in_core(x: float, y: float) -> bool:
    return PAD <= x < PAD + CORE and PAD <= y < PAD + CORE


type Tidy = Callable[[Contour, float], Floats]  # an outline, given how far from it to stay


def as_printed(ring: Contour, tolerance: float) -> Floats:
    return cv2.approxPolyDP(ring, tolerance, True)[:, 0, :].astype(float)


def with_straight_edges(ring: Contour, tolerance: float) -> Floats:
    return fit_ring(ring[:, 0, :].astype(float), tolerance)


def as_building(ring: Contour, tolerance: float) -> Floats:
    return straighten(ring[:, 0, :], tolerance)


def path_data(rings: list[Contour], tidy: Tidy, tolerance: float, left: int, top: int) -> str:
    data = ""
    for ring in rings:
        simple = tidy(ring, tolerance)
        if len(simple) < 3:
            continue
        spots = (simple + (left, top)).round(1)
        (x, y), *_ = spots.tolist()
        steps = np.diff(spots, axis=0).round(1).tolist()
        data += f"M{x:g} {y:g}l{' '.join(f'{dx:g} {dy:g}' for dx, dy in steps)}z"
    return data


def shapes_of(mask: Bytes) -> Iterator[list[Contour]]:
    """The outer edge of each shape, followed by its holes."""
    contours, tree = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return
    edges = [contour.astype(np.int32, copy=False) for contour in contours]
    # For each contour: the next one, the one before, its first hole, and what it is a hole in.
    links: list[list[int]] = tree[0].tolist()
    for edge, (_, _, hole, parent) in zip(edges, links, strict=True):
        if parent != -1:
            continue
        rings = [edge]
        while hole != -1:
            rings.append(edges[hole])
            hole = links[hole][0]
        yield rings


def big_enough(rings: list[Contour], least: float) -> list[Contour]:
    """The rings of a shape of at least `least` pixels, without its smallest holes."""
    edge, *holes = rings
    if cv2.contourArea(edge) < least:
        return []
    return [edge, *(hole for hole in holes if cv2.contourArea(hole) >= max(4, least / 4))]


def outlines(
    mask: Bytes, least: float, tolerance: float, left: int, top: int, tidy: Tidy = as_printed
) -> list[str]:
    """Shapes of at least `least` pixels: whole ones, and the core's share of longer ones."""
    if not cv2.countNonZero(mask):
        return []
    tall, wide = mask.shape
    found: list[str] = []
    long: list[Contour] = []
    for rings in shapes_of(mask):
        x, y, width, height = cv2.boundingRect(rings[0])
        # Anything longer than the padding is split between windows.
        # Every window must agree on which those are, so it also counts what reaches its edge.
        if max(width, height) >= PAD or min(x, y) == 0 or x + width == wide or y + height == tall:
            long.append(rings[0])
        elif in_core(x, y) and (kept := big_enough(rings, least)):
            found.append(path_data(kept, tidy, tolerance, left, top))
    end = PAD + CORE + 3  # overlapping a little, so that no gap shows between the shares
    whole = mask.copy() if long else mask
    for edge in long:
        column, row = edge[0, 0].tolist()
        cv2.floodFill(whole, None, (column, row), (2,), flags=8)
    share = (np.ascontiguousarray(whole[PAD:end, PAD:end]) == 2).astype(np.uint8)
    for rings in shapes_of(share) if long else ():
        if kept := big_enough(rings, 4):
            found.append(path_data(kept, tidy, tolerance, left + PAD, top + PAD))
    return [data for data in found if data]

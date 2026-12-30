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


def shapes_of(mask: Bytes, least: float) -> Iterator[list[Contour]]:
    """The outer edge of each shape, followed by its holes."""
    contours, tree = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return
    edges = [contour.astype(np.int32, copy=False) for contour in contours]
    # For each contour: the next one, the one before, its first hole, and what it is a hole in.
    links: list[list[int]] = tree[0].tolist()
    for edge, (_, _, hole, parent) in zip(edges, links, strict=True):
        if parent != -1 or cv2.contourArea(edge) < least:
            continue
        rings = [edge]
        while hole != -1:
            if cv2.contourArea(edges[hole]) >= max(4, least / 4):
                rings.append(edges[hole])
            hole = links[hole][0]
        yield rings


def outlines(
    mask: Bytes, least: float, tolerance: float, left: int, top: int, tidy: Tidy = as_printed
) -> list[str]:
    """Shapes of at least `least` pixels: whole ones, and the core's share of longer ones."""
    _, parts, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    parts = parts.astype(np.intp)
    size = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT])
    # Anything longer than the padding is split between windows.
    # Every window must agree on which those are, so it also counts what reaches its edge.
    split = size >= PAD
    split[0] = False
    for side in (parts[0], parts[-1], parts[:, 0], parts[:, -1]):
        split[side[side > 0]] = True
    long = split[parts]
    found: list[str] = []
    for rings in shapes_of(np.where(long, 0, mask).astype(np.uint8), least):
        x, y = rings[0][:, 0, :].min(axis=0).tolist()
        if in_core(x, y):
            found.append(path_data(rings, tidy, tolerance, left, top))
    end = PAD + CORE + 3  # overlapping a little, so that no gap shows between the shares
    share = np.ascontiguousarray((long & (mask > 0))[PAD:end, PAD:end]).astype(np.uint8)
    for rings in shapes_of(share, 4):
        found.append(path_data(rings, tidy, tolerance, left + PAD, top + PAD))
    return [data for data in found if data]

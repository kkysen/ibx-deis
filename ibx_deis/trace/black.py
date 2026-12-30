"""Take apart what the maps drew in black, which runs together wherever it touches.

A traced black shape can be a freight track, a row of the squares for places with no impact,
the walls of buildings, the outlines of other symbols, and lettering, all at once.
They differ in thickness: a square is solid, a track is a thick line, and a wall is a thin one.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import cv2
import numpy as np
from scipy.spatial import KDTree

from ibx_deis.geometry import Bools, Floats, rings

FINE = 2  # how many pixels of the masks here make up one of the map's
BLOCK = 8  # pixels: only squares are solid enough to hold a square this large
THICK = 3.0  # pixels: walls are thinner than this, and tracks are thicker
NEW = 0.2  # the least of a square that isn't under the squares found before it
ALIKE = 15  # how many of the nearest squares tell their size there
LIKE = 0.85  # the least and most that a square differs from the usual size


@dataclass(frozen=True)
class Ink:
    """A piece of a mask, and where on the map its corner is."""

    mask: Bools
    corner: Floats

    def bounds(self) -> tuple[float, float, float, float]:
        tall, wide = self.mask.shape
        x, y = self.corner.tolist()
        return x, y, x + wide / FINE, y + tall / FINE

    def places(self) -> Floats:
        """Some of the spots that are in it, on the map."""
        ys, xs = np.nonzero(self.mask)
        return self.corner + np.column_stack((xs, ys))[::50] / FINE


def ink(data: str) -> Ink:
    """A traced shape as a mask, `FINE` times as fine as the map."""
    outline = rings(data)
    corner = np.floor(outline[0].min(axis=0)) - 2
    wide, tall = ((np.ceil(outline[0].max(axis=0)) - corner + 3) * FINE).astype(int).tolist()
    mask = np.zeros((tall, wide), np.uint8)
    pixels = [np.round((ring - corner) * FINE).astype(np.int32) for ring in outline]
    cv2.fillPoly(mask, pixels, (1,))
    return Ink(mask > 0, corner)


def opened(mask: Bools, shape: int, size: float) -> Bools:
    """Only what is thick enough to hold the shape at this size."""
    kernel = cv2.getStructuringElement(shape, (round(size * FINE), round(size * FINE)))
    return cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, kernel) > 0


def blocks(solid: Bools, side: int) -> list[tuple[int, int]]:
    """The left and top corners of the overlapping squares that cover a solid piece."""
    left = solid.copy()
    tall, wide = solid.shape
    out: list[tuple[int, int]] = []
    while left.any():
        y = int(np.flatnonzero(left.any(axis=1))[0])
        x = int(np.flatnonzero(left[y])[0])
        best, at = 0.0, (x, y)
        for top in range(max(0, y - side // 2), min(y + 2, max(1, tall - side + 3))):
            for start in range(max(0, x - side + 1), min(x + 2, max(1, wide - side + 3))):
                box = np.s_[top : top + side, start : start + side]
                outside = side * side - np.count_nonzero(solid[box])
                gain = np.count_nonzero(left[box]) - 2 * outside
                if gain > best:
                    best, at = gain, (start, top)
        if best < NEW * side * side:
            left[y, x : x + side] = False
            continue
        out.append(at)
        left[at[1] : at[1] + side, at[0] : at[0] + side] = False
    return out


def side_of(solid: Bools) -> float:
    """The side of the largest square that fits, in the mask's pixels."""
    inside = cv2.distanceTransform(solid.astype(np.uint8), cv2.DIST_C, 3)
    return 2 * float(inside.max()) - 1


def squares(shapes: Iterable[str]) -> list[tuple[Floats, float]]:
    """The left and top corner and the side of every square.

    A row of them runs together, but the largest square that fits in it is still one of them.
    """
    solids: list[tuple[Ink, float]] = []
    for data in shapes:
        whole = ink(data)
        solid = opened(whole.mask, cv2.MORPH_RECT, BLOCK)
        count, _, boxes, _ = cv2.connectedComponentsWithStats(solid.astype(np.uint8))
        for x, y, wide, tall, _ in boxes[1:count].tolist():
            piece = np.pad(solid[y : y + tall, x : x + wide], 2)
            corner = whole.corner + np.array([x - 2, y - 2]) / FINE
            solids.append((Ink(piece, corner), side_of(piece)))
    near = KDTree(np.array([each.corner for each, _ in solids]))
    sides = np.array([side for _, side in solids])
    out: list[tuple[Floats, float]] = []
    for each, side in solids:
        usual = float(np.median(sides[near.query(each.corner, ALIKE)[1]]))
        if side < LIKE * usual:  # the thickest part of a bold letter
            continue
        fits = round(min(side, usual / LIKE))
        out += [(each.corner + np.array(at) / FINE, fits / FINE) for at in blocks(each.mask, fits)]
    return out


def thick_lines(shapes: Iterable[str]) -> list[Ink]:
    """The pieces of line that are too thick for walls and too thin for squares."""
    out: list[Ink] = []
    for data in shapes:
        whole = ink(data)
        solid = opened(whole.mask, cv2.MORPH_RECT, BLOCK).astype(np.uint8)
        around = cv2.dilate(solid, np.ones((3, 3), np.uint8), iterations=FINE) > 0
        line = opened(whole.mask & ~around, cv2.MORPH_ELLIPSE, THICK)
        count, names, boxes, _ = cv2.connectedComponentsWithStats(line.astype(np.uint8))
        for i, (x, y, wide, tall, _) in enumerate(boxes[1:count].tolist(), 1):
            if max(wide, tall) < 10 * FINE:
                continue
            piece = names[y : y + tall, x : x + wide] == i
            out.append(Ink(piece, whole.corner + np.array([x, y]) / FINE))
    return out


def joined(pieces: Sequence[Ink]) -> Ink:
    """Pieces near each other as one mask, on the map's own scale."""
    corner = np.floor(np.min([each.corner for each in pieces], axis=0)) - 4
    far = np.max([each.bounds()[2:] for each in pieces], axis=0)
    wide, tall = ((np.ceil(far) - corner + 5) * FINE).astype(int).tolist()
    mask = np.zeros((tall, wide), np.uint8)
    for each in pieces:
        x, y = np.round((each.corner - corner) * FINE).astype(int).tolist()
        h, w = each.mask.shape
        mask[y : y + h, x : x + w] |= each.mask
    small = cv2.resize(mask * 255, (wide // FINE, tall // FINE), interpolation=cv2.INTER_AREA)
    return Ink(small > 127, corner)

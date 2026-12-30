"""Sort the map's pixels by color into what they are part of."""

from enum import IntEnum

import cv2
import numpy as np

from ibx_deis.raster import Bytes, brightest, darkest


class Kind(IntEnum):
    OUTSIDE = 0
    GROUND = 1
    STREET = 2
    BUILDING = 3
    PARK = 4
    YARD = 5
    PINK = 6
    ORANGE = 7
    BLUE = 8
    PURPLE = 9
    GREEN = 10
    RED = 11
    OUTLINE = 12
    INK = 13


# Drawn over the ground cover, hiding it.
SYMBOLS = (Kind.PINK, Kind.ORANGE, Kind.BLUE, Kind.PURPLE, Kind.GREEN, Kind.RED, Kind.INK)


def classify(rgb: Bytes) -> Bytes:
    """The `Kind` of every pixel. Later rules win over earlier ones."""
    flat = cv2.medianBlur(rgb, 3)
    r, g, b = (flat[..., i].astype(np.int16) for i in range(3))
    high = np.maximum(np.maximum(r, g), b)
    low = np.minimum(np.minimum(r, g), b)
    out = np.full(r.shape, Kind.GROUND, np.uint8)
    out[low >= 215] = Kind.STREET
    out[(r - b >= 5) & (low >= 222) & (r >= g)] = Kind.BUILDING
    out[low >= 251] = Kind.OUTSIDE
    out[high < 185] = Kind.OUTLINE
    out[(g > 215) & (g - b > 60) & (g - r > 20)] = Kind.PARK
    out[(r > 225) & (g > 215) & (b < 170)] = Kind.YARD
    out[(r > 225) & (g > 130) & (g < 212) & (abs(g - b) < 22) & (r - g > 45)] = Kind.PINK
    out[(r > 200) & (g > 120) & (g < 212) & (g - b > 70)] = Kind.ORANGE
    out[(b > 170) & (b - r > 60)] = Kind.BLUE
    out[(b > 120) & (b - g > 60) & (r - g > 30)] = Kind.PURPLE
    out[(g > 200) & (r < 150) & (b < 140)] = Kind.GREEN
    # Thin lines wouldn't survive the median, so red and black go by the colors as they are.
    out[(rgb[..., 0] > 165) & (rgb[..., 1] < 110) & (rgb[..., 2] < 110)] = Kind.RED
    bright = brightest(rgb)
    core = cv2.dilate((bright < 90).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    out[(bright < 110) | (core & (bright < 165))] = Kind.INK
    return out


def fill_under(kinds: Bytes) -> Bytes:
    """Ground cover, with the symbols drawn over it replaced by the nearest cover."""
    marks = np.isin(kinds, SYMBOLS).astype(np.uint8)
    marks = cv2.dilate(marks, np.ones((7, 7), np.uint8)).astype(np.uint8, copy=False)
    _, nearest = cv2.distanceTransformWithLabels(
        marks, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL
    )
    nearest = nearest.astype(np.intp)
    clear = marks == 0
    cover = np.zeros(int(nearest.max()) + 1, np.uint8)
    cover[nearest[clear]] = kinds[clear]
    return np.where(clear, kinds, cover[nearest]).astype(np.uint8)


def platforms(rgb: Bytes) -> Bytes:
    """A mask of the white platform areas, which the map stipples with black dots."""
    brush = np.ones((9, 9), np.uint8)
    white = cv2.morphologyEx(darkest(rgb), cv2.MORPH_CLOSE, brush)
    white = (white >= 246).astype(np.uint8)
    _, parts, stats, _ = cv2.connectedComponentsWithStats(white, connectivity=4)
    small = stats[:, cv2.CC_STAT_AREA] < 60000  # bigger is the page around the map
    small[0] = False
    white = small[parts.astype(np.intp)].astype(np.uint8)
    return cv2.morphologyEx(white, cv2.MORPH_OPEN, brush).astype(np.uint8)

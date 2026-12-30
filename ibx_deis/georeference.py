"""Fit the joined map to feet on the ground, by matching its streets to OpenStreetMap's.

Feet are EPSG:2263, the New York State Plane, whose y points up.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

import cv2
import numpy as np

from ibx_deis.files import load_json
from ibx_deis.geometry import Floats
from ibx_deis.raster import Bytes, Raster, brightest, darkest, open_raster
from ibx_deis.sources.osm import Way
from ibx_deis.step import Inputs, Step

FEET_PER_PIXEL = 1.566  # near enough to start from
COARSE = 16  # map pixels to a pixel of the first match, which finds where the whole map is
FINE = 2  # and of the second, which places each tile
TILE = 1600
STRIDE = 1600
REACH = 60  # how far a tile may be from where the first match puts it, in fine pixels
LEAST_STREET = 15  # mean brightness of a tile with enough streets to match
LEAST_SCORE = 0.55


class Transform(TypedDict):
    map_px_to_epsg2263_ft: list[list[float]]  # two rows of three: an affine matrix
    median_ft: float


class Osm(TypedDict):
    ways: list[Way]


@dataclass(frozen=True)
class Lines:
    """Lines in feet, with the corners of the box around each, to find those in a place quickly."""

    points: list[Floats]
    low: Floats
    high: Floats


def bounded(points: list[Floats]) -> Lines:
    low = np.array([line.min(axis=0) for line in points])
    return Lines(points, low, np.array([line.max(axis=0) for line in points]))


def streets(rgb: Bytes) -> Bytes:
    """Pixels in the street color."""
    low, high = darkest(rgb), brightest(rgb)
    return ((low >= 218) & (high <= 232) & (high - low < 8)).astype(np.uint8) * 255


def shrink(mask: Bytes, width: int, height: int) -> Bytes:
    shrunk = cv2.resize(mask, (width, height), interpolation=cv2.INTER_AREA)
    return shrunk.astype(np.uint8, copy=False)


def all_streets(raster: Raster) -> Bytes:
    """The whole map's streets, at the coarse scale."""
    side = 64  # coarse pixels, of a square to read at once
    far = side * COARSE
    out = np.zeros((raster.height // COARSE, raster.width // COARSE), np.uint8)
    for y in range(0, out.shape[0], side):
        for x in range(0, out.shape[1], side):
            if not raster.blank(x * COARSE, y * COARSE, far, far):
                part = out[y : y + side, x : x + side]
                rows, columns = part.shape
                here = raster.window(x * COARSE, y * COARSE, columns * COARSE, rows * COARSE)
                part[:] = shrink(streets(here), columns, rows)
    return out


def draw(
    lines: Lines,
    corner: tuple[float, float],
    feet_per_pixel: float,
    size: tuple[int, int],
    width: float,
) -> Bytes:
    """Lines `width` feet wide, on a picture whose top left corner is at `corner`."""
    out = np.zeros((size[1], size[0]), np.uint8)
    thick = max(1, round(width / feet_per_pixel))
    left, bottom = ((lines.low - corner) / (feet_per_pixel, -feet_per_pixel)).T
    right, top = ((lines.high - corner) / (feet_per_pixel, -feet_per_pixel)).T
    outside = (np.maximum(right, bottom) < 0) | (left > size[0]) | (top > size[1])
    for i in np.flatnonzero(~outside):
        spots = (lines.points[i] - corner) / (feet_per_pixel, -feet_per_pixel)
        # The last argument is how many bits of each coordinate are a fraction.
        whole = (spots * 16).round().astype(np.int32)
        cv2.polylines(out, [whole], False, 255, thick, cv2.LINE_AA, 4)
    return out


def whole_match(mask: Bytes, lines: Lines) -> tuple[float, float]:
    """Where the map's top left corner is, by sliding it over all the streets at once."""
    west, south = lines.low.min(axis=0).tolist()
    east, north = lines.high.max(axis=0).tolist()
    step = FEET_PER_PIXEL * COARSE
    width, height = int((east - west) / step) + 1, int((north - south) / step) + 1
    canvas = (
        cv2.getOptimalDFTSize(height + mask.shape[0]),
        cv2.getOptimalDFTSize(width + mask.shape[1]),
    )
    there, here = np.zeros(canvas, np.float32), np.zeros(canvas, np.float32)
    there[:height, :width] = draw(lines, (west, north), step, (width, height), 35) / 255
    here[: mask.shape[0], : mask.shape[1]] = mask / 255
    product = cv2.mulSpectrums(cv2.dft(there), cv2.dft(here), 0, conjB=True)
    score = cv2.idft(product, flags=cv2.DFT_SCALE | cv2.DFT_REAL_OUTPUT)
    _, _, _, (column, row) = cv2.minMaxLoc(score)
    return west + column * step, north - row * step


def peak_between(before: float, at: float, after: float) -> float:
    """How far a peak is from its highest sample, from a parabola through its neighbors."""
    return 0.5 * (before - after) / (before - 2 * at + after)


def tile_matches(
    raster: Raster, lines: Lines, origin: tuple[float, float]
) -> Iterator[tuple[tuple[float, float], tuple[float, float]]]:
    """The middle of each tile, in map pixels and in feet."""
    side = TILE // FINE
    step = FEET_PER_PIXEL * FINE
    for top in range(0, raster.height - TILE, STRIDE):
        for left in range(0, raster.width - TILE, STRIDE):
            if raster.blank(left, top, TILE, TILE):
                continue
            tile = shrink(streets(raster.window(left, top, TILE, TILE)), side, side)
            if tile.mean() < LEAST_STREET:
                continue
            corner = (
                origin[0] + left * FEET_PER_PIXEL - REACH * step,
                origin[1] - top * FEET_PER_PIXEL + REACH * step,
            )
            wide = side + 2 * REACH
            around = cv2.GaussianBlur(draw(lines, corner, step, (wide, wide), 30), (0, 0), 3)
            blurred = cv2.GaussianBlur(tile, (0, 0), 3)
            score = cv2.matchTemplate(around, blurred, cv2.TM_CCOEFF_NORMED)
            _, peak, _, (dx, dy) = cv2.minMaxLoc(score)
            if peak < LEAST_SCORE or not (1 < dx < 2 * REACH - 1 and 1 < dy < 2 * REACH - 1):
                continue
            across = peak_between(*score[dy, dx - 1 : dx + 2].tolist())
            down = peak_between(*score[dy - 1 : dy + 2, dx].tolist())
            x, y = left + TILE / 2, top + TILE / 2
            east = origin[0] + x * FEET_PER_PIXEL + (dx + across - REACH) * step
            north = origin[1] - y * FEET_PER_PIXEL - (dy + down - REACH) * step
            yield (x, y), (east, north)


def fit(pixels: Floats, feet: Floats) -> tuple[Floats, float]:
    """The affine matrix that best fits, without the tiles that don't, and its median error."""
    design = np.column_stack([pixels, np.ones(len(pixels))])
    keep = np.ones(len(pixels), np.bool_)
    matrix, error = np.zeros((3, 2)), np.zeros(len(pixels))
    for _ in range(6):
        matrix = np.linalg.lstsq(design[keep], feet[keep], rcond=None)[0]
        gaps = design @ matrix - feet
        error = np.hypot(gaps[:, 0], gaps[:, 1])
        keep = error < max(6.0, 2.5 * float(np.median(error[keep])))
    return matrix.T, float(np.median(error[keep]))


def run(inputs: Inputs, out: Path) -> None:
    raster = open_raster(inputs["map"])
    ways = load_json(inputs["osm"] / "osm-rail.json", Osm)["ways"]
    lines = bounded([np.array(way["xy"]) for way in ways if way["kind"] == "street"])
    origin = whole_match(all_streets(raster), lines)
    pixels, feet = zip(*tile_matches(raster, lines, origin), strict=True)
    matrix, error = fit(np.array(pixels), np.array(feet))
    found: Transform = {"map_px_to_epsg2263_ft": matrix.tolist(), "median_ft": error}
    (out / "map-to-state-plane.json").write_text(json.dumps(found))


def georeference(joined_map: Step, osm: Step) -> Step:
    return Step("georeference", run, {"map": joined_map, "osm": osm})

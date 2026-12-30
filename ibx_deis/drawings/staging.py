"""The construction staging markers of DEIS Figures 17-2 to 17-4.

Each figure is lined up by its IBX line, starting from two station marks and its scale.
"""

import json
from pathlib import Path
from typing import TypedDict

import cv2
import numpy as np
from scipy.spatial import cKDTree

from ibx_deis.cache import Inputs
from ibx_deis.drawings import pictures
from ibx_deis.existing import rail
from ibx_deis.files import load_json
from ibx_deis.geometry import Floats, Layers, every, load_affine, spot
from ibx_deis.mapdata import Mark, Point
from ibx_deis.raster import Bytes
from ibx_deis.sources.osm import Way

TITLE = "Potential construction staging area (approximate spot)"
LEGEND = 0.868  # how far down each picture its legend starts
SAME = 130  # feet: marks this close on two figures are one
# How far the IBX line may be from the freight line to count, in feet, for each round.
ROUGH = (3000, 1500, 800, *[400] * 30)
FINE = [200] * 60


class Start(TypedDict):
    street: str
    pixel: Point


class Figure(TypedDict):
    page: int
    starts: list[Start]


class Settings(TypedDict):
    feet_per_pixel: float
    figure: list[Figure]


def nearest_on(line: Floats, ways: list[Way], street: str) -> Floats:
    """The point of a street that is nearest to the freight line."""
    points = np.vstack(rail.streets(ways, street))
    far, _ = cKDTree(line).query(points)
    return points[np.argmin(far)]


def upright(points: Floats) -> Floats:
    """Pixels with y pointing up."""
    return points * (1, -1)


def line_and_marks(image: Bytes) -> tuple[Floats, list[Floats]]:
    """Pixels of the blue IBX line, and the middles of the red marks."""
    blue, green, red = (image[..., i].astype(int) for i in range(3))
    legend = int(len(image) * LEGEND)
    ys, xs = np.nonzero(((blue > 170) & (red < 120) & (green < 150))[:legend])
    marks = ((red > 190) & (green < 70) & (blue < 70)).astype(np.uint8)
    marks[legend:] = 0
    _, _, stats, _ = cv2.connectedComponentsWithStats(marks)
    # Marks have dark outlines, so each is its own blob, unless a station circle cuts one in two.
    middles: list[Floats] = []
    for left, top, width, height, area in stats[1:].tolist():
        middle = np.array([left + width / 2, top + height / 2])
        if area > 20 and all(np.linalg.norm(middle - other) > 6 for other in middles):
            middles.append(middle)
    return np.column_stack((xs, ys)).astype(float), middles


def shift_of(line: Floats, track: Floats, scale: float, here: Floats, there: Floats) -> Floats:
    """What to add to a figure's pixels, once at the right scale, to put its line on the track."""
    tree = cKDTree(track)
    # The first guess has a scale of its own, from the two station marks.
    guess, *_ = np.linalg.lstsq(
        np.vstack([np.column_stack((here[:, i], np.eye(2)[[i] * len(here)])) for i in (0, 1)]),
        np.concatenate((there[:, 0], there[:, 1])),
        rcond=None,
    )
    shift = guess[1:]
    for i, reach in enumerate((*ROUGH, *FINE)):
        far, near = tree.query(line * (guess[0] if i == 0 else scale) + shift)
        ok = far < reach
        off = track[near[ok]] - (line[ok] * scale + shift)
        shift = shift + (np.median(off, axis=0) if reach > 400 else np.mean(off, axis=0))
    far, _ = tree.query(line * scale + shift)
    print(f"  the line is within {np.median(far):.0f} ft")
    return shift


def run(inputs: Inputs, out: Path) -> None:
    settings = load_json(inputs["settings"], Settings)
    affine = load_affine(inputs["affine"])
    ways = rail.load(inputs["osm"])
    track = np.vstack([every(line, 40) for line in rail.freight_line(ways)])
    scale = settings["feet_per_pixel"]
    placed: list[Floats] = []
    for figure in settings["figure"]:
        line, marks = line_and_marks(pictures.load(inputs["pictures"], figure["page"]))
        here = upright(np.array([s["pixel"] for s in figure["starts"]]))
        there = np.array([nearest_on(track, ways, s["street"]) for s in figure["starts"]])
        shift = shift_of(upright(line), track, scale, here, there)
        spots = upright(np.array(marks)) * scale + shift
        # Neighboring figures overlap.
        placed += [p for p in spots if all(np.linalg.norm(p - q) > SAME for q in placed)]
    marked: list[Mark] = [
        {"at": spot(at), "title": TITLE, "approximate": True}
        for at in affine.to_pixels(np.array(placed))
    ]
    layers: Layers = {"shapes": {}, "marks": {"staging": marked}}
    (out / "layers.json").write_text(json.dumps(layers))

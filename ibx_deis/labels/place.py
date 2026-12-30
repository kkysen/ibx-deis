"""Turn readings into real text: name each one, and fit it to the ink it replaces."""

import json
import math
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import ImageFont

from ibx_deis.cache import Inputs
from ibx_deis.files import load_json
from ibx_deis.geometry import Floats, load_affine
from ibx_deis.georeference import Osm
from ibx_deis.labels.names import ByHand, Move, Name, load_corrections, name_of, plain
from ibx_deis.labels.placed import TEXT, Lettering, Text
from ibx_deis.labels.readings import Reading, load_readings
from ibx_deis.mapdata import Label
from ibx_deis.raster import Raster, brightest, open_raster
from ibx_deis.sources.osm import Way

type Fonts = dict[bool, ImageFont.FreeTypeFont]  # by whether it is bold

NEAR_FEET = 1200
MARGIN = 6  # around a reading's box, in case it cuts off some ink
INK = 120  # darker than this is lettering
GROUND = 204  # the gray of the map's background
UNITS = 1000  # the size fonts are measured at
# How much the text may be stretched to be as wide as the ink. Beyond this it was misread.
# 0.85 to 1.18 suited Tahoma; Open Sans is wider for its height, mostly in the regular weight.
LEAST_STRETCH = {False: 0.75, True: 0.86}  # by whether it is bold
MOST_STRETCH = 1.18


class Streets(NamedTuple):
    """Every point of every street, and the street's name."""

    points: Floats
    names: NDArray[np.str_]

    def near(self, at: Floats, reach: float) -> set[str]:
        gaps = self.points - at
        return set(np.unique(self.names[np.hypot(gaps[:, 0], gaps[:, 1]) < reach]).tolist())


class Extent(NamedTuple):
    left: float
    top: float
    right: float
    bottom: float


def streets_of(ways: Sequence[Way]) -> Streets:
    named = [way for way in ways if way["kind"] == "street" and way["tags"]["name"]]
    names = [plain(way["tags"]["name"]) for way in named]
    counts = [len(way["xy"]) for way in named]
    points = np.concatenate([np.array(way["xy"]) for way in named])
    return Streets(points, np.repeat(np.array(names), counts))


def ink_extent(raster: Raster, reading: Reading) -> Extent | None:
    """The tightest box around the letters, from their middle and along their angle."""
    x, y = reading["x"], reading["y"]
    wide, tall = (round(reading[side] + 2 * MARGIN) for side in ("width", "height"))
    reach = int(math.hypot(wide, tall) / 2) + 4
    left, top = int(x) - reach, int(y) - reach
    if min(left, top) < 0 or left + 2 * reach > raster.width or top + 2 * reach > raster.height:
        return None
    around = brightest(raster.window(left, top, 2 * reach, 2 * reach))
    turn = cv2.getRotationMatrix2D((x - left, y - top), reading["angle"], 1)
    turn[0, 2] += wide / 2 - (x - left)
    turn[1, 2] += tall / 2 - (y - top)
    flat = cv2.warpAffine(around, turn, (wide, tall), flags=cv2.INTER_LINEAR, borderValue=(GROUND,))
    ink = (flat < INK).astype(np.uint8)
    _, parts, stats, centers = cv2.connectedComponentsWithStats(ink, connectivity=8)
    keep = np.zeros(len(stats), np.bool_)
    for i, (px, _, w, h, area) in enumerate(stats.tolist()):
        # Lines that cross the lettering reach the sides, or are too tall or too far off its middle.
        inside = 0.2 * tall < centers[i][1] < 0.8 * tall and px > 0 and px + w < wide
        keep[i] = i > 0 and inside and area >= 4 and h < 0.85 * tall
    ys, xs = np.nonzero(keep[parts.astype(np.intp)])
    if len(xs) < 20:
        return None
    return Extent(
        float(xs.min()) - wide / 2,
        float(ys.min()) - tall / 2,
        float(xs.max()) + 1 - wide / 2,
        float(ys.max()) + 1 - tall / 2,
    )


def fit(reading: Reading, name: Name, ink: Extent, font: ImageFont.FreeTypeFont) -> Label | None:
    """Size and place the text so that it covers the ink."""
    left, top, right, bottom = font.getbbox(name.text, anchor="ls")
    size = (ink.bottom - ink.top) / (bottom - top)
    stretch = (ink.right - ink.left) / ((right - left) * size)
    if not LEAST_STRETCH[name.bold] < stretch < MOST_STRETCH:
        return None
    start = ink.left - left * size * stretch
    base = ink.bottom - bottom * size
    along = math.radians(reading["angle"])
    return {
        "text": name.text,
        "at": (
            round(reading["x"] + start * math.cos(along) - base * math.sin(along), 1),
            round(reading["y"] + start * math.sin(along) + base * math.cos(along), 1),
        ),
        "angle": round(reading["angle"], 1),
        "size": round(size * UNITS, 1),
        "length": round(font.getlength(name.text) * size * stretch, 1),
        "bold": name.bold,
    }


def lettering(reading: Reading) -> Lettering:
    width, height = reading["width"] + 6, reading["height"] + 4
    return reading["x"], reading["y"], width, height, reading["angle"]


def moved(text: Text, moves: Sequence[Move]) -> Text:
    label = text["label"].copy()
    for move in moves:
        near = math.dist(text["lettering"][:2], move["read_at"]) < 2
        if near and label["text"] == move["text"]:
            label["at"] = move["to"]
    return {"label": label, "lettering": text["lettering"]}


def by_hand(reading: Reading, labels: Sequence[ByHand]) -> Label | None:
    here = (reading["x"], reading["y"])
    return next((each["label"] for each in labels if math.dist(here, each["read_at"]) < 2), None)


def embolden(labels: Sequence[Label]) -> None:
    """A middle line such as `Street` in a station's name reads as a street name on its own."""
    for label in labels:
        if abs(label["angle"]) >= 1:
            continue
        x, y = label["at"]
        beside = sum(
            other["bold"]
            and abs(other["at"][0] - x) < 40
            and 0 < abs(other["at"][1] - y) < 1.7 * other["size"]
            for other in labels
        )
        if beside >= 2 or (label["text"] == "Street" and beside):
            label["bold"] = True


def run(inputs: Inputs, out: Path) -> None:
    corrections = load_corrections(inputs["corrections"])
    raster = open_raster(inputs["map"])
    affine = load_affine(inputs["georeference"])
    streets = streets_of(load_json(inputs["osm"] / "osm-rail.json", Osm)["ways"])
    fonts: Fonts = {
        bold: ImageFont.truetype(inputs[kind] / corrections["font"][kind]["name"], UNITS)
        for bold, kind in ((False, "regular"), (True, "bold"))
    }

    def placed() -> Iterator[Text]:
        for reading in load_readings(inputs["readings"]):
            at = affine.to_feet([(reading["x"], reading["y"])])[0]
            near = streets.near(at, NEAR_FEET + reading["width"])
            name = name_of(reading, near, corrections)
            ink = ink_extent(raster, reading) if name else None
            label = fit(reading, name, ink, fonts[name.bold]) if name and ink else None
            label = label or by_hand(reading, corrections["by_hand"])
            if label:
                yield {"label": label, "lettering": lettering(reading)}

    found = list(placed())
    embolden([text["label"] for text in found])
    found = [moved(text, corrections["move"]) for text in found]
    (out / TEXT).write_text(json.dumps(found, indent=0))

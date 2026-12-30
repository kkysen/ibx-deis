"""Turn readings into real text: name each one, and fit it to the ink it replaces."""

import itertools
import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np
from PIL import ImageFont
from shapely import LineString, Polygon, STRtree, get_coordinates
from shapely import Point as Dot

from ibx_deis.files import load_json
from ibx_deis.geometry import Affine, load_affine
from ibx_deis.georeference import Osm
from ibx_deis.labels.names import ByHand, Move, Name, blocks, load_corrections, name_of, plain
from ibx_deis.labels.placed import TEXT, UNREAD, Lettering, Text
from ibx_deis.labels.readings import Reading, load_readings
from ibx_deis.mapdata import Label
from ibx_deis.raster import Raster, brightest, open_raster
from ibx_deis.sources.osm import Way
from ibx_deis.step import Inputs

type Fonts = dict[bool, ImageFont.FreeTypeFont]  # by whether it is bold

NEAR = 770  # pixels, about 1,200 feet: how far away a street can be for a full reading of its name
ASIDE = 45  # pixels: how far off its street a name can be
TURN = 12  # degrees between a name and its street
LIKELY = 0.8  # a reading less sure than this may not be lettering at all
MARGIN = 6  # around a reading's box, in case it cuts off some ink
INK = 120  # darker than this is lettering
GROUND = 204  # the gray of the map's background
UNITS = 1000  # the size fonts are measured at
# How much the text may be stretched to be as wide as the ink. Beyond this it was misread.
# 0.85 to 1.18 suited Tahoma; Open Sans is wider for its height, mostly in the regular weight.
LEAST_STRETCH = {False: 0.75, True: 0.86}  # by whether it is bold
MOST_STRETCH = 1.18
USUAL_STRETCH = {False: 0.89, True: 0.95}
SMALLEST, LARGEST = 15, 50  # pixels: the sizes of the maps' lettering


class Streets:
    """The streets' names, by where they run, in map pixels."""

    def __init__(self, ways: Sequence[Way], affine: Affine) -> None:
        self.names: list[str] = []
        pieces: list[LineString] = []
        for way in ways:
            if way["kind"] == "street" and way["tags"]["name"]:
                points = affine.to_pixels(way["xy"])
                pieces += [LineString(ends) for ends in itertools.pairwise(points)]
                self.names += [plain(way["tags"]["name"])] * (len(points) - 1)
        self.pieces = STRtree(pieces)

    def near(self, at: Dot, reach: float) -> set[str]:
        found = self.pieces.query(at, predicate="dwithin", distance=reach)
        return {self.names[i] for i in found.tolist()}

    def through(self, at: Dot, angle: float) -> set[str]:
        """The names of the streets that run through a spot in about this direction."""
        out: set[str] = set()
        for i in self.pieces.query(at, predicate="dwithin", distance=ASIDE).tolist():
            (x0, y0), (x1, y1) = get_coordinates(self.pieces.geometries[i]).tolist()
            turn = math.degrees(math.atan2(y1 - y0, x1 - x0)) - angle
            if abs((turn + 90) % 180 - 90) < TURN:
                out.add(self.names[i])
        return out


class Extent(NamedTuple):
    left: float
    top: float
    right: float
    bottom: float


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
    left, top, right, bottom = font.getbbox(name.read, anchor="ls")
    size = (ink.bottom - ink.top) / (bottom - top)
    stretch = (ink.right - ink.left) / ((right - left) * size)
    base = ink.bottom - bottom * size
    if not LEAST_STRETCH[name.bold] < stretch < MOST_STRETCH:
        # Something that touches the letters is measured with them. Their length is still right.
        stretch = USUAL_STRETCH[name.bold]
        size = (ink.right - ink.left) / ((right - left) * stretch)
        base = -(top + bottom) / 2 * size
    if not SMALLEST < size * UNITS < LARGEST:
        return None
    # Where the name starts, if the reading is only a part of it.
    shared = max(blocks(name.read, name.text), key=lambda block: block[2], default=(0, 0, 0))
    before = font.getlength(name.read[: shared[0]]) - font.getlength(name.text[: shared[1]])
    start = ink.left + (before - left) * size * stretch
    turn = math.radians(reading["angle"])
    return {
        "text": name.text,
        "at": (
            round(reading["x"] + start * math.cos(turn) - base * math.sin(turn), 1),
            round(reading["y"] + start * math.sin(turn) + base * math.cos(turn), 1),
        ),
        "angle": round(reading["angle"], 1),
        "size": round(size * UNITS, 1),
        "length": round(font.getlength(name.text) * size * stretch, 1),
        "bold": name.bold,
    }


def area_of(label: Label) -> Polygon:
    """The box around a label's letters."""
    turn = math.radians(label["angle"])
    ahead = np.array([math.cos(turn), math.sin(turn)])
    up = np.array([ahead[1], -ahead[0]]) * label["size"] * 0.7
    start = np.array(label["at"])
    end = start + ahead * label["length"]
    return Polygon([start, end, end + up, start + up])


def without_repeats(found: Sequence[tuple[Text, float]]) -> list[Text]:
    """The labels without those over another one of the same street. Each has how sure it is.

    A name can be read in two pieces, or twice where two sheets meet.
    """
    kept: list[tuple[Text, Polygon]] = []
    for text, _ in sorted(found, key=lambda each: -each[1]):
        area = area_of(text["label"])
        repeats = any(
            other["label"]["text"] == text["label"]["text"] and area.intersects(around)
            for other, around in kept
        )
        if not repeats:
            kept.append((text, area))
    return [text for text, _ in kept]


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
    streets = Streets(load_json(inputs["osm"] / "osm-rail.json", Osm)["ways"], affine)
    fonts: Fonts = {
        bold: ImageFont.truetype(inputs[kind] / corrections["font"][kind]["name"], UNITS)
        for bold, kind in ((False, "regular"), (True, "bold"))
    }

    found: list[tuple[Text, float]] = []
    unread: list[Lettering] = []
    for reading in load_readings(inputs["readings"]):
        at = Dot(reading["x"], reading["y"])
        near = streets.near(at, NEAR + reading["width"])
        here = streets.through(at, reading["angle"])
        name = name_of(reading, near, here, corrections)
        ink = ink_extent(raster, reading) if name else None
        label = fit(reading, name, ink, fonts[name.bold]) if name and ink else None
        label = label or by_hand(reading, corrections["by_hand"])
        if label:
            text: Text = {"label": label, "lettering": lettering(reading)}
            found.append((text, reading["score"] * len(name.read if name else label["text"])))
        elif reading["score"] > LIKELY and len(reading["text"].strip()) > 1:
            unread.append(lettering(reading))
    texts = without_repeats(found)
    embolden([text["label"] for text in texts])
    texts = [moved(text, corrections["move"]) for text in texts]
    print(f"  {len(texts)} names, {len(found) - len(texts)} repeats, {len(unread)} not read")
    (out / TEXT).write_text(json.dumps(texts, indent=0))
    (out / UNREAD).write_text(json.dumps(unread))

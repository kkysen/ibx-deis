"""Turn readings into real text: name each one, and fit it to the ink it replaces."""

import itertools
import json
import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from shapely import LineString, Polygon, STRtree, get_coordinates
from shapely import Point as Dot

from ibx_deis.files import load_json
from ibx_deis.geometry import Affine, load_affine
from ibx_deis.georeference import Osm
from ibx_deis.labels.names import (
    ByHand,
    Move,
    Name,
    blocks,
    is_kind,
    load_corrections,
    name_of,
    plain,
    shown_words,
    two_lines,
)
from ibx_deis.labels.placed import TEXT, UNREAD, Lettering, Text
from ibx_deis.labels.readings import Reading, load_readings
from ibx_deis.mapdata import Label
from ibx_deis.raster import Bytes, Raster, brightest, open_raster
from ibx_deis.sources.osm import Way
from ibx_deis.step import Inputs

type Fonts = dict[bool, ImageFont.FreeTypeFont]  # by whether it is bold

NEAR = 770  # pixels, about 1,200 feet: how far away a street can be for a full reading of its name
ASIDE = 45  # pixels: how far off its street a name can be
TURN = 12  # degrees between a name and its street
LONE_TURN = 8  # the same if all that's read is `Avenue`, which could be any street's
TURN_BETWEEN = 20  # degrees between two lines of a name, as a short one's angle is a rough one
SQUARE = 1.7  # times as wide as it's tall: `59` is less than this
LIKELY = 0.8  # a reading less sure than this may not be lettering at all
MARGIN = 6  # around a reading's box, in case it cuts off some ink
TOUCHING = 0.1  # of the smaller label: less of it under another isn't seen
TALLER = 2  # times as tall: the most that one lettering's box grows to take in a repeat's
INK = 120  # darker than this is lettering
GROUND = 204  # the gray of the map's background
UNITS = 1000  # the size fonts are measured at
# How much the text may be stretched to be as wide as the ink. Beyond this it was misread.
# 0.85 to 1.18 suited Tahoma; Open Sans is wider for its height, mostly in the regular weight.
LEAST_STRETCH = {False: 0.75, True: 0.86}  # by whether it is bold
MOST_STRETCH = 1.18
USUAL_STRETCH = {False: 0.89, True: 0.95}
SMALLEST, LARGEST = 15, 50  # pixels: the sizes of the maps' lettering
SMALLEST_USED = 18  # smaller text would only be matching a part of the letters
USUAL_LARGE = 38  # the size of most of the streets' names
LARGEST_USED = 43  # what is measured as larger than this has something else touching it
BLUR = 1.5  # pixels, as the maps' font isn't quite the same as ours
ALIKE = 0.45  # the least that text has to be like the ink, up to 1, to be put where it matches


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

    def through(self, at: Dot, angle: float, most: float = TURN) -> set[str]:
        """The names of the streets that run through a spot in about this direction."""
        out: set[str] = set()
        for i in self.pieces.query(at, predicate="dwithin", distance=ASIDE).tolist():
            (x0, y0), (x1, y1) = get_coordinates(self.pieces.geometries[i]).tolist()
            turn = math.degrees(math.atan2(y1 - y0, x1 - x0)) - angle
            if abs((turn + 90) % 180 - 90) < most:
                out.add(self.names[i])
        return out


class Extent(NamedTuple):
    """Where the ink of some lettering is, from its middle and along its angle."""

    left: float
    top: float
    right: float
    bottom: float


class Ink(NamedTuple):
    extent: Extent
    level: Bytes  # the ink turned to read left to right, with the lettering's middle in its own


def ink_of(raster: Raster, reading: Reading) -> Ink | None:
    """The letters of a reading, without what's around them."""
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
    level = keep[parts.astype(np.intp)]
    ys, xs = np.nonzero(level)
    if len(xs) < 20:
        return None
    extent = Extent(
        float(xs.min()) - wide / 2,
        float(ys.min()) - tall / 2,
        float(xs.max()) + 1 - wide / 2,
        float(ys.max()) + 1 - tall / 2,
    )
    return Ink(extent, level.astype(np.uint8))


class Fitted(NamedTuple):
    size: float  # of the font's units
    stretch: float
    start: float  # of the text, along its angle from the lettering's middle
    base: float  # its baseline, down from the middle


def matched(ink: Ink, name: Name, font: ImageFont.FreeTypeFont) -> Fitted | None:
    """The size and place at which the text covers the ink best, whatever else touches it."""
    left, top, right, bottom = font.getbbox(name.read, anchor="ls")
    image = Image.new("L", (math.ceil(right - left), math.ceil(bottom - top)))
    ImageDraw.Draw(image).text((-left, -top), name.read, font=font, fill=255, anchor="ls")
    # Shrunk once to near the sizes tried, so that each doesn't start from the largest.
    letters = np.asarray(image.reduce(UNITS // (2 * LARGEST)))
    tall, wide = ink.level.shape
    edge = tall // 2
    ground = cv2.copyMakeBorder(ink.level * 255, edge, edge, edge, edge, cv2.BORDER_CONSTANT)
    ground = cv2.GaussianBlur(ground, (0, 0), BLUR)
    best, found = ALIKE, None
    for pixels in range(SMALLEST_USED, LARGEST_USED + 1):
        for squeeze in (0.94, 1, 1.06):
            size, stretch = pixels / UNITS, USUAL_STRETCH[name.bold] * squeeze
            shape = round((right - left) * size * stretch), round((bottom - top) * size)
            if shape[0] > wide + edge or shape[1] > tall + edge:
                continue
            text = cv2.resize(letters, shape, interpolation=cv2.INTER_AREA)
            text = cv2.GaussianBlur(text, (0, 0), BLUR)
            _, alike, _, (x, y) = cv2.minMaxLoc(
                cv2.matchTemplate(ground, text, cv2.TM_CCOEFF_NORMED)
            )
            # Small text can match a part of the letters, so what it leaves out counts too.
            inside = ground[y : y + shape[1], x : x + shape[0]].sum() / max(1, ground.sum())
            alike *= math.sqrt(inside)
            if alike > best:
                best = alike
                start = x - edge - wide / 2 - left * size * stretch
                found = Fitted(size, stretch, start, y - edge - tall / 2 - top * size)
    return found


def measured(ink: Extent, name: Name, font: ImageFont.FreeTypeFont) -> Fitted | None:
    """The size and place at which the text is as wide and tall as the ink, if it can be both."""
    left, top, right, bottom = font.getbbox(name.read, anchor="ls")
    size = (ink.bottom - ink.top) / (bottom - top)
    stretch = (ink.right - ink.left) / ((right - left) * size)
    if size * UNITS > LARGEST_USED or not LEAST_STRETCH[name.bold] < stretch < MOST_STRETCH:
        return None
    return Fitted(size, stretch, ink.left - left * size * stretch, ink.bottom - bottom * size)


def by_length(ink: Extent, name: Name, font: ImageFont.FreeTypeFont) -> Fitted:
    """The size at which the text is as long as the ink, whose height something else changed."""
    left, top, right, bottom = font.getbbox(name.read, anchor="ls")
    stretch = USUAL_STRETCH[name.bold]
    size = (ink.right - ink.left) / ((right - left) * stretch)
    start = ink.left - left * size * stretch
    if size * UNITS > LARGEST_USED and name.text.lower().endswith(name.read.lower()[1:]):
        # The first letter is cut through, so only the name's end is where the ink's is.
        size = USUAL_LARGE / UNITS
        start = ink.right - right * size * stretch
    return Fitted(size, stretch, start, -(top + bottom) / 2 * size)


def fit(name: Name, ink: Ink, font: ImageFont.FreeTypeFont) -> Fitted:
    """The size and place at which what was read of a name covers the ink."""
    return (
        measured(ink.extent, name, font)
        or matched(ink, name, font)
        or by_length(ink.extent, name, font)
    )


def label_of(
    reading: Reading, name: Name, fitted: Fitted, font: ImageFont.FreeTypeFont
) -> Label | None:
    """The whole name, where the part of it that was read fits."""
    size, stretch, start, base = fitted
    if not SMALLEST < size * UNITS < LARGEST:
        return None
    # Where the name starts, if the reading is only a part of it.
    shared = max(blocks(name.read, name.text), key=lambda block: block[2], default=(0, 0, 0))
    before = font.getlength(name.read[: shared[0]]) - font.getlength(name.text[: shared[1]])
    start += before * size * stretch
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


def is_short(reading: Reading) -> bool:
    """Whether lettering is about as wide as it's tall, so that its angle can't be told."""
    return reading["width"] < SQUARE * reading["height"]


def along_other(short: Reading, other: Reading) -> Reading:
    """Short lettering at the angle of the line next to it, the other way up if that takes it."""
    text = short["text"]
    turned = abs(math.remainder(short["angle"] - other["angle"], 360)) > 90
    if turned and re.fullmatch("[0689]+", text):
        text = text[::-1].translate(str.maketrans("69", "96"))
    return {**short, "text": text, "angle": other["angle"]}


def is_under(lower: Reading, upper: Reading) -> bool:
    """Whether a reading is the next line below another."""
    if abs(math.remainder(lower["angle"] - upper["angle"], 360)) > TURN_BETWEEN:
        return False
    turn = math.radians(upper["angle"])
    dx, dy = lower["x"] - upper["x"], lower["y"] - upper["y"]
    aside = abs(dx * math.cos(turn) + dy * math.sin(turn))
    down = dy * math.cos(turn) - dx * math.sin(turn)
    tall = (lower["height"] + upper["height"]) / 2
    # Lines of a name are centered, though some letters of one can be missing.
    return 0.6 * tall < down < 1.5 * tall and aside < 1.5 * tall


def halves(readings: Sequence[Reading], streets: Streets) -> dict[int, tuple[Name, float]]:
    """What the readings say that are each one line of a street's name, by where they are.

    With each is the angle of the longer line, which is the one measured better.
    """
    out: dict[int, tuple[Name, float]] = {}
    spots = STRtree([Dot(each["x"], each["y"]) for each in readings])
    for i, upper in enumerate(readings):
        at = Dot(upper["x"], upper["y"])
        for j in spots.query(at, predicate="dwithin", distance=2 * upper["height"]).tolist():
            above, lower = upper, readings[j]
            if is_short(above) and not is_short(lower):
                above = along_other(above, lower)
            elif is_short(lower) and not is_short(above):
                lower = along_other(lower, above)
            if i == j or not is_under(lower, above):
                continue
            near = streets.near(at, NEAR)
            here = streets.through(at, above["angle"]) | streets.through(
                Dot(lower["x"], lower["y"]), lower["angle"]
            )
            if names := two_lines(above, lower, near, here):
                angle = max(above, lower, key=lambda each: each["width"])["angle"]
                out[i], out[j] = ((name, angle) for name in names)
    return out


class Found(NamedTuple):
    text: Text
    sure: float
    shorter: Sequence[Label] = ()  # just the words that some or all of was read, if fewer


def covering(one: Lettering, other: Lettering) -> Lettering:
    """A box around two pieces of lettering, at the first one's angle."""
    turn = math.radians(one[4])
    ahead = np.array((math.cos(turn), math.sin(turn)))
    axes = np.stack((ahead, (-ahead[1], ahead[0])))
    spots = np.vstack([cv2.boxPoints((x[:2], x[2:4], x[4])) for x in (one, other)]) @ axes.T
    low, high = spots.min(axis=0), spots.max(axis=0)
    x, y = ((low + high) / 2 @ axes).tolist()
    width, height = (high - low).tolist()
    return x, y, width, height, one[4]


class Kept(NamedTuple):
    text: Text
    area: Polygon
    shorter: Sequence[Label] = ()


def clear(area: Polygon, kept: Sequence[Kept]) -> bool:
    """Whether nothing kept is under a label, but for the ends of what's next to it."""
    return not any(
        area.intersection(other.area).area > TOUCHING * min(area.area, other.area.area)
        for other in kept
    )


def shortened(found: Found, kept: Sequence[Kept]) -> Kept:
    """A name with as many of its words as there's room for."""
    labels = (found.text["label"], *found.shorter)
    label = next((each for each in labels if clear(area_of(each), kept)), labels[-1])
    return Kept({**found.text, "label": label}, area_of(label), found.shorter)


def repeated(one: Kept, kept: Sequence[Kept]) -> int | None:
    """Which label kept says the same in the same place."""
    says = one.text["label"]["text"]
    return next(
        (
            i
            for i, other in enumerate(kept)
            if other.text["label"]["text"] == says and one.area.intersects(other.area)
        ),
        None,
    )


def without_repeats(found: Sequence[Found]) -> list[Text]:
    """The labels without those over another one of the same street.

    A name can be read in two pieces, or twice where two sheets meet.
    Then the one that's kept replaces the letters of both.
    The rest of a cut name is left out if it would be over another name.
    """
    kept: list[Kept] = []
    # Names that were read whole are first, so that a guess at the rest of one gives way.
    for each in sorted(found, key=lambda each: (len(each.shorter) > 0, -each.sure)):
        chosen = shortened(each, kept)
        same = repeated(Kept(each.text, area_of(each.text["label"])), kept)
        if same is None:
            # A lone `Street` read in the middle of another name is a bad reading of that name.
            middle = Dot(each.text["lettering"][:2])
            stray = is_kind(chosen.text["label"]["text"]) and any(
                other.area.contains(middle) for other in kept
            )
            if repeated(chosen, kept) is None and not stray:
                kept.append(chosen)
            continue
        first = kept[same].text
        whole = covering(first["lettering"], each.text["lettering"])
        if whole[3] < TALLER * first["lettering"][3]:
            kept[same] = kept[same]._replace(text={**first, "lettering": whole})
        elif kept[same].shorter and each.shorter:
            # Both are parts of a name that bends, so each is just what it says.
            part = kept[same].shorter[0]
            kept[same] = Kept({**first, "label": part}, area_of(part))
            kept.append(shortened(each, kept))
    return [each.text for each in kept]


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


def box_of(label: Label) -> Lettering:
    x, y = area_of(label).centroid.coords[0]
    return x, y, label["length"] + 6, label["size"], label["angle"]


def replaced(text: Text) -> Text:
    """A name with what's under all of it taken off the map, not only what was read."""
    whole = covering(text["lettering"], box_of(text["label"]))
    fits = whole[3] < TALLER * text["lettering"][3]
    return {**text, "lettering": whole} if fits else text


def unread_by_hand(labels: Sequence[Label]) -> list[Text]:
    """Names whose letters run into other ink so much that there's no reading of them at all."""
    return [{"label": label, "lettering": box_of(label)} for label in labels]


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

    found: list[Found] = []
    unread: list[Lettering] = []
    readings = load_readings(inputs["readings"])
    lines = halves(readings, streets)
    known = set(streets.names)
    for i, reading in enumerate(readings):
        at = Dot(reading["x"], reading["y"])
        near = streets.near(at, NEAR + reading["width"])
        here = streets.through(
            at, reading["angle"], LONE_TURN if is_kind(reading["text"]) else TURN
        )
        if i in lines:
            name, reading["angle"] = lines[i]
        else:
            name = name_of(reading, near, here, corrections, known)
        ink = ink_of(raster, reading) if name else None
        label = by_hand(reading, corrections["by_hand"])
        fits: list[Label | None] = []
        if name and ink and not label:
            font = fonts[name.bold]
            fitted = fit(name, ink, font)
            label = label_of(reading, name, fitted, font)
            fits = [label_of(reading, part, fitted, font) for part in shown_words(name)]
        if label:
            text: Text = {"label": label, "lettering": lettering(reading)}
            sure = reading["score"] * len(name.read if name else label["text"])
            found.append(Found(text, sure, [each for each in fits if each]))
        elif reading["score"] > LIKELY and len(reading["text"].strip()) > 1:
            unread.append(lettering(reading))
    texts = without_repeats(found) + unread_by_hand(corrections["unread"])
    repeats = len(found) + len(corrections["unread"]) - len(texts)
    embolden([text["label"] for text in texts])
    texts = [replaced(moved(text, corrections["move"])) for text in texts]
    print(f"  {len(texts)} names, {repeats} repeats, {len(unread)} not read")
    (out / TEXT).write_text(json.dumps(texts, indent=0))
    (out / UNREAD).write_text(json.dumps(unread))

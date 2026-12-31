"""Read the names in one row of the map.

The reader takes far more work than everything else here, and lettering covers little of the map.
So marks the size of letters are found first, without it, and it only sees the places with some,
cut out and packed together.
"""

import json
import math
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import NamedTuple, TypedDict

import cv2
import numpy as np
from numpy.typing import NDArray
from rapidocr_onnxruntime import RapidOCR

from ibx_deis.files import load_json
from ibx_deis.labels.readings import READINGS, Reading
from ibx_deis.raster import Bytes, brightest, open_raster
from ibx_deis.sheets.catalog import Box
from ibx_deis.step import Inputs

STEP = 1500  # the side of the square whose lettering is looked for at once
AROUND = 500  # past its sides, as lettering in the square can start or end there
SHEET = 1088  # the side of the pictures that places with lettering are packed on; a multiple of 32
SHORTEST_SHEET = 736
INK = 115  # darker than this can be lettering, and the walls of buildings aren't
LEAST, MOST = 3, 60  # pixels: the size of a letter
APART = 17  # pixels: half the widest gap between the letters of one name
ROOM = 24  # pixels to leave around a place, for the reader to tell where its lettering ends
FEWEST = 3  # letters in a name
DASH = 2.5  # how many times as long as it's wide a solid mark has to be to be a dash
LETTER_HEIGHT = 48  # what the reader was trained on
FOUND = 0.85  # how sure to be of lettering that only its marks gave away
CLEAR = 0.9  # a reading of words surer than this is the right way up
STEEP = 70  # degrees: lettering turned less than this is the right way up
EDGE = 16  # pixels: closer to a place's sides than its letters are
LEAST_PART = 250  # square pixels: less of a piece of lettering than this isn't in a place
LIKELY = 0.8  # a reading less sure than this may not be lettering at all
CLOSE = (17, 8, 4)  # pixels: half the widest gaps to join letters across, one after another
MARK_SOLID = (0.22, 0.65)  # of its box: the ink of a letter
WORDS_APART = 1.5  # of a line's height: what is farther apart along it isn't one name
UNSEEN = 150  # pixels of ink: about what two letters have
UNSEEN_PART = 0.2  # of a group's ink
FAINT = 0.12  # of the most ink in a row: less is between lines, or a stray mark
# What the marks in a line have to be like for it to be read, measured on two rows of the map.
WIDEST = 1.1  # of the line's height: the most of its length for each letter; they had up to 0.9
LETTER_LONG = (0.35, 1.2)  # of the line's height: the middle letter; they had 0.4 to 1.0
LETTER_SOLID = (0.36, 0.55)  # of its box: the ink of the middle letter; they had 0.39 to 0.48
LETTER_INK = 0.12  # of the line's box: the least ink; they had 0.14 to 0.38
SHORT, TALL = 9, 45  # pixels: the heights of a line of lettering
GROUND = 204  # the gray of the map's background


class Settings(TypedDict):
    top: int


class Reader:
    """The two halves of RapidOCR that are needed, which its own types leave out."""

    def __init__(self) -> None:
        self.engine = RapidOCR(intra_op_num_threads=1)

    def find(self, sheet: Bytes) -> list[NDArray[np.float32]]:
        """The four corners of each piece of lettering."""
        boxes, _ = self.engine.text_det(sheet)
        return [] if boxes is None else [np.asarray(box, np.float32) for box in boxes]

    def read(self, crops: Sequence[Bytes]) -> list[tuple[str, float]]:
        results, _ = self.engine.text_rec(list(crops))
        return [(text, float(score)) for text, score in results]


def upright(
    image: Bytes, center: tuple[float, float], width: float, height: float, angle: float
) -> Bytes:
    """The lettering turned to read left to right, at the height the reader wants."""
    scale = LETTER_HEIGHT / height
    turn = cv2.getRotationMatrix2D(center, angle, scale)
    size = (max(16, round(width * scale)), LETTER_HEIGHT)
    turn[0, 2] += size[0] / 2 - center[0]
    turn[1, 2] += size[1] / 2 - center[1]
    ground = (GROUND, GROUND, GROUND)
    turned = cv2.warpAffine(image, turn, size, flags=cv2.INTER_CUBIC, borderValue=ground)
    return turned.astype(np.uint8, copy=False)


def is_dash(mark: Bytes) -> bool:
    """Whether a mark is a straight bar, as in a dashed line, which would join names far apart.

    A letter such as `l` is one too, but the letters around it still have it between them.
    """
    spots = cv2.findNonZero(mark)
    _, (width, height), _ = cv2.minAreaRect(spots)
    long, short = max(width, height) + 1, min(width, height) + 1
    return long > DASH * short and len(spots) > 0.7 * long * short


def letters_in(rgb: Bytes) -> tuple[NDArray[np.intp], NDArray[np.bool_]]:
    """Which mark each pixel is in, and which marks could be letters."""
    ink = (brightest(rgb) < INK).astype(np.uint8)
    _, parts, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    wide, tall, area = (
        stats[:, i] for i in (cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT, cv2.CC_STAT_AREA)
    )
    size = np.maximum(wide, tall)
    square = (abs(wide - tall) <= 2) & (wide >= 9) & (area > 0.84 * wide * tall)
    letter = (size >= LEAST) & (size <= MOST) & ~square
    letter[0] = False
    for i in np.flatnonzero(letter & (size >= 10)):
        x, y, w, h, _ = stats[i].tolist()
        letter[i] = not is_dash((parts[y : y + h, x : x + w] == i).astype(np.uint8))
    return parts.astype(np.intp, copy=False), letter


def places(rgb: Bytes) -> list[Box]:
    """The boxes around groups of marks that could be letters."""
    parts, letter = letters_in(rgb)
    if not letter.any():
        return []
    letters = letter.astype(np.uint8)[parts]
    side = 2 * APART + 1
    brush = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (side, side))
    groups = cv2.connectedComponentsWithStats(cv2.dilate(letters, brush), connectivity=8)
    _, names, boxes, _ = groups
    # A mark is in the group that any of its pixels is in.
    corner = np.flatnonzero(letters)
    _, first = np.unique(parts.ravel()[corner], return_index=True)
    marks = np.bincount(names.ravel()[corner[first]].astype(np.intp), minlength=len(boxes))
    more = ROOM - APART
    return [
        (x - more, y - more, x + w + more, y + h + more)
        for (x, y, w, h, _), many in zip(boxes.tolist(), marks.tolist(), strict=True)
        if many >= FEWEST and (x, y, w, h) != (0, 0, *rgb.shape[1::-1])
    ]


class Place(NamedTuple):
    """The pixels of a place with lettering, and where its top left corner is on the map."""

    pixels: Bytes
    left: int
    top: int


class Packed(NamedTuple):
    place: Place
    x: int  # where its corner is on the sheet
    y: int


def packed(found: Sequence[Place]) -> list[list[Packed]]:
    """Places put on as few sheets as they roughly fit on, in rows from the tallest down."""
    sheets: list[list[Packed]] = []
    x = y = tall = SHEET
    for place in sorted(found, key=lambda each: -len(each.pixels)):
        height, width = place.pixels.shape[:2]
        if x + width > SHEET:
            x, y, tall = 0, y + tall, 0
        if y + height > SHEET:
            sheets.append([])
            x, y, tall = 0, 0, 0
        sheets[-1].append(Packed(place, x, y))
        x, tall = x + width, max(tall, height)
    return sheets


def fitting(box: Box) -> Iterator[Box]:
    """A place in pieces that each fit on a sheet, overlapping by enough to have a name whole."""
    left, top, right, bottom = box
    step = SHEET - AROUND
    for y in range(top, max(top + 1, bottom - AROUND), step):
        for x in range(left, max(left + 1, right - AROUND), step):
            yield x, y, min(right, x + SHEET), min(bottom, y + SHEET)


def read_piece(
    reader: Reader, piece: Bytes, corners: NDArray[np.float32], left: int, top: int
) -> Reading | None:
    (x, y), (width, height), angle = cv2.minAreaRect(corners)
    if width < height:
        width, height, angle = height, width, angle + 90
    if height < 8:
        return None
    angle = math.remainder(angle, 180)

    def read(flip: int) -> tuple[str, float]:
        crop = upright(piece, (x, y), width + 4, height + 2, angle + flip)
        return reader.read([crop])[0]

    text, score = read(0)
    best = 0
    # Steep lettering could be either way up: the right one is the one that reads better.
    # Whole words that read well aren't upside down, though numbers can be.
    if abs(angle) > STEEP and not (score > CLEAR and re.search("[A-Za-z]{4}", text)):
        other, sure = read(180)
        if sure > score:
            text, score, best = other, sure, 1
    return {
        "text": text,
        "score": round(score, 3),
        "x": round(x + left, 1),
        "y": round(y + top, 1),
        "width": round(width, 1),
        "height": round(height, 1),
        "angle": round(math.remainder(angle + 180 * best, 360), 2),
    }


def places_in(rgb: Bytes, left: int, top: int) -> Iterator[Place]:
    """The places that have their middle in the inner square of a picture."""
    for box in places(rgb):
        x, y = (box[0] + box[2]) / 2 - AROUND, (box[1] + box[3]) / 2 - AROUND
        if not (0 <= x < STEP and 0 <= y < STEP):
            continue
        for x0, y0, x1, y1 in fitting(box):
            x0, y0 = max(0, x0), max(0, y0)
            # Copied, so that the rest of the picture can go.
            yield Place(rgb[y0:y1, x0:x1].copy(), left + x0, top + y0)


def parted(
    corners: NDArray[np.float32], spots: Sequence[Packed]
) -> Iterator[tuple[Packed, NDArray[np.float32]]]:
    """A piece of lettering in each place that it's in, with its corners there.

    Names in places packed side by side can look like one line.
    """
    middle_x, middle_y = corners.mean(axis=0).tolist()
    hull = cv2.convexHull(corners)
    parts: list[tuple[Packed, NDArray[np.float32]]] = []
    whole: Packed | None = None
    for spot in spots:
        tall, wide = spot.place.pixels.shape[:2]
        if 0 <= middle_x - spot.x < wide and 0 <= middle_y - spot.y < tall:
            whole = spot
        # The letters keep off a place's sides, so what crosses them isn't part of a name.
        near = np.array(
            cv2.boxPoints(
                ((spot.x + wide / 2, spot.y + tall / 2), (wide - 2 * EDGE, tall - 2 * EDGE), 0)
            ),
            np.float32,
        )
        area, shared = cv2.intersectConvexConvex(hull, near)
        if shared is not None and area > LEAST_PART:
            parts.append((spot, shared.reshape(-1, 2).astype(np.float32, copy=False)))
    if len(parts) < 2 and whole:
        parts = [(whole, corners)]
    for spot, inside in parts:
        yield spot, inside - np.array((spot.x, spot.y), np.float32)


def read_sheet(reader: Reader, spots: Sequence[Packed]) -> Iterator[Reading]:
    # The last sheet is mostly empty. The reader enlarges sides shorter than `SHORTEST_SHEET`.
    used = max(spot.y + len(spot.place.pixels) for spot in spots)
    tall = max(SHORTEST_SHEET, -(-used // 32) * 32)
    sheet = np.full((tall, SHEET, 3), GROUND, np.uint8)
    for (pixels, _, _), x, y in spots:
        sheet[y : y + pixels.shape[0], x : x + pixels.shape[1]] = pixels
    for corners in reader.find(sheet):
        for (place, _, _), inside in parted(corners, spots):
            found = read_piece(reader, place.pixels, inside, place.left, place.top)
            if found:
                yield found


def rows_at(points: NDArray[np.float32], angle: float) -> NDArray[np.intp]:
    """How much ink is in each row of pixels, once lettering at an angle is level."""
    turn = math.radians(angle)
    across = points[:, 1] * math.cos(turn) - points[:, 0] * math.sin(turn)
    return np.bincount((across - across.min()).astype(np.intp))


def slant(points: NDArray[np.float32]) -> float:
    """The angle of lines of lettering: where their ink is in the fewest rows."""

    def sharpness(angle: float) -> float:
        rows = rows_at(points, angle)
        return float((rows * rows).sum())

    rough = max(range(-90, 90, 6), key=sharpness)
    return max(range(rough - 5, rough + 6), key=sharpness)


def runs(filled: NDArray[np.bool_], gap: int) -> list[tuple[int, int]]:
    """Where each filled stretch starts and stops, joined across gaps shorter than `gap`."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], filled.view(np.int8), [0])))).tolist()
    out: list[tuple[int, int]] = []
    for start, stop in zip(edges[::2], edges[1::2], strict=True):
        if out and start - out[-1][1] < gap:
            out[-1] = (out[-1][0], stop)
        else:
            out.append((start, stop))
    return out


class Line(NamedTuple):
    corners: NDArray[np.float32]
    inside: NDArray[np.bool_]  # which of the pixels are in it
    height: int


def lines_of(points: NDArray[np.float32]) -> Iterator[Line]:
    """The lines of lettering that the pixels of a group of letters are in."""
    angle = slant(points[:: max(1, len(points) // 1500)])
    turn = math.radians(angle)
    ahead = np.array((math.cos(turn), math.sin(turn)), np.float32)
    down = np.array((-ahead[1], ahead[0]), np.float32)
    along, across = points @ ahead, points @ down
    first = float(across.min())
    rows = np.bincount((across - first).astype(np.intp))
    for top, bottom in runs(rows > max(1, FAINT * rows.max()), 1):
        if not SHORT <= bottom - top <= TALL:
            continue
        rowed = (across >= first + top) & (across < first + bottom)
        start = float(along[rowed].min())
        for near, far in runs(
            np.bincount((along[rowed] - start).astype(np.intp)) > 0, bottom - top
        ):
            left, right = start + near, start + far
            inside = rowed & (along >= left) & (along < right)
            up, low = first + top - 3, first + bottom + 3
            box = ((left - 2, up), (right + 2, up), (right + 2, low), (left - 2, low))
            corners = np.array([ahead * x + down * y for x, y in box], np.float32)
            yield Line(corners, inside, bottom - top)


def lines_or_bend(points: NDArray[np.float32], marks: NDArray[np.int32]) -> Iterator[Line]:
    """The lines in a group of letters, or in each half of it if the name bends in the middle."""
    lines = list(lines_of(points))
    if lines:
        yield from lines
        return
    corners = cv2.boxPoints(cv2.minAreaRect(points))
    sides = corners[1] - corners[0], corners[2] - corners[1]
    along = points @ (sides[0] if np.linalg.norm(sides[0]) > np.linalg.norm(sides[1]) else sides[1])
    names, which = np.unique(marks, return_inverse=True)
    middles = np.bincount(which, along) / np.bincount(which)
    late = (middles > (along.min() + along.max()) / 2)[which]
    if len(names) >= 2 * FEWEST:
        for half in (np.flatnonzero(~late), np.flatnonzero(late)):
            for line in lines_of(points[half]):
                inside = np.zeros(len(points), np.bool_)
                inside[half[line.inside]] = True
                yield line._replace(inside=inside)


def like_lettering(points: NDArray[np.float32], marks: NDArray[np.int32], line: Line) -> bool:
    """Whether marks in a line are about as big, solid, and close together as letters are.

    Reading takes far more work than this, and most lines are the corners of buildings,
    or a street's receptors.
    """
    names, inks = np.unique(marks, return_counts=True)
    width = float(np.linalg.norm(line.corners[1] - line.corners[0]))
    if len(names) < FEWEST or width > WIDEST * line.height * len(names):
        return False
    sides = [cv2.minAreaRect(points[marks == name])[1] for name in names]
    long = np.median([max(side) + 1 for side in sides]) / line.height
    solid = np.median([ink / ((a + 1) * (b + 1)) for ink, (a, b) in zip(inks, sides, strict=True)])
    return bool(
        LETTER_LONG[0] < long < LETTER_LONG[1]
        and LETTER_SOLID[0] < solid < LETTER_SOLID[1]
        and len(points) > LETTER_INK * width * line.height
    )


def is_letter(points: NDArray[np.float32]) -> bool:
    """Whether a mark is as big and as solid as a letter, whichever way it's turned.

    Buildings' corners, stipple, and the solid diamonds of receptors aren't.
    """
    _, (width, height), _ = cv2.minAreaRect(points)
    solid = len(points) / ((width + 1) * (height + 1))
    return max(width, height) >= SHORT - 1 and MARK_SOLID[0] < solid < MARK_SOLID[1]


def missed(reader: Reader, place: Place, readings: Sequence[Reading]) -> Iterator[Reading]:
    """Read the lettering that was not found as such, mostly steep, from where its letters are."""
    seen = np.zeros(place.pixels.shape[:2], np.uint8)
    for each in readings:
        if each["score"] > LIKELY and len(each["text"].strip()) > 1:
            middle = (each["x"] - place.left, each["y"] - place.top)
            corners = cv2.boxPoints((middle, (each["width"], each["height"]), each["angle"]))
            cv2.fillConvexPoly(seen, corners.round().astype(np.int32), 1)
    parts, letter = letters_in(place.pixels)
    marked = letter[parts]
    if np.count_nonzero(marked & (seen == 0)) < UNSEEN:
        return
    ys, xs = np.nonzero(marked)
    points, marks = np.column_stack((xs, ys)).astype(np.float32), parts[ys, xs]
    order = np.argsort(marks, kind="stable")
    ys, xs, points, marks = ys[order], xs[order], points[order], marks[order]
    names, starts, counts = np.unique(marks, return_index=True, return_counts=True)
    kept = np.array([is_letter(points[i : i + n]) for i, n in zip(starts, counts, strict=True)])
    # Closer and closer together, so that names that cross or bend come apart into words.
    left = np.repeat(kept, counts)
    for close in CLOSE:
        ys, xs, points, marks = ys[left], xs[left], points[left], marks[left]
        unseen = seen[ys, xs] == 0
        if unseen.sum() < UNSEEN:
            return
        near = np.zeros(seen.shape, np.uint8)
        near[ys, xs] = 1
        brush = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * close + 1, 2 * close + 1))
        _, groups = cv2.connectedComponents(cv2.dilate(near, brush), connectivity=8)
        names = groups[ys, xs]
        left = np.ones(len(ys), np.bool_)
        for i in np.unique(names[unseen]).tolist():
            group = np.flatnonzero(names == i)
            if unseen[group].sum() < UNSEEN:
                left[group] = False
                continue
            for line in lines_or_bend(points[group], marks[group]):
                inside = group[line.inside]
                if unseen[inside].sum() < max(UNSEEN, UNSEEN_PART * len(inside)):
                    left[inside] = False
                    continue
                if not like_lettering(points[inside], marks[inside], line):
                    continue
                found = read_piece(reader, place.pixels, line.corners, place.left, place.top)
                if found and found["score"] > FOUND:
                    left[inside] = False
                    yield found


def run(inputs: Inputs, out: Path) -> None:
    raster = open_raster(inputs["map"])
    top = load_json(inputs["settings"], Settings)["top"] - AROUND
    reader = Reader()
    found: list[Place] = []
    side = STEP + 2 * AROUND
    if top + AROUND < raster.height:
        for left in range(-AROUND, raster.width - AROUND, STEP):
            if not raster.blank(left, top, side, side):
                found += places_in(raster.window(left, top, side, side), left, top)
    readings = [each for spots in packed(found) for each in read_sheet(reader, spots)]
    more = [each for place in found for each in missed(reader, place, readings)]
    (out / READINGS).write_text(json.dumps(readings + more, indent=0))

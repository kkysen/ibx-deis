"""Join the placed sheets into one map, a band at a time.

The map is put together at 1.3 feet a pixel and shrunk as it goes,
so neither the full-size map nor a second copy of the shrunk one is ever on disk.
"""

import math
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from ibx_deis.files import load_json
from ibx_deis.geometry import load_registration, page_size
from ibx_deis.raster import Bytes, write_raster
from ibx_deis.sheets.catalog import (
    Box,
    Catalog,
    LabelBox,
    load_catalog,
    read_color,
    sheet_name,
    sheets_of,
)
from ibx_deis.sheets.registration import Placement, Registration
from ibx_deis.step import Inputs

type Flags = NDArray[np.bool_]

BAND = 500  # rows of the shrunk map made at a time
PARTS = 16  # of the map's width, at the most, to shrink one by one
WORKERS = 2  # each sheet needs about 100 MB while it is placed


@dataclass(frozen=True)
class Picture:
    pixels: Bytes
    mask: Flags  # which of the pixels to draw
    left: int
    top: int
    over: bool = False  # whether it goes over every picture that doesn't

    def below(self, row: int) -> "Picture":
        """The part from a row down, in memory of its own so that the rest can be let go."""
        gone = row - self.top
        if gone < len(self.mask) // 4:
            return self  # not worth copying it for
        pixels, mask = self.pixels[gone:].copy(), self.mask[gone:].copy()
        return replace(self, pixels=pixels, mask=mask, top=row)


@dataclass(frozen=True)
class Patch:
    """What to draw on the map in one place, made only once its rows are reached."""

    box: Box
    make: Callable[[], list[Picture]]


@dataclass(frozen=True)
class Placed:
    """A sheet's place on the joined map before shrinking, and its claim to what it overlaps."""

    record: Placement
    box: Box
    rank: int

    @property
    def size(self) -> tuple[int, int]:
        left, top, right, bottom = self.box
        return right - left, bottom - top


def place(record: Placement, feet_per_pixel: float, behind: bool) -> Placed:
    x0, y0, x1, y1 = record["frame_px"]
    scale = record["ft_per_px"] / feet_per_pixel
    dx, dy = record["offset_mosaic_px"]
    box = (
        round(x0 * scale + dx),
        round(y0 * scale + dy),
        round(x1 * scale + dx),
        round(y1 * scale + dy),
    )
    # The sharper of two 11E sheets wins; 11C sheets are all alike.
    rank = -behind if record["appendix"] == "11C" else -round(record["ft_per_px"] * 10)
    return Placed(record, box, rank)


def edge_distance(box: Box, xs: NDArray[np.int32], ys: NDArray[np.int32]) -> NDArray[np.int16]:
    """Pixels to the box's nearest edge; -1 outside."""
    left, top, right, bottom = box
    dx = np.maximum(np.minimum(xs - left, right - 1 - xs), -1).astype(np.int16)
    dy = np.maximum(np.minimum(ys - top, bottom - 1 - ys), -1).astype(np.int16)
    return np.minimum(dx[None, :], dy[:, None])


def ownership(sheet: Placed, layer: Sequence[Placed]) -> Flags:
    """Pixels of this sheet that no other sheet of its layer has a better claim to.

    A higher rank wins the whole overlap; equal ranks meet in the middle.
    """
    left, top, right, bottom = sheet.box
    xs, ys = np.arange(left, right, dtype=np.int32), np.arange(top, bottom, dtype=np.int32)
    mine = edge_distance(sheet.box, xs, ys)
    own = np.ones(mine.shape, np.bool_)
    for other in layer:
        x0, y0, x1, y1 = other.box
        apart = x0 >= right or y0 >= bottom or x1 <= left or y1 <= top
        if other is sheet or apart or other.rank < sheet.rank:
            continue
        theirs = edge_distance(other.box, xs, ys)
        if other.rank > sheet.rank:
            own &= theirs < 0
        elif other.record["page"] < sheet.record["page"]:
            own &= theirs < mine
        else:
            own &= theirs <= mine
    return own


def scaled(image: Bytes, sheet: Placed, feet_per_pixel: float) -> Bytes:
    """A sheet at the joined map's scale."""
    enlarge = sheet.record["ft_per_px"] > feet_per_pixel
    how = cv2.INTER_CUBIC if enlarge else cv2.INTER_AREA
    return cv2.resize(image, sheet.size, interpolation=how).astype(np.uint8, copy=False)


def hatched(sheet: Bytes) -> Flags:
    """Areas of an 11C sheet hatched as ground-borne noise or vibration impact."""
    r, g, b = (sheet[..., c].astype(np.int16) for c in range(3))
    purple = ((r - g > 50) & (b - g > 50)).astype(np.uint8)
    orange = ((r - b > 90) & (r - g > 35) & (g - b > 40)).astype(np.uint8)
    # Hatch lines vanish under an opening; moderate impact dots (12 px across) do not.
    dots = cv2.morphologyEx(orange, cv2.MORPH_OPEN, np.ones((6, 6), np.uint8))
    dots = cv2.dilate(dots, np.ones((9, 9), np.uint8))
    stripes = np.where(dots > 0, 0, orange).astype(np.uint8)
    fill = sheet.min(axis=2) > 215
    green = (g - b > 60) & (g > r + 15)
    out = np.zeros(purple.shape, np.bool_)
    for lines, smallest, on_buildings in ((purple, 30, False), (stripes, 300, True)):
        area = cv2.morphologyEx(lines, cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8))
        area = cv2.morphologyEx(area, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        _, parts, stats, _ = cv2.connectedComponentsWithStats(area)
        for k, (x, y, w, h, size) in enumerate(stats[1:].tolist(), 1):
            if size < smallest or min(w, h) < 6:
                continue
            box = np.s_[y : y + h, x : x + w]
            here = parts[box] == k
            # Orange is also in the park stipple and dot rims: real hatching is on building fill.
            real = fill[box][here].mean() > 0.2 and green[box][here].mean() < 0.05
            if real or not on_buildings:
                out[box] |= here
    return cv2.dilate(out.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.bool_)


def cropped(pixels: Bytes, mask: Flags, box: Box, *, over: bool = False) -> list[Picture]:
    """A picture of only the part that's drawn, or nothing if none of it is."""
    x, y, width, height = cv2.boundingRect(mask.view(np.uint8))
    if not width:
        return []
    part = np.s_[y : y + height, x : x + width]
    return [Picture(pixels[part].copy(), mask[part].copy(), box[0] + x, box[1] + y, over)]


def draw_sheet(
    folder: Path, sheet: Placed, layer: Sequence[Placed], above: Sequence[Placed], feet: float
) -> list[Picture]:
    image = read_color(folder, sheet.record["frame_px"])
    pixels = scaled(image, sheet, feet)
    own = ownership(sheet, layer)
    left, top, _, _ = sheet.box
    for other in above:  # which hides all that's under it
        x0, y0, x1, y1 = other.box
        own[max(0, y0 - top) : max(0, y1 - top), max(0, x0 - left) : max(0, x1 - left)] = False
    out = cropped(pixels, own, sheet.box)
    # 11E leaves out the hatching of ground-borne impacts: it goes back on top, from 11C.
    if sheet.record["appendix"] == "11C" and (mask := hatched(image)).any():
        big = cv2.resize(mask.astype(np.uint8), sheet.size, interpolation=cv2.INTER_NEAREST)
        out += cropped(pixels, big > 0, sheet.box, over=True)
    return out


def draw_part(folder: Path, sheet: Placed, box: Box, feet: float) -> list[Picture]:
    left, top, _, _ = sheet.box
    x0, y0, x1, y1 = box
    whole = scaled(read_color(folder, sheet.record["frame_px"]), sheet, feet)
    part = whole[y0 - top : y1 - top, x0 - left : x1 - left].copy()
    if part.shape[:2] != (y1 - y0, x1 - x0):
        raise ValueError(f"page {sheet.record['page']} doesn't cover {box}")
    return [Picture(part, np.ones(part.shape[:2], np.bool_), x0, y0, over=True)]


def patches(inputs: Inputs, catalog: Catalog, record: Registration) -> list[Patch]:
    """Everything on the map, in the order it is drawn."""
    feet = record["mosaic_ft_per_px"]
    behind = {sheet.name for sheet in sheets_of(catalog) if sheet.behind}
    layers: dict[str, list[Placed]] = {"11C": [], "11E": []}
    for each in record["sheets"]:
        name = sheet_name(each["appendix"], each["page"])
        layers[each["appendix"]].append(place(each, feet, name in behind))

    def folder(sheet: Placed) -> Path:
        name = sheet_name(sheet.record["appendix"], sheet.record["page"])
        return inputs[f"sheet-{name}"]

    def label(each: LabelBox) -> Patch:
        sheet = next(s for s in layers["11C"] if s.record["page"] == each["page"])
        return Patch(each["box"], partial(draw_part, folder(sheet), sheet, each["box"], feet))

    return [
        *(
            Patch(sheet.box, partial(draw_sheet, folder(sheet), sheet, layer, above, feet))
            for layer, above in ((layers["11C"], layers["11E"]), (layers["11E"], layers["11E"][:0]))
            for sheet in layer
        ),
        *(label(each) for each in catalog["label_box"]),
    ]


def paint(rows: Bytes, start: int, picture: Picture) -> None:
    """Draw the part of a picture that falls in these rows, the first of which is `start`."""
    height, width = picture.mask.shape
    left, top = picture.left, picture.top
    y0, y1 = max(top, start), min(top + height, start + len(rows))
    if y0 >= y1:
        return
    part = np.s_[y0 - top : y1 - top]
    target = rows[y0 - start : y1 - start, left : left + width]
    np.copyto(target, picture.pixels[part], where=picture.mask[part][..., None])


def bands(
    todo: Sequence[Patch], size: tuple[int, int], out_size: tuple[int, int]
) -> Iterator[Bytes]:
    """The shrunk map from top to bottom, keeping only the pictures that a band still needs."""
    (width, height), (out_width, out_height) = size, out_size
    # Columns that line up exactly at both scales, so that parts of a band can be shrunk alone.
    parts = math.gcd(width, out_width)
    parts = max(1, math.gcd(parts, PARTS))
    wide, out_wide = width // parts, out_width // parts
    made: dict[int, list[Picture]] = {}
    with ThreadPoolExecutor(WORKERS) as pool:
        for start in range(0, out_height, BAND):
            count = min(BAND, out_height - start)
            top = round(start * height / out_height)
            bottom = round((start + count) * height / out_height)
            here = [k for k, p in enumerate(todo) if p.box[1] < bottom and p.box[3] > top]
            made = {k: [each.below(top) for each in made[k]] for k in made if k in here}
            new = [k for k in here if k not in made]
            working = [pool.submit(todo[k].make) for k in new]
            made |= {k: work.result() for k, work in zip(new, working, strict=True)}
            rows = np.full((bottom - top, width, 3), 255, np.uint8)
            pictures = [picture for k in here for picture in made[k]]
            for picture in sorted(pictures, key=lambda picture: picture.over):
                paint(rows, top, picture)
            shrunk = np.full((count, out_width, 3), 255, np.uint8)

            def shrink(part: int, rows: Bytes = rows, shrunk: Bytes = shrunk) -> None:
                there = shrunk[:, part * out_wide : (part + 1) * out_wide]
                size = there.shape[1], there.shape[0]
                from_ = rows[:, part * wide : (part + 1) * wide]
                cv2.resize(from_, size, dst=there, interpolation=cv2.INTER_AREA)

            # Most of the map is blank, as the line crosses it at a slant.
            drawn = {
                part
                for picture in pictures
                for part in range(
                    picture.left // wide, (picture.left + picture.mask.shape[1] - 1) // wide + 1
                )
            }
            list(pool.map(shrink, sorted(drawn)))
            yield shrunk


def run(inputs: Inputs, out: Path) -> None:
    catalog = load_catalog(inputs["catalog"])
    record = load_json(inputs["registration"] / "map-registration.json", Registration)
    width, height = record["mosaic_size_px"]
    out_width, out_height = page_size(load_registration(inputs["registration"]))
    made = bands(patches(inputs, catalog, record), (width, height), (out_width, out_height))
    write_raster(out, out_height, out_width, made)

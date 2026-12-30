"""Join the placed sheets into one map, a band at a time.

The map is put together at 1.3 feet a pixel and shrunk as it goes,
so neither the full-size map nor a second copy of the shrunk one is ever on disk.
"""

from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from ibx_deis.cache import Inputs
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

type Flags = NDArray[np.bool_]
type Picture = tuple[Bytes, Flags]  # pixels, and which of them to draw

BAND = 500  # rows of the shrunk map made at a time
WORKERS = 4  # each sheet needs about 200 MB while it is placed


@dataclass(frozen=True)
class Patch:
    """Something to draw on the map, made only once its rows are reached."""

    box: Box
    make: Callable[[], Picture]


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


def scaled(folder: Path, sheet: Placed, feet_per_pixel: float) -> Bytes:
    """A sheet at the joined map's scale."""
    enlarge = sheet.record["ft_per_px"] > feet_per_pixel
    how = cv2.INTER_CUBIC if enlarge else cv2.INTER_AREA
    image = read_color(folder, sheet.record["frame_px"])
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


def draw_sheet(folder: Path, sheet: Placed, layer: Sequence[Placed], feet: float) -> Picture:
    return scaled(folder, sheet, feet), ownership(sheet, layer)


def draw_hatching(folder: Path, sheet: Placed, feet: float) -> Picture:
    mask = hatched(read_color(folder, sheet.record["frame_px"])).astype(np.uint8)
    if not mask.any():
        return np.zeros((0, 0, 3), np.uint8), np.zeros((0, 0), np.bool_)
    big = cv2.resize(mask, sheet.size, interpolation=cv2.INTER_NEAREST)
    return scaled(folder, sheet, feet), big.astype(np.bool_)


def draw_part(folder: Path, sheet: Placed, box: Box, feet: float) -> Picture:
    left, top, _, _ = sheet.box
    x0, y0, x1, y1 = box
    part = scaled(folder, sheet, feet)[y0 - top : y1 - top, x0 - left : x1 - left].copy()
    if part.shape[:2] != (y1 - y0, x1 - x0):
        raise ValueError(f"page {sheet.record['page']} doesn't cover {box}")
    return part, np.ones(part.shape[:2], np.bool_)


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
            Patch(sheet.box, partial(draw_sheet, folder(sheet), sheet, layer, feet))
            for layer in layers.values()
            for sheet in layer
        ),
        # 11E leaves out the hatching of ground-borne impacts: put it back on top, from 11C.
        *(
            Patch(sheet.box, partial(draw_hatching, folder(sheet), sheet, feet))
            for sheet in layers["11C"]
        ),
        *(label(each) for each in catalog["label_box"]),
    ]


def paint(rows: Bytes, top: int, box: Box, picture: Picture) -> None:
    """Draw the part of a picture that falls in these rows, which start at `top`."""
    pixels, mask = picture
    if not mask.size:
        return
    left, first, right, last = box
    y0, y1 = max(first, top), min(last, top + len(rows))
    part = np.s_[y0 - first : y1 - first]
    target = rows[y0 - top : y1 - top, left:right]
    np.copyto(target, pixels[part], where=mask[part][..., None])


def bands(
    todo: Sequence[Patch], size: tuple[int, int], out_size: tuple[int, int]
) -> Iterator[Bytes]:
    """The shrunk map from top to bottom, keeping only the pictures that a band still needs."""
    (width, height), (out_width, out_height) = size, out_size
    made: dict[int, Picture] = {}
    with ThreadPoolExecutor(WORKERS) as pool:
        for start in range(0, out_height, BAND):
            count = min(BAND, out_height - start)
            top = round(start * height / out_height)
            bottom = round((start + count) * height / out_height)
            here = [k for k, p in enumerate(todo) if p.box[1] < bottom and p.box[3] > top]
            made = {k: picture for k, picture in made.items() if k in here}
            new = [k for k in here if k not in made]
            working = [pool.submit(todo[k].make) for k in new]
            made |= {k: work.result() for k, work in zip(new, working, strict=True)}
            rows = np.full((bottom - top, width, 3), 255, np.uint8)
            for k in here:
                paint(rows, top, todo[k].box, made[k])
            shrunk = cv2.resize(rows, (out_width, count), interpolation=cv2.INTER_AREA)
            yield shrunk.astype(np.uint8, copy=False)


def run(inputs: Inputs, out: Path) -> None:
    catalog = load_catalog(inputs["catalog"])
    record = load_json(inputs["registration"] / "map-registration.json", Registration)
    width, height = record["mosaic_size_px"]
    out_width, out_height = page_size(load_registration(inputs["registration"]))
    made = bands(patches(inputs, catalog, record), (width, height), (out_width, out_height))
    write_raster(out, out_height, out_width, made)

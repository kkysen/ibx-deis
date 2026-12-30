"""The joined map as unpacked pixels on disk, read in windows since it is too big for memory.

It's kept in squares, and only those with something on them, as the line crosses it at a slant.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from ibx_deis.files import load_json

type Bytes = NDArray[np.uint8]

PIXELS = "map.rgb"
PLACES = "map-squares.npy"
SHAPE = "map-shape.json"
SQUARE = 256  # pixels: the side of the squares
BLANK = -1
WHITE = 255


def darkest(rgb: Bytes) -> Bytes:
    """The least of each pixel's channels, many times faster than `rgb.min(axis=2)`."""
    return np.minimum(np.minimum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])


def brightest(rgb: Bytes) -> Bytes:
    return np.maximum(np.maximum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])


def corners(start: int, length: int, side: int) -> range:
    """Where the squares start that some of a side is in."""
    start, stop = max(0, start), min(side, start + length)
    return range(start - start % SQUARE, stop, SQUARE) if start < stop else range(0)


@dataclass(frozen=True)
class Raster:
    path: Path
    height: int
    width: int
    places: NDArray[np.int32]  # which one of those in the file each square is, or that it's blank

    def squares(
        self, left: int, top: int, width: int, height: int
    ) -> Iterator[tuple[int, int, int]]:
        """The left and top of the squares in a window that aren't blank, and which each is."""
        for y in corners(top, height, self.height):
            for x in corners(left, width, self.width):
                place = int(self.places[y // SQUARE, x // SQUARE])
                if place != BLANK:
                    yield x, y, place

    def blank(self, left: int, top: int, width: int, height: int) -> bool:
        """Whether a window is sure to be white, without reading it."""
        return next(self.squares(left, top, width, height), None) is None

    def window(self, left: int, top: int, width: int, height: int) -> Bytes:
        """The pixels of a window, white wherever it's beyond the map's edges."""
        out = np.full((height, width, 3), WHITE, np.uint8)
        found = list(self.squares(left, top, width, height))
        if not found:
            return out
        # The file is mapped anew each time, so that its pages are let go.
        view = np.memmap(self.path, np.uint8, "r").reshape(-1, SQUARE, SQUARE, 3)
        for x, y, place in found:
            x0, x1 = max(x, left), min(x + SQUARE, left + width)
            y0, y1 = max(y, top), min(y + SQUARE, top + height)
            part = view[place, y0 - y : y1 - y, x0 - x : x1 - x]
            out[y0 - top : y1 - top, x0 - left : x1 - left] = part
        return out


def open_raster(folder: Path) -> Raster:
    height, width = load_json(folder / SHAPE, tuple[int, int])
    places = np.load(folder / PLACES).astype(np.int32)
    return Raster(folder / PIXELS, height, width, places)


def whole_rows(bands: Iterable[Bytes]) -> Iterator[Bytes]:
    """The same rows, in bands as tall as a square."""
    left: Bytes | None = None
    for band in bands:
        rows = band if left is None else np.concatenate((left, band))
        whole = len(rows) - len(rows) % SQUARE
        for top in range(0, whole, SQUARE):
            yield rows[top : top + SQUARE]
        left = rows[whole:].copy()
    if left is not None and len(left):
        yield left


def write_raster(folder: Path, height: int, width: int, bands: Iterable[Bytes]) -> None:
    """Write bands of rows one after another, holding only one at a time."""
    written = count = 0
    places = np.full((-(-height // SQUARE), -(-width // SQUARE)), BLANK, np.int32)
    with (folder / PIXELS).open("wb") as out:
        for band in whole_rows(bands):
            for left in range(0, width, SQUARE):
                part = band[:, left : left + SQUARE]
                if part.min() == WHITE:
                    continue
                square = np.full((SQUARE, SQUARE, 3), WHITE, np.uint8)
                square[: part.shape[0], : part.shape[1]] = part
                out.write(square.data)
                places[written // SQUARE, left // SQUARE] = count
                count += 1
            written += len(band)
    if written != height:
        raise ValueError(f"{written} rows written, not {height}")
    np.save(folder / PLACES, places)
    (folder / SHAPE).write_text(f"[{height}, {width}]")

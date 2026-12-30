"""The joined map as unpacked pixels on disk, read in windows since it is too big for memory."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from ibx_deis.files import load_json

type Bytes = NDArray[np.uint8]

PIXELS = "map.rgb"
SHAPE = "map-shape.json"


def darkest(rgb: Bytes) -> Bytes:
    """The least of each pixel's channels, many times faster than `rgb.min(axis=2)`."""
    return np.minimum(np.minimum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])


def brightest(rgb: Bytes) -> Bytes:
    return np.maximum(np.maximum(rgb[..., 0], rgb[..., 1]), rgb[..., 2])


@dataclass(frozen=True)
class Raster:
    path: Path
    height: int
    width: int

    def window(self, left: int, top: int, width: int, height: int) -> Bytes:
        """The pixels of a window, white wherever it's beyond the map's edges."""
        out = np.full((height, width, 3), 255, np.uint8)
        x0, y0 = max(0, left), max(0, top)
        x1, y1 = min(self.width, left + width), min(self.height, top + height)
        if x0 < x1 and y0 < y1:
            # The file is mapped anew each time, so that its pages are let go.
            view = np.memmap(self.path, np.uint8, "r", shape=(self.height, self.width, 3))
            out[y0 - top : y1 - top, x0 - left : x1 - left] = view[y0:y1, x0:x1]
        return out


def open_raster(folder: Path) -> Raster:
    height, width = load_json(folder / SHAPE, tuple[int, int])
    return Raster(folder / PIXELS, height, width)


def write_raster(folder: Path, height: int, width: int, bands: Iterable[Bytes]) -> None:
    """Write bands of rows one after another, holding only one at a time."""
    written = 0
    with (folder / PIXELS).open("wb") as out:
        for band in bands:
            out.write(np.ascontiguousarray(band).data)
            written += len(band)
    if written != height:
        raise ValueError(f"{written} rows written, not {height}")
    (folder / SHAPE).write_text(f"[{height}, {width}]")

"""Read the names in one row of overlapping tiles of the map."""

import json
import math
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import TypedDict

import cv2
import numpy as np
from numpy.typing import NDArray
from rapidocr_onnxruntime import RapidOCR

from ibx_deis.cache import Inputs
from ibx_deis.files import load_json
from ibx_deis.labels.readings import READINGS, Reading
from ibx_deis.raster import Bytes, open_raster

TILE = 1100
STEP = 750
EDGE = 6  # lettering this near a tile's edge may be cut off; the next tile has all of it
LETTER_HEIGHT = 48  # what the reader was trained on
THREADS = 4


class Settings(TypedDict):
    top: int


class Reader:
    """The two halves of RapidOCR that are needed, which its own types leave out."""

    def __init__(self) -> None:
        self.engine = RapidOCR(intra_op_num_threads=THREADS)

    def find(self, tile: Bytes) -> list[NDArray[np.float32]]:
        """The four corners of each piece of lettering."""
        boxes, _ = self.engine.text_det(tile)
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
    ground = (204, 204, 204)
    turned = cv2.warpAffine(image, turn, size, flags=cv2.INTER_CUBIC, borderValue=ground)
    return turned.astype(np.uint8, copy=False)


def read_tile(reader: Reader, tile: Bytes, left: int, top: int) -> Iterator[Reading]:
    for corners in reader.find(tile):
        if (corners.min() < EDGE and (left or top)) or corners.max() > TILE - EDGE:
            continue
        (x, y), (width, height), angle = cv2.minAreaRect(corners)
        if width < height:
            width, height, angle = height, width, angle + 90
        if height < 8:
            continue
        # It could be either way up: the right one is the one that reads better.
        crops = [upright(tile, (x, y), width + 4, height + 2, angle + flip) for flip in (0, 180)]
        results = reader.read(crops)
        best = max((0, 1), key=[score for _, score in results].__getitem__)
        text, score = results[best]
        yield {
            "text": text,
            "score": round(score, 3),
            "x": round(x + left, 1),
            "y": round(y + top, 1),
            "width": round(width, 1),
            "height": round(height, 1),
            "angle": round(math.remainder(angle + 180 * best, 360), 2),
        }


def run(inputs: Inputs, out: Path) -> None:
    raster = open_raster(inputs["map"])
    top = load_json(inputs["settings"], Settings)["top"]
    reader = Reader()
    found: list[Reading] = []
    if top < raster.height:
        for left in range(0, raster.width, STEP):
            tile = raster.window(left, top, TILE, TILE)
            seen = tile[: raster.height - top : 20, : raster.width - left : 20]
            if (seen < 250).mean() >= 0.02:
                found += read_tile(reader, tile, left, top)
    (out / READINGS).write_text(json.dumps(found, indent=0))

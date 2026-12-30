"""Find the points of one sheet that can be recognized on another."""

from pathlib import Path
from typing import NamedTuple, TypedDict

import cv2
import numpy as np
from numpy.typing import NDArray

from ibx_deis.files import load_json
from ibx_deis.raster import Bytes
from ibx_deis.sheets.catalog import Box, read_color
from ibx_deis.step import Inputs

SHRINK = 2  # pixels of a sheet to one of the picture that's searched, which takes a quarter as much


class Settings(TypedDict):
    frame: Box


class Features(NamedTuple):
    points: NDArray[np.float64]  # in pixels of the whole sheet, from its corner
    descriptors: NDArray[np.float32]


def find(color: Bytes, left: int, top: int) -> Features:
    gray = cv2.cvtColor(color, cv2.COLOR_RGB2GRAY)
    # The park stipple repeats and has the same print size at every map scale: skip it.
    green, blue = (color[..., i].astype(np.int16) for i in (1, 2))
    park = cv2.dilate(((green - blue) > 60).astype(np.uint8), np.ones((9, 9), np.uint8))
    finder = cv2.SIFT.create(nfeatures=15000, contrastThreshold=0.02)
    size = (gray.shape[1] // SHRINK, gray.shape[0] // SHRINK)
    small = cv2.resize(gray, size, interpolation=cv2.INTER_AREA)
    clear = cv2.resize((1 - park).astype(np.uint8), size, interpolation=cv2.INTER_NEAREST)
    keys, found = finder.detectAndCompute(small, clear)
    scale = np.array(gray.shape[::-1], np.float64) / size
    root = np.sqrt(found / found.sum(axis=1, keepdims=True)).astype(np.float32)
    # A keypoint coordinate refers to a pixel's center; the joined map uses pixel edges.
    points = np.array([key.pt for key in keys], np.float64)
    corner = np.array([left, top], np.float64)
    return Features((points + 0.5) * scale + corner, root)


def load_features(folder: Path) -> Features:
    """What was found, where most of it only takes memory while it's being read."""
    descriptors = np.load(folder / "descriptors.npy", mmap_mode="r")
    return Features(np.load(folder / "points.npy"), np.asarray(descriptors))


def run(inputs: Inputs, out: Path) -> None:
    frame = load_json(inputs["settings"], Settings)["frame"]
    found = find(read_color(inputs["sheet"], frame), frame[0], frame[1])
    np.save(out / "points.npy", found.points)
    np.save(out / "descriptors.npy", found.descriptors)

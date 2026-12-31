"""Streets behind the whole-line view, from the same OpenStreetMap extract as the tracks."""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from ibx_deis.existing.rail import load
from ibx_deis.geometry import load_affine, load_registration, page_size
from ibx_deis.step import Inputs

# The page's `site/overview.ts` has the margin and the paper's color too.
MARGIN = 5000  # map pixels on every side
SCALE = 25  # map pixels per backdrop pixel
PAPER = "#e9eef3"


def run(inputs: Inputs, out: Path) -> None:
    width, height = page_size(load_registration(inputs["registration"]))
    size = np.array((width, height)) + 2 * MARGIN
    w, h = np.rint(size / SCALE).astype(int)
    streets = [way["xy"] for way in load(inputs["osm"]) if way["kind"] == "street"]
    pixels = load_affine(inputs["affine"]).to_pixels(np.vstack(streets))
    points = (pixels + MARGIN) * (w, h) / size
    # Keep four fractional bits so that the diagonals stay smooth.
    ends = np.cumsum([len(street) for street in streets])
    lines = np.split(np.rint(points * 16).astype(np.int32), ends[:-1])
    ink = np.zeros((h, w), dtype=np.uint8)
    cv2.polylines(ink, lines, False, 255, 1, cv2.LINE_AA, 4)

    # Fade to paper before the edge of the extract or the image, whichever comes first.
    for axis, rows in enumerate((ink, ink.T)):
        length = rows.shape[1]
        start = max(0, points[:, axis].min())
        end = min(length - 1, points[:, axis].max())
        x = np.arange(length)
        opacity = np.clip(np.minimum(x - start, end - x) / 120, 0, 1)
        np.multiply(rows, opacity, out=rows, casting="unsafe")
    tones = Image.fromarray(ink).point([round(i / 85) * 85 for i in range(256)])
    image = ImageOps.colorize(tones, PAPER, "white")
    image.save(out / "context.webp", lossless=True)

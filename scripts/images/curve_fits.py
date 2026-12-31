"""The curves that the images label, fitted with the map's own code.

Their ends are the ones in `data/curves.toml`.
Unlike the map, a track's line isn't moved to the middle of its ink (`curves.centered`),
so radii traced from one track of Appendix 11E's sharper pictures differ by a few percent.
"""

import io
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache

import cv2
import numpy as np
import pymupdf
from PIL import Image

from ibx_deis.drawings import curves
from ibx_deis.drawings.circle import fit_circle
from ibx_deis.geometry import Floats
from ibx_deis.raster import Bytes
from ibx_deis.sheets.catalog import load_catalog
from scripts.images.common import DATA, document_path

# A sheet is named by a letter for its appendix and its page, such as `c5`.
APPENDICES = {"c": "11C", "e": "11E"}
# Each curve's place in `data/curves.toml`: its sheet, which of the sheet's curves it is,
# and which of that curve's lines.
CURVES: dict[str, tuple[str, int, int]] = {
    "loop": ("c5", 0, 0),
    "main-63-out": ("e5", 0, 0),
    "lead-shop": ("e5", 1, 0),
    "lead-65": ("e5", 2, 0),
    "main-65-in": ("e5", 3, 0),
    "main-65-out": ("e5", 3, 1),
    "8th": ("c6", 0, 0),
    "linden": ("c12", 0, 0),
    "new-lots": ("c13", 0, 0),
    "wilson-s": ("e38", 0, 0),
    "roosevelt": ("c22", 0, 0),
}


def sheet_of(name: str) -> tuple[str, int]:
    """A sheet's appendix and page."""
    return APPENDICES[name[0]], int(name[1:])


@cache
def picture_bytes(sheet: str) -> bytes:
    """A sheet's picture, as the PDF holds it. Every page used here is one picture."""
    appendix, page = sheet_of(sheet)
    document = load_catalog(DATA / "sheets.toml")["appendix"][appendix]["document"]
    with pymupdf.open(document_path(document)) as pdf:
        [picture] = pdf[page - 1].get_images()
        image: bytes = pdf.extract_image(picture[0])["image"]
    return image


def picture(sheet: str) -> Image.Image:
    return Image.open(io.BytesIO(picture_bytes(sheet))).convert("RGB")


def pixels(sheet: str) -> Bytes:
    """A sheet's picture, as blue, green, and red."""
    image = cv2.imdecode(np.frombuffer(picture_bytes(sheet), np.uint8), cv2.IMREAD_COLOR_BGR)
    if image is None:
        raise ValueError(f"sheet {sheet} isn't an image")
    return image.astype(np.uint8, copy=False)


def feet_per_pixel(sheet: str) -> float:
    """By the sheet's scale bar, end mark included."""
    appendix, page = sheet_of(sheet)
    [found] = (
        each
        for each in load_catalog(DATA / "sheets.toml")["sheet"]
        if (each["appendix"], each["page"]) == (appendix, page)
    )
    feet, length = found["scale_bar"]
    return feet / length


@dataclass(frozen=True)
class Fit:
    sheet: str
    feet_per_pixel: float
    radius_ft: float
    angle_deg: float
    center: Floats  # pixels of the sheet's picture
    arc: Floats  # the traced points that the circle was fitted to, in pixels


def listed_on(sheet: str, listed: Sequence[curves.Listed]) -> list[curves.Listed]:
    appendix, page = sheet_of(sheet)
    return [each for each in listed if (each["appendix"], each["page"]) == (appendix, page)]


def measure(along: Floats, sheet: str, scale: float) -> Fit:
    """A circle fitted to a traced line, which is in pixels."""
    feet = along * scale
    circle = fit_circle(feet)
    length = float(np.linalg.norm(np.diff(feet, axis=0), axis=1).sum())
    return Fit(
        sheet=sheet,
        feet_per_pixel=scale,
        radius_ft=circle.radius,
        angle_deg=float(np.degrees(length / circle.radius)),
        center=circle.middle / scale,
        arc=along,
    )


def fit_sheet(sheet: str, names: Sequence[str]) -> dict[str, Fit]:
    """The named curves on one sheet."""
    listed = listed_on(sheet, curves.load_catalog(DATA / "curves.toml"))
    appendix = APPENDICES[sheet[0]]
    scale = feet_per_pixel(sheet)
    mask = curves.red_mask(pixels(sheet), appendix)
    unit = curves.UNIT[appendix]
    longest = max(each.get("longest_break", curves.BREAK) for each in listed)
    paths: dict[str, list[Floats]] = {}
    fits: dict[str, Fit] = {}
    for name in names:
        _, curve, index = CURVES[name]
        line = listed[curve]["lines"][index]
        track = line["track"]
        if track not in paths:
            if track == "track":
                paths[track] = curves.trace(curves.solid_lines(mask, unit), unit)
            else:
                paths |= curves.pair_lines(mask, scale, longest)
        ends = np.array(line["from"]), np.array(line["to"])
        fits[name] = measure(curves.between(paths[track], *ends, scale), sheet, scale)
    return fits


def fit_curves(names: Sequence[str]) -> dict[str, Fit]:
    """The named curves, one sheet at a time."""
    fits: dict[str, Fit] = {}
    for sheet in dict.fromkeys(CURVES[name][0] for name in names):
        fits |= fit_sheet(sheet, [name for name in names if CURVES[name][0] == sheet])
    return fits

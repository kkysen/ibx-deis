"""The sheets that the joined map is made of, as `data/sheets.toml` lists them."""

from dataclasses import dataclass
from pathlib import Path
from typing import NotRequired, TypedDict

import cv2
import numpy as np

from ibx_deis.files import load_toml
from ibx_deis.raster import Bytes
from ibx_deis.step import Setting

type Box = tuple[int, int, int, int]  # left, top, right, bottom

IMAGE = "sheet.jpg"


class Appendix(TypedDict):
    document: str
    frame: Box
    tick: int


class Listed(TypedDict):
    appendix: str
    page: int
    scale_bar: tuple[int, int]
    overlaps_11C: NotRequired[tuple[int, int]]
    behind: NotRequired[bool]
    swapped_bytes: NotRequired[tuple[int, int, int]]
    note: NotRequired[str]


class LabelBox(TypedDict):
    page: int
    box: Box


class Boxed(TypedDict):
    box: Box


class Catalog(TypedDict):
    feet_per_pixel: float
    appendix: dict[str, Appendix]
    sheet: list[Listed]
    label_box: list[LabelBox]
    dotted_tracks: list[Boxed]
    leftover_lettering: list[Boxed]


@dataclass(frozen=True)
class Sheet:
    appendix: str
    page: int
    frame: Box
    feet_per_pixel: float  # by its scale bar
    overlaps_11c: tuple[int, int]
    behind: bool  # under the other sheets of its appendix
    note: str

    @property
    def name(self) -> str:
        return sheet_name(self.appendix, self.page)


def sheet_name(appendix: str, page: int) -> str:
    return f"{appendix}-{page:02d}"


def dotted_boxes(data: Path) -> list[Setting]:
    """Where the DEIS draws one dotted line for all the tracks, as a step's setting."""
    return [list(each["box"]) for each in load_catalog(data / "sheets.toml")["dotted_tracks"]]


def load_catalog(path: Path) -> Catalog:
    return load_toml(path, Catalog)


def sheets_of(catalog: Catalog) -> list[Sheet]:
    out: list[Sheet] = []
    for listed in catalog["sheet"]:
        appendix = catalog["appendix"][listed["appendix"]]
        feet, pixels = listed["scale_bar"]
        out.append(
            Sheet(
                appendix=listed["appendix"],
                page=listed["page"],
                frame=appendix["frame"],
                feet_per_pixel=feet / (pixels - appendix["tick"]),
                overlaps_11c=listed.get("overlaps_11C", (0, 0)),
                behind=listed.get("behind", False),
                note=listed.get("note", ""),
            )
        )
    return out


def read_color(folder: Path, frame: Box) -> Bytes:
    """The inside of a sheet's frame."""
    image = cv2.imread(str(folder / IMAGE), cv2.IMREAD_COLOR_RGB)
    if image is None:
        raise ValueError(f"{folder / IMAGE} isn't an image")
    left, top, right, bottom = frame
    return image[top:bottom, left:right].astype(np.uint8, copy=False)

"""Take pages' pictures out of a PDF. Every page used here is one picture."""

from pathlib import Path
from typing import TypedDict

import cv2
import numpy as np
import pymupdf

from ibx_deis.cache import Inputs
from ibx_deis.files import load_json
from ibx_deis.raster import Bytes


class Settings(TypedDict):
    pages: list[int]


def run(inputs: Inputs, out: Path) -> None:
    with pymupdf.open(inputs["document"] / "document.pdf") as document:
        for page in load_json(inputs["settings"], Settings)["pages"]:
            [picture] = document[page - 1].get_images()
            found = document.extract_image(picture[0])
            (out / f"{page}.{found['ext']}").write_bytes(found["image"])


def load(folder: Path, page: int) -> Bytes:
    """A page's picture, as blue, green, and red."""
    [path] = folder.glob(f"{page}.*")
    image = cv2.imread(str(path), cv2.IMREAD_COLOR_BGR)
    if image is None:
        raise ValueError(f"{path} isn't an image")
    return image.astype(np.uint8, copy=False)

"""Take the picture of one sheet out of its PDF, just as it is stored there."""

from pathlib import Path
from typing import TypedDict

import pymupdf

from ibx_deis.cache import Inputs
from ibx_deis.files import load_json
from ibx_deis.sheets.catalog import IMAGE


class Settings(TypedDict):
    page: int
    swapped_bytes: tuple[int, int, int] | None


def swap(data: bytes, start: int, middle: int, end: int) -> bytes:
    """Exchange two neighboring blocks of bytes, which meet at `middle`."""
    return data[:start] + data[middle:end] + data[start:middle] + data[end:]


def run(inputs: Inputs, out: Path) -> None:
    settings = load_json(inputs["settings"], Settings)
    with pymupdf.open(inputs["document"] / "document.pdf") as document:
        xref = document[settings["page"] - 1].get_images()[0][0]
        data = document.xref_stream_raw(xref)
    if data is None:
        raise ValueError(f"page {settings['page']} has no picture")
    if settings["swapped_bytes"]:
        data = swap(data, *settings["swapped_bytes"])
    (out / IMAGE).write_bytes(data)

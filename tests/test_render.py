"""A drawing made in strips is the same as one made whole."""

import zlib
from pathlib import Path

import numpy as np
from PIL import Image

from ibx_deis.render import Drawing, draw, joined_checksum

SHAPES = '<path fill="#f00" d="M10 10h50v1500h-50z"/><path fill="#00f" d="M0 990h80v20h-80z"/>'
SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 2400" width="8" height="240">'
    f"{SHAPES}</svg>"
)


def test_strips_join(tmp_path: Path) -> None:
    drawing = Drawing(SVG, 80, 2400, [])
    path = tmp_path / "map.png"
    draw(drawing, path, 1)
    with Image.open(path) as image:
        made = np.asarray(image.convert("RGB"))
    assert made.shape == (2400, 80, 3)
    assert np.array_equal(made, drawing.strip(0, 2400, 1))


def test_checksums_join() -> None:
    first, second = bytes(range(256)) * 40, b"\xff" * 70_001
    joined = joined_checksum(zlib.adler32(first), zlib.adler32(second), len(second))
    assert joined == zlib.adler32(first + second)

"""A picture made in squares is the same as one drawn whole."""

from pathlib import Path

import numpy as np
from PIL import Image

from ibx_deis.render import (
    Entries,
    Squares,
    draw,
    nearest_in,
    palette_of,
    rows,
    squeezed,
    write_png,
)

SHAPES = '<path fill="#f00" d="M10 10h50v150h-50z"/><path fill="#00f" d="M0 90h80v20h-80z"/>'


def drawing(left: int, top: int, width: int, height: int) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg"'
        f' viewBox="{left} {top} {width} {height}" width="{width}" height="{height}">'
        f"{SHAPES}</svg>"
    )


def test_squares_join(tmp_path: Path) -> None:
    whole = draw(drawing(0, 0, 80, 240), [])
    squares: Squares = {
        "size": 64,
        "width": 80,
        "height": 240,
        # The last row has nothing in it, and is left out.
        "drawings": {
            f"{x} {y}": drawing(64 * x, 64 * y, 64, 64) for x in range(2) for y in range(3)
        },
    }
    palette = palette_of(SHAPES, whole)
    todo = rows(squares, [], Entries(nearest_in(palette)))
    write_png(tmp_path / "map.png", (80, 240), palette, map(squeezed, todo))
    with Image.open(tmp_path / "map.png") as image:
        made = np.asarray(image.convert("RGB"))
    assert np.array_equal(made, whole)

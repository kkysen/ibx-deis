"""The map's drawing as pictures: one PNG of all of it, and small ones for the page.

All of the PNG's pixels wouldn't fit in memory, so it's drawn in squares.
A process draws and compresses a row of them at a time, and the rows are joined as they come.
A pixel is one byte, for its place in a palette, from the moment that its square is drawn.
"""

import io
import re
import struct
import zlib
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import NamedTuple, TypedDict

import numpy as np
import resvg_py
from PIL import Image, ImageColor

from ibx_deis.files import load_json
from ibx_deis.raster import Bytes
from ibx_deis.step import Inputs

NAMED = re.compile(r'"(#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3})"')
COLORS = 256
SQUEEZE = 6  # how hard zlib tries: 9 takes four times as long, to save 4%
ADLER = 65521  # the modulus of Adler-32
WORKERS = 4
OVERVIEW = 16  # map pixels to a pixel of the page's first picture, as `WHOLE` in `tiles.ts`
QUALITY = 78  # of that picture, out of 100
ICONS = {"icon-32.png": 32, "apple-touch-icon.png": 180}  # pixels


class Squares(TypedDict):
    """What `map/squares.ts` makes."""

    size: int
    width: int
    height: int
    drawings: dict[str, str]  # by column and row, without those that are blank


def draw(svg: str, fonts: Sequence[Path], width: int | None = None) -> Bytes:
    png = resvg_py.svg_to_bytes(
        svg_string=svg,
        width=width,
        background="#fff",
        font_files=[str(font) for font in fonts],
        skip_system_fonts=True,
    )
    with Image.open(io.BytesIO(png)) as image:
        return np.asarray(image.convert("RGB"))


def palette_of(svg: str, pixels: Bytes) -> Bytes:
    """The colors the SVG names, exactly, then as many as fit to stand for the blends of them."""
    named = sorted({ImageColor.getrgb(color)[:3] for color in NAMED.findall(svg)})
    room = COLORS - len(named)
    if room <= 0:
        raise ValueError(f"{len(named)} colors leave no room for blends")
    red, green, blue = np.moveaxis(pixels.astype(np.uint32), 2, 0)
    whole = np.unique((red << 16) | (green << 8) | blue)  # far faster than finding unique rows
    blends = np.stack([whole >> 16, (whole >> 8) & 255, whole & 255], 1).astype(np.uint8)
    chosen = Image.fromarray(blends[None]).quantize(room).getpalette() or []
    rest = np.array(chosen, np.uint8).reshape(-1, 3)[:room]
    return np.concatenate([np.array(named, np.uint8).reshape(-1, 3), rest])


def nearest_in(palette: Bytes) -> Bytes:
    """The nearest palette entry to every color, at 6 bits a channel."""
    steps = np.arange(64, dtype=np.int32) * 4 + 2
    grid = np.stack(np.meshgrid(steps, steps, steps, indexing="ij"), -1).reshape(-1, 3)
    table = np.empty(len(grid), np.uint8)
    for start in range(0, len(grid), 8192):
        gap = grid[start : start + 8192, None, :] - palette[None].astype(np.int32)
        table[start : start + 8192] = (gap**2).sum(-1).argmin(1)
    return table


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


class Entries(NamedTuple):
    """The palette's nearest entry to every color."""

    table: Bytes

    def of(self, pixels: Bytes) -> Bytes:
        red, green, blue = np.moveaxis(pixels.astype(np.int32) >> 2, 2, 0)
        return self.table[(red << 12) | (green << 6) | blue]


class Row(NamedTuple):
    """A row of squares to draw, as wide as the map."""

    drawings: dict[int, str]  # by column, without those that are blank
    size: int
    width: int
    height: int
    fonts: Sequence[Path]
    entries: Entries


class Squeezed(NamedTuple):
    """Lines of a picture as a part of a zlib stream, with what it takes to join them."""

    data: bytes
    check: int
    length: int


def lines_of(row: Row) -> Bytes:
    """A row's pixels as palette entries, each line after the zero that says it isn't filtered."""
    [[white]] = row.entries.of(np.full((1, 1, 3), 255, np.uint8)).tolist()
    out = np.full((row.height, row.width + 1), white, np.uint8)
    out[:, 0] = 0
    for column, drawing in row.drawings.items():
        left = 1 + column * row.size
        part = out[:, left : left + row.size]
        part[:] = row.entries.of(draw(drawing, row.fonts))[: part.shape[0], : part.shape[1]]
    return out


def squeezed(row: Row) -> Squeezed:
    lines = lines_of(row).data
    squeeze = zlib.compressobj(SQUEEZE, zlib.DEFLATED, -15, 9)
    # A full flush ends on a whole byte, and nothing after it refers back past it.
    data = squeeze.compress(lines) + squeeze.flush(zlib.Z_FULL_FLUSH)
    return Squeezed(data, zlib.adler32(lines), lines.nbytes)


def joined(first: int, second: int, length: int) -> int:
    """The Adler-32 of two pieces of data from theirs, and the length of the second."""
    low = (first & 0xFFFF) + (second & 0xFFFF) - 1
    high = (first >> 16) + (second >> 16) + length * ((first & 0xFFFF) - 1)
    return (high % ADLER) << 16 | low % ADLER


def rows(squares: Squares, fonts: Sequence[Path], entries: Entries) -> list[Row]:
    """The whole map from top to bottom."""
    size, width, height = squares["size"], squares["width"], squares["height"]
    drawings: list[dict[int, str]] = [{} for _ in range(0, height, size)]
    for place, drawing in squares["drawings"].items():
        column, row = map(int, place.split())
        drawings[row][column] = drawing
    return [
        Row(some, size, width, min(size, height - row * size), fonts, entries)
        for row, some in enumerate(drawings)
    ]


def write_png(path: Path, size: tuple[int, int], palette: Bytes, parts: Iterable[Squeezed]) -> None:
    width, height = size
    check = 1
    written = 0
    with path.open("wb") as out:
        header = struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0)
        out.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"PLTE", palette.tobytes()))
        out.write(chunk(b"IDAT", b"\x78\xda"))  # the start of a zlib stream
        for part in parts:
            out.write(chunk(b"IDAT", part.data))
            check = joined(check, part.check, part.length)
            written += part.length
        # An empty last block, then the checksum.
        out.write(chunk(b"IDAT", b"\x03\x00" + struct.pack(">I", check)) + chunk(b"IEND", b""))
    if written != height * (width + 1):
        raise ValueError(f"{written} bytes of pixels written, not {height * (width + 1)}")


def fonts_in(inputs: Inputs) -> list[Path]:
    fonts = [font for kind in ("regular", "bold") for font in inputs[kind].glob("*.ttf")]
    if len(fonts) != 2:
        raise FileNotFoundError(f"expected a regular and a bold font, not {fonts}")
    return fonts


def run(inputs: Inputs, out: Path) -> None:
    fonts = fonts_in(inputs)
    squares = load_json(inputs["svg"] / "squares.json", Squares)
    plain = (inputs["svg"] / "plain.svg").read_text()
    # A small picture of the whole map has all of its colors. The SVG itself is a tenth of its size.
    palette = palette_of((inputs["svg"] / "ibx-map.svg").read_text(), draw(plain, fonts))
    size = (squares["width"], squares["height"])
    todo = rows(squares, fonts, Entries(nearest_in(palette)))
    with ProcessPoolExecutor(WORKERS, get_context("spawn")) as pool:
        write_png(out / "ibx-map.png", size, palette, pool.map(squeezed, todo))


def run_small(inputs: Inputs, out: Path) -> None:
    """The picture that the page starts from, and its icons."""
    squares = load_json(inputs["svg"] / "squares.json", Squares)
    plain = (inputs["svg"] / "plain.svg").read_text()
    whole = draw(plain, fonts_in(inputs), squares["width"] // OVERVIEW)
    Image.fromarray(whole).save(out / "overview.webp", quality=QUALITY, method=6)
    icon = inputs["icon"].read_text()
    for name, side in ICONS.items():
        png = resvg_py.svg_to_bytes(
            svg_string=icon, width=side, background="#fff" if side > 100 else None
        )
        (out / name).write_bytes(png)

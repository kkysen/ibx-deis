"""The map's SVG, drawn as one PNG.

All the pixels wouldn't fit in memory, so it's drawn in strips, several at once,
each of which is compressed where it's drawn.
"""

import io
import json
import re
import struct
import zlib
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from multiprocessing import get_context
from pathlib import Path
from typing import TypedDict

import numpy as np
import resvg_py
from PIL import Image, ImageColor

from ibx_deis.raster import Bytes
from ibx_deis.step import Inputs

HEAD = re.compile(r'viewBox="0 0 (\d+) (\d+)" width="[^"]*" height="[^"]*"')
NAMED = re.compile(r'"(#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3})"')
STRIP = 1000  # rows drawn at once
BLOCK = 256  # rows looked up at once
COLORS = 256
WORKERS = 4
ADLER = 65521
OVERVIEW = 16  # map pixels to a pixel of the page's first picture, as `WHOLE` in `tiles.ts`
QUALITY = 78  # of that picture, out of 100


class Settings(TypedDict):
    scale: float  # pixels per unit of the SVG


@dataclass(frozen=True)
class Drawing:
    svg: str
    width: int
    height: int
    fonts: list[str]

    def strip(self, top: int, height: int, scale: float) -> Bytes:
        """Some rows of the map, given in pixels at a scale."""
        wide = round(self.width * scale)
        view = (
            f'viewBox="0 {top / scale} {wide / scale} {height / scale}"'
            f' width="{wide}" height="{height}"'
        )
        png = resvg_py.svg_to_bytes(
            svg_string=HEAD.sub(view, self.svg, count=1),
            background="#fff",
            font_files=self.fonts,
            skip_system_fonts=True,
        )
        with Image.open(io.BytesIO(png)) as image:
            return np.asarray(image.convert("RGB"))


def read_drawing(svg: Path, fonts: list[Path]) -> Drawing:
    text = svg.read_text()
    size = HEAD.search(text)
    if size is None:
        raise ValueError(f"{svg.name} has no size")
    return Drawing(text, int(size[1]), int(size[2]), [str(font) for font in fonts])


def palette_of(svg: str, pixels: Bytes) -> Bytes:
    """The colors the SVG names, exactly, then as many as fit to stand for the blends of them."""
    named = sorted({ImageColor.getrgb(color)[:3] for color in NAMED.findall(svg)})
    room = COLORS - len(named)
    if room <= 0:
        raise ValueError(f"{len(named)} colors leave no room for blends")
    blends = np.unique(pixels.reshape(-1, 3), axis=0)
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


@dataclass(frozen=True)
class Packed:
    """Some rows of a PNG, compressed so that they can follow or be followed by others."""

    data: bytes
    checksum: int  # of the rows before they were compressed
    length: int  # in bytes, before they were compressed


def pack(rows: Bytes, table: Bytes) -> Packed:
    """RGB rows as palette entries, compressed."""
    squeeze = zlib.compressobj(9, zlib.DEFLATED, -15, 9)
    data: list[bytes] = []
    checksum, length = 1, 0
    for top in range(0, len(rows), BLOCK):
        red, green, blue = np.moveaxis(rows[top : top + BLOCK].astype(np.int32) >> 2, 2, 0)
        # Each row starts with a zero, which says that it isn't filtered.
        entries = np.zeros((len(red), rows.shape[1] + 1), np.uint8)
        entries[:, 1:] = table[(red << 12) | (green << 6) | blue]
        plain = entries.tobytes()
        data.append(squeeze.compress(plain))
        checksum = zlib.adler32(plain, checksum)
        length += len(plain)
    # Ends on a whole byte without ending the stream, so that the next strip can follow.
    data.append(squeeze.flush(zlib.Z_FULL_FLUSH))
    return Packed(b"".join(data), checksum, length)


def joined_checksum(first: int, second: int, length: int) -> int:
    """The Adler-32 checksum of two runs of bytes together, from each one's own.

    `length` is how many bytes the second has.
    """
    low = ((first & 0xFFFF) + (second & 0xFFFF) - 1) % ADLER
    high = ((first >> 16) + (second >> 16) + length * ((first & 0xFFFF) - 1)) % ADLER
    return high << 16 | low


def write_png(path: Path, size: tuple[int, int], palette: Bytes, strips: Iterable[Packed]) -> None:
    """Write packed strips, in order, as one PNG with a palette."""
    width, height = size
    checksum, length = 1, 0
    with path.open("wb") as out:
        header = struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0)
        out.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"PLTE", palette.tobytes()))
        out.write(chunk(b"IDAT", b"\x78\xda"))  # the start of a zlib stream
        for strip in strips:
            out.write(chunk(b"IDAT", strip.data))
            checksum = joined_checksum(checksum, strip.checksum, strip.length)
            length += strip.length
        # An empty last block, and then the checksum of everything.
        end = zlib.compressobj(9, zlib.DEFLATED, -15).flush() + struct.pack(">I", checksum)
        out.write(chunk(b"IDAT", end) + chunk(b"IEND", b""))
    if length != height * (width + 1):
        raise ValueError(f"{length} bytes written, not {height} rows of {width + 1}")


def packed_strip(drawing: Drawing, height: int, scale: float, table: Bytes, top: int) -> Packed:
    return pack(drawing.strip(top, min(STRIP, height - top), scale), table)


def draw(drawing: Drawing, out: Path, scale: float) -> None:
    height = round(drawing.height * scale)
    # A small drawing of the whole map has all of its colors.
    palette = palette_of(drawing.svg, drawing.strip(0, round(drawing.height / 10), 1 / 10))
    size = (round(drawing.width * scale), height)
    one = partial(packed_strip, drawing, height, scale, nearest_in(palette))
    with ProcessPoolExecutor(WORKERS, mp_context=get_context("spawn")) as pool:
        write_png(out, size, palette, pool.map(one, range(0, height, STRIP)))


def fonts_in(inputs: Inputs) -> list[Path]:
    fonts = [font for kind in ("regular", "bold") for font in inputs[kind].glob("*.ttf")]
    if len(fonts) != 2:
        raise FileNotFoundError(f"expected a regular and a bold font, not {fonts}")
    return fonts


def run_small(inputs: Inputs, out: Path) -> None:
    """The picture that the page starts from."""
    drawing = read_drawing(inputs["svg"] / "plain.svg", fonts_in(inputs))
    whole = drawing.strip(0, drawing.height // OVERVIEW, 1 / OVERVIEW)
    Image.fromarray(whole).save(out / "overview.webp", quality=QUALITY, method=6)


def run(inputs: Inputs, out: Path) -> None:
    settings: Settings = json.loads(inputs["settings"].read_text())
    drawing = read_drawing(inputs["svg"] / "ibx-map.svg", fonts_in(inputs))
    draw(drawing, out / "ibx-map.png", settings["scale"])

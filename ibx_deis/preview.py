"""The pictures that show beside a link to the page: the title, and the line with its stations."""

import base64
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
from PIL import Image, ImageFont
from pyproj import Transformer

from ibx_deis.backdrop import PAPER
from ibx_deis.files import load_json
from ibx_deis.geometry import MARGIN, Affine, Floats, dense, load_affine, rings
from ibx_deis.mapdata import MapData, Point, ShapeLayer
from ibx_deis.render import draw, fonts_in
from ibx_deis.sources.land import Land
from ibx_deis.step import Inputs

type Box = tuple[float, float, float, float]

TITLE = ("IBX DEIS", "Map")  # as `TITLE` and `AUTHOR` in `site/strings.ts`
AUTHOR = "by Khyber Sen (ETA)"
PINK = "#f04e98"  # as `IBX_PINK` in `map/layers.ts`
INK = "#19243a"
WATER = "#d3dee9"
SHORE = "#aebfd1"  # and the borders between boroughs
ROUTE: tuple[ShapeLayer, ...] = ("ibx-tracks", "ibx-tracks-under", "study-tracks", "eny-tracks")
DOT = 6.5
NAME = 17
THICK = 4.0  # half of the line's width
GAP = 11.0  # from the middle of a station to its name


@dataclass(frozen=True)
class Layout:
    """Where everything goes, in pixels."""

    size: tuple[int, int]
    tall: float  # how tall the map's page is
    corner: Point  # where the page's corner is
    words: Point  # the corner of the symbol, which the title is under
    words_size: float  # times the size of the symbol, the title, and the author
    line_size: float  # times the size of the line, its stations, and their names


LAYOUTS = {
    # What sites that show previews ask for.
    # Some, such as WhatsApp, show only a square from the middle, so the title is there.
    "preview.png": Layout((1200, 630), 560, (625, 38), (300, 112), 1, 1),
    "preview-square.png": Layout((1200, 1200), 1010, (150, 110), (72, 88), 1.35, 1.7),
}


def overlaps(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def placed(
    stops: list[tuple[str, Point]], line: Floats, font: Path, layout: Layout
) -> list[tuple[str, Point]]:
    """Where each name starts, off the line and the other names.

    The longest go first, since they are the hardest to fit.
    """
    name_size, dot, thick, gap = (layout.line_size * n for n in (NAME, DOT, THICK, GAP))
    letters = ImageFont.truetype(font, name_size)
    taken: list[Box] = [(x - dot, y - dot, x + dot, y + dot) for _, (x, y) in stops]
    taken += [(x - thick, y - thick, x + thick, y + thick) for x, y in line.tolist()]
    out: list[tuple[str, Point]] = []
    for name, (x, y) in sorted(stops, key=lambda stop: -len(stop[0])):
        wide, half = letters.getlength(name), name_size * 0.6
        for left, middle in (
            (x - gap - wide, y),
            (x + gap, y),
            (x - wide / 2, y + gap + half),
            (x - wide / 2, y - gap - half),
            (x - wide * 0.7, y - gap - half),
            (x + gap * 0.6, y + gap * 1.4),
            (x - gap * 0.6 - wide, y - gap * 1.4),
            (x + gap * 0.6, y - gap * 1.4),
            (x - gap * 0.6 - wide, y + gap * 1.4),
        ):
            spot = (left, middle - half, left + wide, middle + half)
            fits = spot[0] > 0 and spot[2] < layout.size[0] - 8
            if fits and not any(overlaps(spot, other) for other in taken):
                taken.append(spot)
                out.append((name, (left, middle + name_size * 0.36)))
                break
    return out


def ground(land: Land, affine: Affine) -> str:
    """Path data of the land, in map pixels."""
    turn = Transformer.from_crs(4326, 2263, always_xy=True)
    out: list[str] = []
    for ring in (ring for parts in land.values() for ring in parts):
        lon, lat = np.array(ring, float).T
        points = affine.to_pixels(np.column_stack(turn.transform(lon, lat)))
        out.append("M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in points.tolist()) + "z")
    return "".join(out)


def streets_only(backdrop: Image.Image) -> Image.Image:
    """The white streets of `context.webp`, without the land and water that they're drawn on."""
    red = np.asarray(backdrop.convert("RGB"), float)[..., 0]
    paper = int(PAPER[1:3], 16)
    out = np.full((*red.shape, 4), 255, dtype=np.uint8)
    out[..., 3] = np.rint(np.clip((red - paper) / (255 - paper), 0, 1) * 255)
    return Image.fromarray(out)


def heading(icon: str, layout: Layout) -> str:
    """The symbol, the title, and the author."""
    x, y = layout.words
    badge = base64.b64encode(icon.encode()).decode()
    title = "".join(
        f'<text y="{218 + i * 88}" font-size="84">{line}</text>' for i, line in enumerate(TITLE)
    )
    return (
        f'<g transform="translate({x} {y}) scale({layout.words_size})">'
        f'<image width="120" height="120" href="data:image/svg+xml;base64,{badge}"/>{title}'
        f'<text x="2" y="366" font-size="32" font-weight="normal">{escape(AUTHOR)}</text></g>'
    )


def svg(data: MapData, land: str, streets: Path, icon: str, font: Path, layout: Layout) -> str:
    scale = layout.tall / data["height"]
    left, top = layout.corner
    size = layout.line_size
    stops = [
        (each["name"], (left + each["at"][0] * scale, top + each["at"][1] * scale))
        for each in sorted(data["stations"], key=lambda each: each["at"][1])
    ]
    route = "".join(shape["d"] for name in ROUTE for shape in data["shapes"][name])
    corner = np.array(layout.corner, float)
    spots: Floats = np.vstack([dense(ring, 5 / scale) for ring in rings(route)]) * scale + corner
    place = f'transform="translate({left} {top}) scale({scale})"'
    line = f'<path d="{route}" {place} fill="none"'
    round_ends = 'stroke-linejoin="round" stroke-linecap="round"'
    wide = (data["width"] + 2 * MARGIN) * scale
    tall = (data["height"] + 2 * MARGIN) * scale
    names = "".join(
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{NAME * size}">{escape(name)}</text>'
        for name, (x, y) in placed(stops, spots, font, layout)
    )
    dots = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{DOT * size}"/>' for _, (x, y) in stops)
    picture = base64.b64encode(streets.read_bytes()).decode()
    across, down = layout.size
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {across} {down}" '
        f'font-family="Open Sans" font-weight="bold" fill="{INK}">'
        f'<path d="M0 0h{across}v{down}H0z" fill="{WATER}"/>'
        f'<path d="{land}" {place} fill="{PAPER}" fill-rule="evenodd" stroke="{SHORE}" '
        f'stroke-width="{1.25 * size / scale}" stroke-linejoin="round"/>'
        f'<image x="{left - MARGIN * scale}" y="{top - MARGIN * scale}" width="{wide}" '
        f'height="{tall}" href="data:image/png;base64,{picture}"/>'
        f'{line} stroke="#fff" stroke-width="{13 * size / scale}" {round_ends}/>'
        f'{line} stroke="{PINK}" stroke-width="{8 * size / scale}" {round_ends}/>'
        f'<g fill="#fff" stroke="{PINK}" stroke-width="{3.5 * size}">{dots}</g>'
        f'<g stroke="#fff" stroke-width="{5 * size}" stroke-linejoin="round" paint-order="stroke">'
        f"{names}</g>{heading(icon, layout)}</svg>"
    )


def run(inputs: Inputs, out: Path) -> None:
    fonts = fonts_in(inputs)
    streets = out / "streets.png"
    with Image.open(inputs["context"] / "context.webp") as image:
        streets_only(image).save(streets)
    [bold] = inputs["bold"].glob("*.ttf")
    data = load_json(inputs["map"] / "map.json", MapData)
    land = ground(load_json(inputs["land"], Land), load_affine(inputs["affine"]))
    icon = inputs["icon"].read_text()
    for name, layout in LAYOUTS.items():
        drawn = draw(svg(data, land, streets, icon, bold, layout), fonts, layout.size[0])
        Image.fromarray(drawn).save(out / name, optimize=True)
    streets.unlink()

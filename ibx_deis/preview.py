"""The picture that shows beside a link to the page: the title, and the line with its stations."""

import base64
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
from PIL import Image, ImageFont

from ibx_deis.context import MARGIN
from ibx_deis.files import load_json
from ibx_deis.geometry import Floats, dense, rings
from ibx_deis.mapdata import MapData, Point, ShapeLayer
from ibx_deis.render import draw, fonts_in
from ibx_deis.step import Inputs

type Box = tuple[float, float, float, float]

SIZE = (1200, 630)  # what sites that show previews ask for
TITLE = ("IBX DEIS", "Map")  # as `TITLE` and `AUTHOR` in `site/strings.ts`
AUTHOR = "by Khyber Sen (ETA)"
TALL = 560  # pixels: how tall the map's page is in it
LEFT, TOP = 625, 38  # where the page's corner is
PINK = "#f04e98"  # as `IBX_PINK` in `map/layers.ts`
INK = "#19243a"
ROUTE: tuple[ShapeLayer, ...] = ("ibx-tracks", "ibx-tracks-under", "study-tracks", "eny-tracks")
DOT = 6.5
NAME = 17
THICK = 4.0  # half of the line's width
GAP = 11.0  # from the middle of a station to its name


def overlaps(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def placed(stops: list[tuple[str, Point]], line: Floats, font: Path) -> list[tuple[str, Point]]:
    """Where each name starts, off the line and the other names.

    The longest go first, since they are the hardest to fit.
    """
    letters = ImageFont.truetype(font, NAME)
    taken: list[Box] = [(x - DOT, y - DOT, x + DOT, y + DOT) for _, (x, y) in stops]
    taken += [(x - THICK, y - THICK, x + THICK, y + THICK) for x, y in line.tolist()]
    out: list[tuple[str, Point]] = []
    for name, (x, y) in sorted(stops, key=lambda stop: -len(stop[0])):
        wide, half = letters.getlength(name), NAME * 0.6
        for left, middle in (
            (x - GAP - wide, y),
            (x + GAP, y),
            (x - wide / 2, y + GAP + half),
            (x - wide / 2, y - GAP - half),
            (x - wide * 0.7, y - GAP - half),
            (x + GAP * 0.6, y + GAP * 1.4),
            (x - GAP * 0.6 - wide, y - GAP * 1.4),
            (x + GAP * 0.6, y - GAP * 1.4),
            (x - GAP * 0.6 - wide, y + GAP * 1.4),
        ):
            spot = (left, middle - half, left + wide, middle + half)
            fits = spot[0] > 0 and spot[2] < SIZE[0] - 8
            if fits and not any(overlaps(spot, other) for other in taken):
                taken.append(spot)
                out.append((name, (left, middle + NAME * 0.36)))
                break
    return out


def svg(data: MapData, streets: Path, icon: str, font: Path) -> str:
    scale = TALL / data["height"]
    stops = [
        (each["name"], (LEFT + each["at"][0] * scale, TOP + each["at"][1] * scale))
        for each in sorted(data["stations"], key=lambda each: each["at"][1])
    ]
    route = "".join(shape["d"] for name in ROUTE for shape in data["shapes"][name])
    corner = np.array([LEFT, TOP], float)
    spots: Floats = np.vstack([dense(ring, 5 / scale) for ring in rings(route)]) * scale + corner
    line = f'<path d="{route}" transform="translate({LEFT} {TOP}) scale({scale})" fill="none"'
    round_ends = 'stroke-linejoin="round" stroke-linecap="round"'
    wide = (data["width"] + 2 * MARGIN) * scale
    tall = (data["height"] + 2 * MARGIN) * scale
    names = "".join(
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{NAME}">{escape(name)}</text>'
        for name, (x, y) in placed(stops, spots, font)
    )
    dots = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{DOT}"/>' for _, (x, y) in stops)
    picture = base64.b64encode(streets.read_bytes()).decode()
    badge = base64.b64encode(icon.encode()).decode()
    title = "".join(
        f'<text x="64" y="{330 + i * 88}" font-size="84">{line}</text>'
        for i, line in enumerate(TITLE)
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE[0]} {SIZE[1]}" '
        f'font-family="Open Sans" font-weight="bold" fill="{INK}">'
        '<path d="M0 0h1200v630H0z" fill="#e9eef3"/>'
        f'<image x="{LEFT - MARGIN * scale}" y="{TOP - MARGIN * scale}" width="{wide}" '
        f'height="{tall}" href="data:image/png;base64,{picture}"/>'
        f'{line} stroke="#fff" stroke-width="{13 / scale}" {round_ends}/>'
        f'{line} stroke="{PINK}" stroke-width="{8 / scale}" {round_ends}/>'
        f'<g fill="#fff" stroke="{PINK}" stroke-width="3.5">{dots}</g>'
        '<g stroke="#fff" stroke-width="5" stroke-linejoin="round" paint-order="stroke">'
        f"{names}</g>"
        f'<image x="64" y="112" width="120" height="120" href="data:image/svg+xml;base64,{badge}"/>'
        f'{title}<text x="66" y="478" font-size="32" font-weight="normal">{escape(AUTHOR)}</text>'
        "</svg>"
    )


def run(inputs: Inputs, out: Path) -> None:
    fonts = fonts_in(inputs)
    streets = out / "streets.png"
    with Image.open(inputs["context"] / "context.webp") as image:
        image.save(streets)
    [bold] = inputs["bold"].glob("*.ttf")
    data = load_json(inputs["map"] / "map.json", MapData)
    drawn = draw(svg(data, streets, inputs["icon"].read_text(), bold), fonts, SIZE[0])
    streets.unlink()
    Image.fromarray(drawn).save(out / "preview.png", optimize=True)

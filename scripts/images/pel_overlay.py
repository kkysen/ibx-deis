"""Draw the PEL study's 2nd Ave tracks over the DEIS's map of the Brooklyn Army Terminal.

The two are registered on the street grid:
six cross streets' centers along 2nd Ave, and 2nd Ave's own center.
Those were read by hand from what `pel_grid.py` prints.
The radii in the PEL's labels are the ones that the study itself states.
"""

import itertools
import math
from collections.abc import Mapping, Sequence

import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFont

from ibx_deis.geometry import Floats, Registration
from scripts.images import curve_overview as overview
from scripts.images.common import document_path, font, out_folder
from scripts.images.curve_fits import Fit, fit_curves

PEL = "114891"
PEL_PAGE = 993  # the track plan by the terminal
GREEN = (0, 135, 60)
FT_PER_PT = 1.38875

Point = tuple[float, float]

# Cross street centers, on the PEL sheet (points) and the DEIS sheet (pixels along 2nd Ave).
PEL_STREETS = np.array([321.3, 515.9, 703.3, 891.9, 1077.8, 1273.6])
DEIS_STREETS = np.array([-2060.5, -1778.0, -1504.5, -1230.0, -961.0, -678.5])
# 2nd Ave's center, across it.
PEL_AVENUE = (176.4 + 228.4) / 2
DEIS_AVENUE = 2635.0
# 2nd Ave's direction on the DEIS sheet, in degrees.
ANGLE = math.radians(51.15)

SIZE, WIDTH_FT, CENTER = 2400, 2500.0, (1130, 630)


def pel_to_deis() -> tuple[Floats, Floats, float]:
    """The matrix and shift from PEL points to DEIS pixels, and the DEIS pixels per PEL point."""
    scale, start = np.polyfit(PEL_STREETS, DEIS_STREETS, 1)
    along = np.array([-math.cos(ANGLE), math.sin(ANGLE)])
    east = np.array([along[1], -along[0]])
    matrix = np.column_stack((along * scale, -east * scale))
    return matrix, along * start + east * (DEIS_AVENUE + PEL_AVENUE * scale), float(scale)


def joined(dashes: Sequence[Floats]) -> Floats:
    """A track's dashes joined into one line, starting at its end in the terminal."""
    left = list(dashes)
    first = min(range(len(left)), key=lambda i: float(left[i][:, 0].min()))
    dash = left.pop(first)
    path: list[Floats] = [*(dash if dash[0, 0] < dash[-1, 0] else dash[::-1])]
    while left:
        back = next((p for p in reversed(path) if np.hypot(*(path[-1] - p)) > 6), path[0])
        ahead = (path[-1] - back) / max(float(np.hypot(*(path[-1] - back))), 1e-6)
        best: tuple[float, int, bool] | None = None
        for i, each in enumerate(left):
            for flip in (False, True):
                begin = each[-1] if flip else each[0]
                gap = begin - path[-1]
                size = float(np.hypot(*gap))
                onward = size < 14 and (size < 0.5 or float(gap @ ahead) / size > 0.96)
                if onward and (best is None or size < best[0]):
                    best = (size, i, flip)
        if best is None:
            break
        dash = left.pop(best[1])
        path += list(dash[::-1] if best[2] else dash)
    return np.array(path)


def chain(page: pymupdf.Page, layer: str) -> Floats:
    """The track drawn on a layer of the PEL's plan, in points."""
    turn = page.rotation_matrix
    dashes: list[Floats] = []
    for drawing in page.get_drawings():
        name = str(drawing.get("layer"))
        if not name.endswith(layer) or (drawing.get("width") or 0) < 2 or "P-TK" not in name:
            continue
        points: list[Point] = []
        for item in drawing["items"]:
            if item[0] == "l":
                points += [tuple(item[1] * turn), tuple(item[2] * turn)]
        if points:
            dashes.append(np.array(points))
    return joined(dashes)


# The PEL's labels: the text, its corner as a fraction of the panel,
# and how far along the northbound track it points.
MARKS = [
    ("PEL: 465 ft", (0.02, 0.70), 0.80),
    ("PEL: 1,320-1,340 ft", (0.05, 0.53), 0.46),
    ("PEL: tracks end", (0.10, 0.16), 0.0),
]

PANEL = overview.Panel(
    "IBX tracks at the Brooklyn Army Terminal: PEL study and DEIS",
    CENTER,
    "c5",
    WIDTH_FT,
    SIZE,
    ["c5", "e5"],
    [
        overview.Label("loop", "DEIS loop: about 125 ft", (0.72, 0.03)),
        overview.Label("main-63-out", "DEIS: about 600 ft", (0.60, 0.57)),
        overview.Label("main-65-in", "DEIS: about 170-180 ft", (0.46, 0.75)),
        overview.Label("main-65-out", "DEIS: about 170-180 ft", (0.46, 0.75)),
    ],
    500,
)


def point_along(line: Sequence[Point], part: float) -> Point:
    """The first point of a line that's at least this part of the way along it."""
    steps = (math.dist(a, b) for a, b in itertools.pairwise(line))
    lengths = np.concatenate(([0.0], np.cumsum(list(steps))))
    return line[int(np.searchsorted(lengths, part * lengths[-1]))]


def overlay(page: pymupdf.Page, where: Registration, fits: Mapping[str, Fit]) -> Image.Image:
    matrix, shift, _ = pel_to_deis()
    view = overview.draw_panel(PANEL, where, fits)
    pen = ImageDraw.Draw(view)
    scale = SIZE / WIDTH_FT
    cx, cy = overview.to_ft(overview.sheet_at(where, "c5"), CENTER)
    yard = overview.sheet_at(where, "e5")
    tracks: list[list[Point]] = []
    for layer in ("P-TRACK-CL-NB", "P-TRACK-CL-SB"):
        line: list[Point] = []
        for spot in chain(page, layer) @ matrix.T + shift:
            x, y = overview.to_ft(yard, spot)
            line.append(((x - cx + WIDTH_FT / 2) * scale, (y - cy + WIDTH_FT / 2) * scale + 64))
        pen.line(line, fill=GREEN, width=8, joint="curve")
        tracks.append(line)
    large = ImageFont.truetype(font(), 30)
    for text, spot, part in MARKS:
        target = point_along(tracks[0], part)
        at = (spot[0] * SIZE, spot[1] * SIZE + 64)
        box, near = overview.framed(pen.textbbox(at, text, font=large), target)
        pen.line([near, target], fill=GREEN, width=4)
        pen.rectangle(box, fill=(255, 255, 255), outline=GREEN, width=3)
        pen.text(at, text, font=large, fill=(0, 0, 0))

    out = Image.new("RGB", (SIZE, view.height + 150), (255, 255, 255))
    out.paste(view, (0, 0))
    pen = ImageDraw.Draw(out)
    keys = [
        (GREEN, 8, "PEL study tracks (2022), with the PEL's own radii"),
        (
            (235, 0, 0),
            6,
            "DEIS tracks (2026); blue marks the curves measured, with estimated radii",
        ),
    ]
    for i, (color, thick, text) in enumerate(keys):
        y = view.height + 26 + i * 44
        pen.line((20, y, 110, y), fill=color, width=thick)
        pen.text((130, y - 18), text, font=large, fill=(0, 0, 0))
    sources = (
        "Sources: MTA IBX PEL p. 993; MTA IBX DEIS App. 11C p. 5 and 11E p. 5."
        " Lined up on the street grid."
    )
    small = ImageFont.truetype(font(), 24)
    pen.text((20, view.height + 108), sources, font=small, fill=(70, 70, 70))
    return out


def main() -> None:
    out = out_folder(__doc__)
    font()
    fits = fit_curves([label.curve for label in PANEL.labels])
    with pymupdf.open(document_path(PEL)) as document:
        image = overlay(document[PEL_PAGE - 1], overview.placed(), fits)
    image.save(out / "ibx-bat-pel-vs-deis.png")


if __name__ == "__main__":
    main()

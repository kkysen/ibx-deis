"""A panel for each of the sharpest curves, cut from the DEIS's noise maps, with a fitted arc."""

import math
from dataclasses import dataclass

import cv2
import numpy as np

from ibx_deis.geometry import Floats
from ibx_deis.raster import Bytes
from scripts.images.common import out_folder
from scripts.images.curve_fits import Fit, fit_curves, pixels

SIZE, HEAD = 760, 96
BLUE = (190, 70, 0)
FONT = cv2.FONT_HERSHEY_DUPLEX


@dataclass(frozen=True)
class Panel:
    curve: str
    kind: str
    place: str


PANELS = [
    Panel("loop", "Yard", "BAT loop, north end"),
    Panel("lead-65", "Yard", "Yard lead, turn at 2nd Ave and 65th St"),
    Panel("main-65-in", "Main line", "2nd Ave and 65th St, inner track"),
    Panel("main-65-out", "Main line", "2nd Ave and 65th St, outer track"),
    Panel("lead-shop", "Yard", "Yard lead, bend south of the shop"),
    Panel("main-63-out", "Main line", "South of BAT Station near 63rd St, west track"),
    Panel("linden", "Main line", "Southwest of Linden Blvd Station"),
    Panel("new-lots", "Main line", "North of Linden Blvd Station"),
]


def nearest_five(feet: float) -> int:
    return round(feet / 5) * 5


def sweep_of(start: float, sweep: float, radius: float, center: Floats, middle: Floats) -> float:
    """The arc's turn from `start`, in whichever direction passes nearer the traced middle."""

    def off(turn: float) -> float:
        angle = start + turn / 2
        at = center + radius * np.array((math.cos(angle), math.sin(angle)))
        return float(np.linalg.norm(at - middle))

    return min((sweep, -sweep), key=off)


def shifted(points: Floats) -> list[np.ndarray[tuple[int, ...], np.dtype[np.int32]]]:
    """Points for `cv2.polylines` with four bits of fraction."""
    return [np.round(points * 16).astype(np.int32)]


def draw_panel(number: int, panel: Panel, fit: Fit, image: Bytes) -> Bytes:
    arc = fit.arc
    span = float((arc.max(axis=0) - arc.min(axis=0)).max())
    half = max(span * 0.85, 170 / fit.feet_per_pixel)
    mid = (arc.max(axis=0) + arc.min(axis=0)) / 2
    corner = np.clip(mid - half, 0, None)
    x, y = (round(float(v)) for v in corner)
    side = round(2 * half)
    crop = image[y : y + side, x : x + side]
    zoom = SIZE / side
    view = cv2.resize(crop, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    view = view.astype(np.uint8)[:SIZE, :SIZE]
    radius = fit.radius_ft / fit.feet_per_pixel
    cx, cy = fit.center.tolist()
    origin = np.array((x, y))

    def ring(angles: Floats) -> Floats:
        circle = np.column_stack((np.cos(angles), np.sin(angles)))
        return (fit.center + radius * circle - origin) * zoom

    whole = ring(np.linspace(0, 2 * math.pi, 7200))
    small = radius < 500
    for k in range(0, 7200, 40 if small else 12):
        piece = whole[k : k + (20 if small else 6)]
        cv2.polylines(view, shifted(piece), False, BLUE, 1, cv2.LINE_AA, 4)
    start = math.atan2(arc[0, 1] - cy, arc[0, 0] - cx)
    turn = sweep_of(start, math.radians(fit.angle_deg), radius, fit.center, arc[len(arc) // 2])
    fitted = ring(np.linspace(start, start + turn, 300))
    cv2.polylines(view, shifted(fitted), False, BLUE, 4, cv2.LINE_AA, 4)
    for end in (fitted[0], fitted[-1]):
        cv2.circle(view, (round(float(end[0])), round(float(end[1]))), 8, BLUE, -1, cv2.LINE_AA)
    bar = 100 if side * fit.feet_per_pixel < 900 else 200
    length = round(bar / fit.feet_per_pixel * zoom)
    cv2.rectangle(view, (14, SIZE - 52), (34 + max(length, 90), SIZE - 10), (255, 255, 255), -1)
    cv2.line(view, (24, SIZE - 20), (24 + length, SIZE - 20), (0, 0, 0), 3)
    cv2.putText(view, f"{bar} ft", (24, SIZE - 30), FONT, 0.6, (0, 0, 0), 1, cv2.LINE_AA)

    tile = np.full((SIZE + HEAD, SIZE, 3), 255, np.uint8)
    tile[HEAD : HEAD + view.shape[0], : view.shape[1]] = view
    title = f"{number}. Radius about {nearest_five(fit.radius_ft):,} ft"
    cv2.putText(tile, title, (10, 38), FONT, 1.0, (20, 20, 20), 2, cv2.LINE_AA)
    where = f"{panel.kind}: {panel.place}"
    cv2.putText(tile, where, (10, 76), FONT, 0.66, (70, 70, 70), 1, cv2.LINE_AA)
    white = (255, 255, 255)
    framed = cv2.copyMakeBorder(tile, 8, 8, 8, 8, cv2.BORDER_CONSTANT, value=white)
    return framed.astype(np.uint8)


def main() -> None:
    out = out_folder(__doc__)
    fits = fit_curves([panel.curve for panel in PANELS])
    images: dict[str, Bytes] = {}
    tiles: list[Bytes] = []
    for number, panel in enumerate(PANELS, 1):
        fit = fits[panel.curve]
        if fit.sheet not in images:
            images[fit.sheet] = pixels(fit.sheet)
        tiles.append(draw_panel(number, panel, fit, images[fit.sheet]))
        print(panel.curve, f"{fit.radius_ft:.1f} ft")
    grid = np.vstack([np.hstack(tiles[:4]), np.hstack(tiles[4:])])
    foot = np.full((60, grid.shape[1], 3), 255, np.uint8)
    note = (
        "Red: IBX track on the DEIS noise maps (Appendices 11C and 11E)."
        " Blue: our fitted arc and its full circle. These are estimates, not design values."
    )
    cv2.putText(foot, note, (18, 36), FONT, 0.8, (40, 40, 40), 1, cv2.LINE_AA)
    cv2.imwrite(str(out / "ibx-sharpest-curves.png"), np.vstack((grid, foot)))


if __name__ == "__main__":
    main()

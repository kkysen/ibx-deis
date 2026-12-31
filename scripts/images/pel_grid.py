"""Print the 2nd Ave street grid on PEL sheet 993 and on the DEIS's CNE 1 noise map.

`pel_overlay.py`'s constants, which register one to the other, were read by hand from this.
It writes no files.
"""

import math

import numpy as np
import pymupdf

from ibx_deis.geometry import Floats
from scripts.images.common import document_path
from scripts.images.curve_fits import picture
from scripts.images.pel_overlay import PEL, PEL_PAGE


def bands(profile: Floats, lo: float, step: float, level: float) -> list[tuple[float, float]]:
    """The stretches where a profile is over a level."""
    on = np.concatenate(([False], profile > level, [False]))
    edges = np.flatnonzero(on[1:] != on[:-1])
    return [
        (round(lo + a * step, 1), round(lo + b * step, 1))
        for a, b in zip(edges[::2].tolist(), edges[1::2].tolist(), strict=True)
    ]


def pel_segments(page: pymupdf.Page) -> None:
    """The PEL's horizontal and vertical property lines, in points."""
    turn = page.rotation_matrix
    rows: dict[str, list[tuple[float, float, float]]] = {"h": [], "v": []}
    for drawing in page.get_drawings():
        if "Pluto" not in str(drawing.get("layer")):
            continue
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            p, q = item[1] * turn, item[2] * turn
            if abs(p.y - q.y) < 0.5 and abs(p.x - q.x) > 4:
                rows["h"].append((round((p.y + q.y) / 2, 1), min(p.x, q.x), max(p.x, q.x)))
            if abs(p.x - q.x) < 0.5 and abs(p.y - q.y) > 4:
                rows["v"].append((round((p.x + q.x) / 2, 1), min(p.y, q.y), max(p.y, q.y)))
    for kind, items in rows.items():
        # Each line's least and greatest end, and how much of it is drawn.
        merged: dict[float, tuple[float, float, float]] = {}
        for at, lo, hi in items:
            key = next((k for k in merged if abs(k - at) < 0.8), at)
            old = merged.get(key, (lo, hi, 0.0))
            merged[key] = (min(old[0], lo), max(old[1], hi), old[2] + hi - lo)
        long = [(k, *(round(x) for x in v)) for k, v in sorted(merged.items()) if v[2] > 25]
        print(kind, long)


def deis_grid() -> None:
    """The streets along and across 2nd Ave on the DEIS's picture, in pixels."""
    image = np.asarray(picture("e5")).astype(int)
    street = (np.abs(image - 225).max(axis=2) < 7) & (np.ptp(image, axis=2) < 5)
    ys, xs = np.nonzero(street)
    near = (xs > 2500) & (xs < 3150) & (ys > 60) & (ys < 900)
    x, y = xs[near].astype(float), ys[near].astype(float)
    best = (0.0, 0.0)
    for angle in np.arange(45, 65, 0.05).tolist():
        # The unit vector along 2nd Ave, going south and west; y is down.
        u = (-math.cos(math.radians(angle)), math.sin(math.radians(angle)))
        across = x * -u[1] + y * u[0]
        bins = np.arange(across.min(), across.max(), 2.0)
        counts = np.histogram(across, bins=bins)[0].astype(float)
        best = max(best, (float((counts**2).sum()), angle))
    angle = best[1]
    u = (-math.cos(math.radians(angle)), math.sin(math.radians(angle)))
    e = (u[1], -u[0])  # Perpendicular, to the east.
    print("angle", angle, "along", u, "east", e)
    h, w = street.shape

    def streets_at(t: Floats, c: Floats) -> tuple[Floats, Floats]:
        """Which points, `t` along and `c` across, are on the map, and which of those are street."""
        px = (t * u[0] + c * e[0]).round().astype(int)
        py = (t * u[1] + c * e[1]).round().astype(int)
        ok = (px >= 30) & (px < w - 10) & (py >= 30) & (py < 2300)
        value = np.where(ok, street[py.clip(0, h - 1), px.clip(0, w - 1)], False)
        return ok.astype(float), value.astype(float)

    for t0, t1 in ((-2400, -1400), (-1900, -1300)):
        tt, cc = np.meshgrid(np.arange(t0, t1, 1.0), np.arange(2200, 3400, 1.0))
        ok, value = streets_at(tt, cc)
        profile = value.sum(axis=1) / np.maximum(ok.sum(axis=1), 1)
        print("across 2nd Ave", t0, t1, bands(profile, 2200, 1, 0.6))
    for off in (70, 110, 150, 200, 260):
        t = np.arange(-3200, 1200, 1.0)
        for base in (2600, 2650, 2700, 2750, 2800):
            _, value = streets_at(t, np.full(len(t), base + off, float))
            found = [b for b in bands(value, -3200, 1, 0.5) if b[1] - b[0] > 30]
            print("along, east offset", base + off, found)


def main() -> None:
    with pymupdf.open(document_path(PEL)) as document:
        page = document[PEL_PAGE - 1]
        print("VP", document.xref_get_key(page.xref, "VP"))
        pel_segments(page)
    deis_grid()


if __name__ == "__main__":
    main()

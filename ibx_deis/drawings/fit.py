"""Lines of drawings that show property lines, placed by fitting those to the city's tax lots.

A drawing's scale is printed on it, so the fit only turns and shifts it.
Points on a page are complex numbers, with y pointing up.
"""

import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import NotRequired, TypedDict

import numpy as np
import pymupdf
from numpy.typing import NDArray
from scipy.spatial import cKDTree

from ibx_deis.drawings import lots
from ibx_deis.files import load_json
from ibx_deis.geometry import Floats, dense
from ibx_deis.mapdata import Point
from ibx_deis.step import Inputs

type Complexes = NDArray[np.complex128]
type Run = list[complex]

# How far a property line may be from the nearest tax lot's to count, in feet, for each round.
REACHES = (*[120] * 40, *[50] * 40, *[20] * 40, *[8] * 60)
GOOD = 0.9  # the least share of property lines that have to end up within 3 feet


class Ink(TypedDict):
    """Which of a drawing's lines to take: by PDF layer, or by color and width."""

    layer: NotRequired[str]
    least_width: NotRequired[float]
    color: NotRequired[tuple[float, float, float]]
    width: NotRequired[float]
    quads: NotRequired[bool]  # whether to take the edges of whole quads too


class Start(TypedDict):
    page: Point
    feet: Point


class Drawing(TypedDict):
    page: int
    feet_per_point: float
    starts: list[Start]
    plan_rows: tuple[float, float]
    line_rows: NotRequired[tuple[float, float]]  # where to take lines from, if not the whole plan
    lines: dict[str, Ink]


class Fitted(TypedDict):
    turn: Point  # what to multiply a point on the page by, and then add, as complex numbers
    shift: Point
    lines: dict[str, list[list[Point]]]  # in feet


class Pen(TypedDict):
    layer: str
    color: tuple[float, ...]
    width: float


def matches(ink: Ink, pen: Pen) -> bool:
    if "layer" in ink:
        return pen["layer"] == ink["layer"] and pen["width"] >= ink.get("least_width", 0)
    same = pen["color"] == tuple(round(c, 2) for c in ink.get("color", ()))
    return same and round(pen["width"], 2) == ink.get("width")


def runs_of(page: pymupdf.Page, inks: dict[str, Ink]) -> dict[str, list[Run]]:
    """The wanted lines on a page, each as the points it goes through."""
    turn = page.rotation_matrix
    found: dict[str, list[Run]] = {name: [] for name in inks}
    for drawn in page.get_drawings():
        if not drawn.get("color"):
            continue
        pen: Pen = {
            "layer": (drawn.get("layer") or "").split("|")[-1],
            "color": tuple(round(c, 2) for c in drawn["color"]),
            "width": drawn.get("width") or 0,
        }
        for name, ink in inks.items():
            if matches(ink, pen):
                # Lines and curves, by the points at their ends.
                ends = [
                    (item[1] * turn, item[-1] * turn) for item in drawn["items"] if item[0] in "lc"
                ]
                found[name] += chained((complex(a.x, -a.y), complex(b.x, -b.y)) for a, b in ends)
                quads = [item[1] for item in drawn["items"] if item[0] == "qu"]
                for quad in quads if ink.get("quads") else []:
                    corners = [p * turn for p in (quad.ul, quad.ur, quad.lr, quad.ll, quad.ul)]
                    found[name].append([complex(p.x, -p.y) for p in corners])
    return found


def chained(pieces: Iterable[tuple[complex, complex]]) -> list[Run]:
    """Pieces joined into runs wherever one starts where the last ended."""
    runs: list[Run] = []
    for a, b in pieces:
        if runs and abs(runs[-1][-1] - a) <= 0.05:
            runs[-1].append(b)
        else:
            runs.append([a, b])
    return runs


def on_plan(run: Run, rows: tuple[float, float]) -> bool:
    """Whether a run is in the plan, or at most just over its edge, not in a legend or profile."""
    top, bottom = rows
    return all(top - 10 < -point.imag < bottom + 10 for point in run)


def solve(here: Complexes, there: Complexes, scale: float) -> tuple[complex, complex]:
    """The turn and shift that best move points on the page to feet, at a known scale."""
    turn = np.sum((there - there.mean()) * np.conj(here - here.mean()))
    turn = turn / abs(turn) * scale
    return complex(turn), complex(there.mean() - turn * here.mean())


def as_complex(points: Sequence[Point] | Floats) -> Complexes:
    pairs = np.asarray(points, float)
    return pairs[:, 0] + 1j * pairs[:, 1]


def as_pairs(points: Complexes) -> Floats:
    return np.column_stack((points.real, points.imag))


def fit(drawing: Drawing, property_lines: list[Run], ground: Floats) -> tuple[complex, complex]:
    """Match a drawing's property lines to points along the tax lots' edges, `ground`."""
    scale = drawing["feet_per_point"]
    page = as_complex([(x, -y) for x, y in (s["page"] for s in drawing["starts"])])
    turn, shift = solve(page, as_complex([s["feet"] for s in drawing["starts"]]), scale)
    top, bottom = drawing["plan_rows"]
    marks = as_complex(np.vstack([dense(as_pairs(np.array(r)), 2) for r in property_lines]))
    marks = marks[(marks.imag < -top) & (marks.imag > -bottom)]
    tree = cKDTree(ground)
    for reach in REACHES:
        far, near = tree.query(as_pairs(turn * marks + shift))
        ok = far < reach
        turn, shift = solve(marks[ok], as_complex(ground[near[ok]]), scale)
    far, _ = tree.query(as_pairs(turn * marks + shift))
    share = float(np.mean(far < 3))
    print(f"  {share:.0%} of property lines within 3 ft, median {np.median(far):.1f} ft")
    if share < GOOD:
        raise RuntimeError(f"page {drawing['page']}: its property lines don't fit the tax lots")
    return turn, shift


def run(inputs: Inputs, out: Path) -> None:
    drawing = load_json(inputs["settings"], Drawing)
    plan = drawing["plan_rows"]
    rows = drawing.get("line_rows", plan)
    with pymupdf.open(inputs["document"] / "document.pdf") as document:
        found = {
            name: [run for run in runs if on_plan(run, plan if name == "lot" else rows)]
            for name, runs in runs_of(document[drawing["page"] - 1], drawing["lines"]).items()
        }
    if missing := [name for name, runs in found.items() if not runs]:
        raise RuntimeError(f"page {drawing['page']} has no lines for {missing}")
    edges = [dense(ring, 3) for lot in lots.load(inputs["lots"]) for ring in lot["rings"]]
    turn, shift = fit(drawing, found.pop("lot"), np.vstack(edges))
    fitted: Fitted = {
        "turn": (turn.real, turn.imag),
        "shift": (shift.real, shift.imag),
        "lines": {
            name: [
                [(round(z.real, 2), round(z.imag, 2)) for z in (turn * p + shift for p in run)]
                for run in runs
            ]
            for name, runs in found.items()
        },
    }
    (out / "fitted.json").write_text(json.dumps(fitted))


def load(folder: Path) -> Fitted:
    return load_json(folder / "fitted.json", Fitted)


def to_feet(fitted: Fitted, page: Sequence[Point]) -> Floats:
    """Feet of points on the page, given in points from its top left."""
    points = as_complex([(x, -y) for x, y in page])
    return as_pairs(complex(*fitted["turn"]) * points + complex(*fitted["shift"]))

"""The 2022 study's IBX tracks, where the DEIS maps draw none."""

import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from shapely import LineString

from ibx_deis.cache import Inputs
from ibx_deis.drawings import fit
from ibx_deis.geometry import Floats, Layers, load_affine, load_sheet_map, rings, shape_of
from ibx_deis.mapdata import Point, Shape

TITLE = (
    "The Draft EIS maps leave out IBX tracks here, "
    "so these come from the MTA's 2022 planning study. "
    "That study is older, so the Draft EIS design may differ. "
    "Position was lined up using property lines."
)
TRACKS = ("ibx", "ibx2")
# In map pixels.
REACH = 14  # DEIS ink this close, about 22 feet, counts as the same track
SHORTEST = 45  # shorter breaks are only dashes, or marks over the line
APART = 30  # closer than this all along, the DEIS does draw a track there, only a little to a side
BREAK = 60  # a longer jump than this between points is a gap between sheets
STEP = 4


def joined(runs: list[Floats]) -> list[Floats]:
    """One line for each stretch, from west to east, since sheets overlap and draw dashes."""
    points = np.vstack([np.array(LineString(run).segmentize(3).coords) for run in runs])
    points = points[np.argsort(points[:, 0])]
    which = np.digitize(points[:, 0], np.arange(points[0, 0], points[-1, 0], STEP))
    line = np.array([np.median(points[which == i], axis=0) for i in np.unique(which)])
    cuts = np.flatnonzero(np.linalg.norm(np.diff(line, axis=0), axis=1) > BREAK) + 1
    return [part for part in np.split(line, cuts) if len(part) > 3]


def missing_from(drawn: Floats, line: Floats) -> list[Floats]:
    """The parts of a line that aren't near any of the points `drawn`."""
    far, _ = cKDTree(drawn).query(line)
    edges = np.flatnonzero(np.diff([False, *(far > REACH), False]))
    out: list[Floats] = []
    for start, stop in edges.reshape(-1, 2).tolist():
        part = line[max(start - 1, 0) : stop + 1]
        if np.linalg.norm(part[-1] - part[0]) > SHORTEST and far[start:stop].max() > APART:
            out.append(part)
    return out


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    sheet_map = load_sheet_map(inputs["sheet_map"])
    drawn = np.vstack(
        [
            np.array(LineString(np.vstack((ring, ring[:1]))).segmentize(STEP).coords)
            for shape in sheet_map["shapes"]["ibx-tracks"]
            for ring in rings(shape["d"])
            if len(ring) > 1
        ]
    )
    sheets = [fit.load(path) for name, path in sorted(inputs.items()) if name.startswith("study-")]
    shapes: list[Shape] = []
    for track in TRACKS:
        runs: list[list[Point]] = [run for sheet in sheets for run in sheet["lines"][track]]
        for line in joined([affine.to_pixels(run) for run in runs]):
            for part in missing_from(drawn, line):
                shapes.append({**shape_of(part, TITLE), "approximate": True})
    layers: Layers = {"shapes": {"study-tracks": shapes}, "marks": {}}
    (out / "layers.json").write_text(json.dumps(layers))

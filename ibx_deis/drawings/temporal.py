"""The stretch of the line that the Temporal Separation Alternative covers."""

import json
from pathlib import Path
from typing import TypedDict

import numpy as np

from ibx_deis.cache import Inputs
from ibx_deis.existing import rail
from ibx_deis.files import load_json
from ibx_deis.geometry import every, load_affine, spots
from ibx_deis.mapdata import Stretch

STEP = 150  # feet between points


class Settings(TypedDict):
    starts: str
    ends: str
    west: float
    east: float
    south_of: float


def run(inputs: Inputs, out: Path) -> None:
    settings = load_json(inputs["settings"], Settings)
    west, east = settings["west"], settings["east"]
    points = np.vstack([every(line, 20) for line in rail.freight_line(rail.load(inputs["osm"]))])
    points = points[points[:, 1] < settings["south_of"]]
    # The middle of the line's tracks, which run about west to east here.
    line = [
        (left + STEP / 2, float(np.median(points[(x >= left) & (x < left + STEP), 1])))
        for x in [points[:, 0]]
        for left in np.arange(west, east + 1, STEP).tolist()[:-1]
    ]
    line = [(west, line[0][1]), *line, (east, line[-1][1])]
    stretch: Stretch = {
        "line": spots(load_affine(inputs["affine"]).to_pixels(line)),
        "starts": settings["starts"],
        "ends": settings["ends"],
    }
    (out / "temporal-separation.json").write_text(json.dumps(stretch))

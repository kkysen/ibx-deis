"""The points of interest near the line."""

import json
from pathlib import Path
from typing import get_args

import numpy as np
from scipy.spatial import cKDTree

from ibx_deis.files import load_json
from ibx_deis.geometry import (
    Affine,
    Floats,
    Layers,
    load_affine,
    load_registration,
    on_page,
    page_size,
    spot,
)
from ibx_deis.mapdata import Mark, MarkLayer, PlaceKind, Point
from ibx_deis.sources import places
from ibx_deis.step import Inputs

NEAR = 5280  # feet from the freight line
LAYERS: dict[PlaceKind, MarkLayer] = {
    "ferry": "places-ferry",
    "hospital": "places-hospital",
    "college": "places-college",
    "library": "places-library",
    "museum": "places-museum",
    "shopping": "places-shopping",
}


def near(
    found: list[places.Place], line: Floats, affine: Affine, size: tuple[int, int]
) -> dict[MarkLayer, list[Mark]]:
    """Marks for the places that are close to the line, given in map pixels, and on the page."""
    tree = cKDTree(line)
    marks: dict[MarkLayer, list[Mark]] = {LAYERS[k]: [] for k in get_args(PlaceKind.__value__)}
    for place in found:
        at = affine.to_pixels(np.array(place["xy"]))
        far, _ = tree.query(at)
        if far * affine.feet_per_pixel < NEAR and on_page(spot(at), size):
            marks[LAYERS[place["kind"]]].append({"at": spot(at), "title": place["name"]})
    return marks


def run(inputs: Inputs, out: Path) -> None:
    line = np.array(load_json(inputs["corridor"] / "corridor.json", list[Point]))
    size = page_size(load_registration(inputs["registration"]))
    marks = near(places.load(inputs["places"]), line, load_affine(inputs["affine"]), size)
    layers: Layers = {"shapes": {}, "marks": marks}
    (out / "layers.json").write_text(json.dumps(layers, ensure_ascii=False))

"""The freight line's customers and sidings, from Table 12 of the MTA's 2022 study.

The table says how far each is from a bridge, so that is measured along the line from the street.
"""

import json
from pathlib import Path
from typing import Literal, TypedDict

import numpy as np
from shapely import LineString, MultiLineString, union_all

from ibx_deis.existing import rail
from ibx_deis.files import load_toml
from ibx_deis.geometry import Floats, Layers, every, load_affine, spot
from ibx_deis.mapdata import Mark
from ibx_deis.sources.osm import Way
from ibx_deis.step import Inputs

ONWARD = (0.5, 0.87)  # roughly how the line goes, from Bay Ridge to Fresh Pond
NEARBY = 500  # feet of track to tell its direction from
BESIDE = 80  # feet from the tracks to the symbol


class Customer(TypedDict):
    number: int
    title: str
    streets: list[str]  # it's halfway between these, if there are two
    along: float  # feet from there, toward Fresh Pond
    side: Literal["left", "right", "on"]  # of the line, facing Fresh Pond


class Customers(TypedDict):
    customer: list[Customer]


def crossing(line: MultiLineString, streets: list[Floats]) -> Floats:
    """The middle of where a street crosses the line's tracks."""
    met = union_all([LineString(street) for street in streets]).intersection(line)
    if met.is_empty:
        raise ValueError("the street doesn't cross the line")
    return np.array(met.centroid.coords[0])


def beside(track: Floats, start: Floats, along: float, side: float) -> Floats:
    """The point some feet along the tracks from a start, and then some feet to the left of them."""
    at = start
    ahead = np.array(ONWARD)
    step = 50.0
    left = abs(along)
    while True:
        close = track[np.linalg.norm(track - at, axis=1) < NEARBY]
        middle = close.mean(axis=0)
        _, _, axes = np.linalg.svd(close - middle, full_matrices=False)
        ahead = axes[0] * np.sign(axes[0] @ ahead)
        at = middle + ahead * ((at - middle) @ ahead)
        if left <= 0:
            return at + side * np.array([-ahead[1], ahead[0]])
        at = at + ahead * np.sign(along) * min(step, left)
        left -= step


def marks(customers: list[Customer], ways: list[Way]) -> list[tuple[Customer, Floats]]:
    """Where each is, in feet."""
    lines = rail.freight_line(ways)
    whole = MultiLineString(lines)
    track = np.vstack([every(line, 25, end=True) for line in lines])
    sides = {"left": BESIDE, "right": -BESIDE, "on": 0}
    return [
        (
            each,
            beside(
                track,
                np.mean([crossing(whole, rail.streets(ways, s)) for s in each["streets"]], axis=0),
                each["along"],
                sides[each["side"]],
            ),
        )
        for each in customers
    ]


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    customers = load_toml(inputs["customers"], Customers)["customer"]
    placed: list[Mark] = [
        {
            "at": spot(affine.to_pixels(at)),
            "label": str(each["number"]),
            "title": each["title"],
            "approximate": True,
        }
        for each, at in marks(customers, rail.load(inputs["osm"]))
    ]
    layers: Layers = {"shapes": {}, "marks": {"freight-customers": placed}}
    (out / "layers.json").write_text(json.dumps(layers, ensure_ascii=False))

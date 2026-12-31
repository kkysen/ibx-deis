"""The freight line's customers and sidings, from Table 12 of the MTA's 2022 study.

Their tracks are from OpenStreetMap, if it has them.
The table says how far each is from a bridge,
so the others are only marked, by measuring along the line from the street.
"""

import json
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

import numpy as np
from shapely import LineString, MultiLineString, union_all

from ibx_deis.existing import rail
from ibx_deis.files import load_toml
from ibx_deis.geometry import (
    Floats,
    Layers,
    every,
    joined_lines,
    load_affine,
    shape_of,
    spot,
)
from ibx_deis.mapdata import Mark, Shape
from ibx_deis.sources.osm import Way
from ibx_deis.step import Inputs

ONWARD = (0.5, 0.87)  # roughly how the line goes, from Bay Ridge to Fresh Pond
NEARBY = 500  # feet of track to tell its direction from
BESIDE = 80  # feet from the tracks to the symbol
MAPPED = "The track drawn on the map is where OpenStreetMap has it."
UNMAPPED = (
    "The dashed circle only shows about where this is, as OpenStreetMap doesn't have the track."
)


class Customer(TypedDict):
    number: int
    name: str
    about: str
    streets: list[str]  # it's halfway between these, if there are two
    along: float  # feet from there, toward Fresh Pond
    side: Literal["left", "right", "on"]  # of the line, facing Fresh Pond
    tracks: NotRequired[list[int]]  # in OpenStreetMap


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


def tracks_of(ways: list[Way], ids: list[int]) -> list[Floats]:
    found = {way["id"]: np.array(way["xy"]) for way in ways if way["kind"] == "track"}
    missing = [each for each in ids if each not in found]
    if missing:
        raise ValueError(f"OpenStreetMap doesn't have the tracks {missing} anymore")
    return [found[each] for each in ids]


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    customers = load_toml(inputs["customers"], Customers)["customer"]
    ways = rail.load(inputs["osm"])
    placed: list[Mark] = []
    tracks: list[Shape] = []
    for each, at in marks(customers, ways):
        title = f"{each['name']}: {each['about']}"
        if "tracks" in each:
            lines = [LineString(affine.to_pixels(line)) for line in tracks_of(ways, each["tracks"])]
            joined = joined_lines(MultiLineString(lines))
            tracks += [shape_of(np.array(line.coords), f"{title} {MAPPED}") for line in joined]
            longest = max(joined, key=lambda line: line.length)
            middle = longest.interpolate(0.5, normalized=True)
            placed.append(
                {
                    "at": spot(np.array((middle.x, middle.y))),
                    "label": each["name"],
                    "title": f"{title} {MAPPED}",
                }
            )
        else:
            placed.append(
                {
                    "at": spot(affine.to_pixels(at)),
                    "label": each["name"],
                    "title": f"{title} {UNMAPPED}",
                    "approximate": True,
                }
            )
    layers: Layers = {
        "shapes": {"freight-sidings": tracks},
        "marks": {"freight-customers": placed},
    }
    (out / "layers.json").write_text(json.dumps(layers, ensure_ascii=False))

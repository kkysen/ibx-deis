"""The freight line that the IBX follows, and the streets that cross it, from OpenStreetMap."""

import json
from pathlib import Path
from typing import TypedDict

import numpy as np
from shapely import LineString

from ibx_deis.cache import Inputs
from ibx_deis.files import load_json
from ibx_deis.geometry import Floats, every, load_affine, spots
from ibx_deis.sources.osm import Way

NAMES = ("Bay Ridge", "Fremont")  # its parts: the Bay Ridge Branch and the Fremont Secondary


class OsmRail(TypedDict):
    ways: list[Way]


def load(folder: Path) -> list[Way]:
    return load_json(folder / "osm-rail.json", OsmRail)["ways"]


def freight_line(ways: list[Way]) -> list[LineString]:
    """Its tracks, in feet."""
    return [
        LineString(way["xy"])
        for way in ways
        if way["kind"] == "track" and any(n in way["tags"].get("name", "") for n in NAMES)
    ]


def streets(ways: list[Way], name: str) -> list[Floats]:
    return [
        np.array(way["xy"])
        for way in ways
        if way["kind"] == "street" and way["tags"]["name"] == name
    ]


def run_corridor(inputs: Inputs, out: Path) -> None:
    """Points along the freight line, in map pixels."""
    affine = load_affine(inputs["affine"])
    points = [every(line, 25, end=True) for line in freight_line(load(inputs["osm"]))]
    (out / "corridor.json").write_text(json.dumps(spots(affine.to_pixels(np.vstack(points)))))

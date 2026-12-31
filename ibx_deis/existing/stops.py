"""Existing subway and LIRR stations, and the subway's entrances."""

import csv
import json
from pathlib import Path

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

from ibx_deis.existing import app
from ibx_deis.files import load_json
from ibx_deis.geometry import (
    Floats,
    Layers,
    load_affine,
    load_registration,
    on_page,
    page_size,
    spots,
)
from ibx_deis.mapdata import Mark, MarkLayer, Stop
from ibx_deis.sources.osm import LirrStation
from ibx_deis.step import Inputs

SAME = 40  # feet: how close the app's entrance has to be to be the same one


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as lines:
        return list(csv.DictReader(lines))


def feet(found: list[dict[str, str]], prefix: str) -> Floats:
    lon = [float(row[f"{prefix}_longitude"]) for row in found]
    lat = [float(row[f"{prefix}_latitude"]) for row in found]
    turn = Transformer.from_crs(4326, 2263, always_xy=True)
    return np.column_stack(turn.transform(lon, lat))


def run_stops(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    size = page_size(load_registration(inputs["registration"]))
    subway = rows(inputs["stations"] / "stations.csv")
    lirr = load_json(inputs["osm"] / "lirr-stations.json", list[LirrStation])
    stops: list[Stop] = []
    for row, at in zip(subway, spots(affine.to_pixels(feet(subway, "gtfs"))), strict=True):
        if on_page(at, size):
            routes = row["daytime_routes"].split()
            name = row["stop_name"]
            stops.append({"name": name, "at": at, "system": "subway", "routes": routes})
    for station in lirr:
        [at] = spots(affine.to_pixels([station["xy"]]))
        if on_page(at, size):
            stops.append({"name": station["name"], "at": at, "system": "lirr", "routes": []})
    (out / "stops.json").write_text(json.dumps(stops))


def corner_of(entrance: app.Entrance) -> str:
    if "corner" not in entrance or "streets" not in entrance:
        return ""
    first, second = entrance["streets"]
    return f", {entrance['corner']} corner of {first} and {second}"


def run_entrances(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    size = page_size(load_registration(inputs["registration"]))
    known = app.load(inputs["app"])["entrances"]
    doors = rows(inputs["stations"] / "entrances.csv")
    places = feet(doors, "entrance")
    far, which = cKDTree([each["at"] for each in known]).query(places)
    marks: dict[MarkLayer, list[Mark]] = {"existing-entrances": [], "existing-elevators": []}
    for i, (door, at) in enumerate(zip(doors, spots(affine.to_pixels(places)), strict=True)):
        if on_page(at, size):
            corner = corner_of(known[which[i]]) if far[i] < SAME else ""
            title = f"{door['stop_name']}: {door['entrance_type']}{corner}"
            lift = door["entrance_type"] == "Elevator"
            marks["existing-elevators" if lift else "existing-entrances"].append(
                {"at": at, "title": title, "routes": door["daytime_routes"].split()}
            )
    layers: Layers = {"shapes": {}, "marks": marks}
    (out / "layers.json").write_text(json.dumps(layers))

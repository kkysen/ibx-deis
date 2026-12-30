"""Existing subway and LIRR tracks, platforms, and station outlines.

The subway's come from the MTA app's map, which has tracks only near stations.
OpenStreetMap has the rest, and the LIRR.
"""

import json
from pathlib import Path
from typing import Literal

import numpy as np
from shapely import LineString, Polygon, box, prepare
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from ibx_deis.cache import Inputs
from ibx_deis.existing import app, rail
from ibx_deis.geometry import (
    Affine,
    Floats,
    Layers,
    joined_lines,
    load_affine,
    load_registration,
    page_size,
    shape_of,
    touches_page,
)
from ibx_deis.mapdata import Shape, ShapeLayer
from ibx_deis.sources.osm import Way

type Lines = list[LineString]
type System = Literal["subway", "lirr"]

NEAR = 16  # map pixels: tracks this close to each other are the same one
ABOVE_NEAR = 6  # how close an OpenStreetMap track has to be to say that the app's is above ground
SHORTEST = 30  # map pixels, of OpenStreetMap track that the app is missing


def is_path(tags: dict[str, str]) -> bool:
    """PATH to New Jersey, which OpenStreetMap calls a subway too."""
    who = " ".join(tags.get(key, "") for key in ("operator", "network", "name"))
    return "PATH" in who.split() or "Port Authority" in who


def system(tags: dict[str, str]) -> System | None:
    if tags.get("railway") == "subway" or tags.get("subway") == "yes":
        return "subway"
    owners = (tags.get("operator", ""), tags.get("network", ""))
    if "Long Island Rail Road" in owners and tags.get("electrified", "rail") != "no":
        return "lirr"
    return None


def is_under(tags: dict[str, str]) -> bool:
    return tags.get("tunnel") in {"yes", "covered"} or tags.get("layer", "0").startswith("-")


def line_shapes(lines: Lines, title: str = "") -> list[Shape]:
    return [shape_of(np.array(line.coords), title) for line in lines]


def subway_tracks(
    tracks: list[app.Track], affine: Affine, size: tuple[int, int], above: Lines, below: Lines
) -> tuple[list[Shape], list[Shape]]:
    """The app's tracks, with OpenStreetMap's where it has none, above ground and under it.

    OpenStreetMap also says which of the app's are underground.
    """
    out_above: list[Shape] = []
    out_below: list[Shape] = []
    page = box(0, 0, *size)
    under = unary_union([line.buffer(NEAR, quad_segs=2) for line in below]).difference(
        unary_union([line.buffer(ABOVE_NEAR, quad_segs=2) for line in above])
    )
    covered: list[BaseGeometry] = []
    for track in tracks:
        line = LineString(affine.to_pixels(track["line"]))
        if line.intersects(page):
            covered.append(line.buffer(NEAR, quad_segs=2))
            title = f"Track {track['route']}"
            for out, part in (
                (out_below, line.intersection(under)),
                (out_above, line.difference(under)),
            ):
                out += line_shapes([p for p in joined_lines(part) if p.length > 1], title)
    near = unary_union(covered)
    prepare(near)
    for out, lines in ((out_above, above), (out_below, below)):
        for line in lines:
            parts = joined_lines(line.difference(near))
            out += line_shapes([p for p in parts if p.length > SHORTEST])
    return out_above, out_below


def outlines(found: list[app.Outline], affine: Affine) -> list[tuple[str, Floats]]:
    return [(each["name"], affine.to_pixels(each["outline"])) for each in found]


def is_rail_platform(way: Way) -> bool:
    tags = way["tags"]
    kept = tags.get("railway") == "platform" or tags.get("subway") or tags.get("train")
    return way["kind"] == "platform" and way["xy"][0] == way["xy"][-1] and bool(kept)


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    size = page_size(load_registration(inputs["registration"]))
    known = app.load(inputs["app"])
    shapes: dict[ShapeLayer, list[Shape]] = {"existing-lirr": [], "existing-lirr-under": []}
    subway: dict[bool, Lines] = {False: [], True: []}

    platforms = outlines(known["platforms"], affine)
    taken = unary_union([Polygon(points).buffer(5) for _, points in platforms])
    drawn: list[Shape] = []
    for way in rail.load(inputs["osm"]):
        points, tags = affine.to_pixels(way["xy"]), way["tags"]
        if way["kind"] == "street" or is_path(tags) or not touches_page(points, size):
            continue
        name = tags.get("name", "")
        if way["kind"] == "track":
            owner, under = system(tags), is_under(tags)
            if owner == "subway":
                subway[under].append(LineString(points))
            elif owner == "lirr":
                closed = way["xy"][0] == way["xy"][-1]
                ends = points[:-1] if closed else points
                layer: ShapeLayer = "existing-lirr-under" if under else "existing-lirr"
                shapes[layer].append(shape_of(ends, name, close=closed))
        elif is_rail_platform(way):
            spot = Polygon(points).buffer(0)
            # LIRR platforms cross over some of the subway's.
            if spot.intersection(taken).area < 0.25 * spot.area:
                drawn.append(shape_of(points[:-1], name, close=True))
    drawn += [shape_of(points, name, close=True) for name, points in platforms]
    shapes["existing-platforms"] = drawn
    shapes["existing-boxes"] = [
        shape_of(points, name, close=True) for name, points in outlines(known["stations"], affine)
    ]
    above, below = subway_tracks(known["tracks"], affine, size, subway[False], subway[True])
    shapes["existing-subway"], shapes["existing-subway-under"] = above, below
    layers: Layers = {"shapes": shapes, "marks": {}}
    (out / "layers.json").write_text(json.dumps(layers))

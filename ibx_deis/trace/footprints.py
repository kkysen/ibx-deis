"""Draw the DEIS's buildings with their surveyed footprints.

The DEIS maps and OpenStreetMap both have New York City's own building footprints,
so a traced building's real outline is nearly always there, to the inch.
One that has none, such as a building that is gone, keeps its traced outline.
"""

import json
from collections.abc import Iterator, Sequence
from pathlib import Path

import numpy as np
import osmium
import osmium.filter
import osmium.osm
from shapely import (
    Polygon,
    STRtree,
    affinity,
    get_parts,
    make_valid,
    unary_union,
)
from shapely.geometry.base import BaseGeometry

from ibx_deis.geometry import Floats, load_affine, load_sheet_map, path_data
from ibx_deis.mapdata import Shape
from ibx_deis.sources.osm import to_feet, within
from ibx_deis.step import Inputs
from ibx_deis.trace.cover import BLACK, MARGIN, polygon_of, symbols

INSIDE = 0.7  # the least of a traced building that has to be inside its footprint
FILLED = 0.55  # the least of a footprint that the traced buildings in it have to fill
SLIVER = 3.0  # pixels: half the width of the widest gap between a building and its footprint
WALLED = 0.7  # the least of a small building's walls that has to be drawn
LEAST = 12.0  # pixels: the least of a building that has to show
FAR = 7.0  # pixels: the most that a footprint is moved to where the DEIS drew it
BETTER = 0.04  # how much more of the two has to overlap for moving it to be worth it


def footprints(extract: Path) -> Iterator[Floats]:
    """The outline of every building near the IBX, in feet."""
    ways = (
        osmium.FileProcessor(str(extract), osmium.osm.NODE | osmium.osm.WAY)
        .with_locations()
        .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
        .with_filter(osmium.filter.KeyFilter("building"))
    )
    for way in ways:
        if not isinstance(way, osmium.osm.Way) or len(way.nodes) < 4:
            continue
        first = way.nodes[0].location
        if first.valid() and within(first.lon, first.lat):
            places = [node.location for node in way.nodes if node.location.valid()]
            yield np.array(to_feet([(place.lon, place.lat) for place in places]))


def alike(a: BaseGeometry, b: BaseGeometry) -> float:
    """How much of two shapes is in both."""
    shared = a.intersection(b).area
    return shared / max(a.area + b.area - shared, 1e-9)


def moved(footprint: BaseGeometry, traced: BaseGeometry) -> BaseGeometry:
    """The footprint where the DEIS drew it, which is a few feet off in some places."""
    dx = traced.centroid.x - footprint.centroid.x
    dy = traced.centroid.y - footprint.centroid.y
    if np.hypot(dx, dy) > FAR:
        return footprint
    there = affinity.translate(footprint, dx, dy)
    return there if alike(there, traced) > alike(footprint, traced) + BETTER else footprint


def real(
    traced: list[Shape], known: list[Polygon], over: BaseGeometry
) -> tuple[list[Shape], set[int]]:
    """The footprints that the traced buildings fill, and what is left of the traced ones.

    It also returns which of the known footprints those are.

    One traced building can cover many footprints, since symbols drawn over the walls
    between row houses join them.
    """
    drawn = [
        make_valid(polygon_of(shape["d"]).buffer(MARGIN, join_style="mitre")) for shape in traced
    ]
    hiding = STRtree(get_parts(over))
    touching: dict[int, list[int]] = {}
    for i, j in STRtree(known).query(drawn, predicate="intersects").T.tolist():
        touching.setdefault(j, []).append(i)
    covers: dict[int, list[Polygon]] = {}
    out: list[Shape] = []
    used: set[int] = set()
    for j, those in touching.items():
        there = known[j]
        for hides in hiding.query(there, predicate="intersects").tolist():
            there = there.difference(hiding.geometries[hides])
        filled = unary_union([drawn[i] for i in those])
        if filled.intersection(there).area < max(FILLED * there.area, LEAST):
            continue
        used.add(j)
        for i in those:
            covers.setdefault(i, []).append(known[j])
        # Only a traced building that is this one alone shows where the DEIS drew it.
        alone = [i for i in those if drawn[i].intersection(known[j]).area > INSIDE * drawn[i].area]
        out.append(
            {"d": outline_of(moved(known[j], drawn[alone[0]]) if len(alone) == 1 else known[j])}
        )
    for i, building in enumerate(drawn):
        rest = building
        if i in covers:
            rest = building.difference(unary_union(covers[i]).buffer(MARGIN))
            # Slivers along the walls are only the two not lining up.
            rest = rest.buffer(-SLIVER).buffer(SLIVER, join_style="mitre")
        if rest.area > (LEAST if i in covers else 0):
            out.append({"d": outline_of(rest)})
    return out, used


def walled(known: Sequence[Polygon], black: Sequence[Shape]) -> list[Shape]:
    """The footprints whose walls the DEIS drew, but that are too small for their inside to show."""
    walls = [polygon_of(shape["d"]).buffer(MARGIN) for shape in black]
    crossed: dict[int, list[BaseGeometry]] = {}
    for i, j in STRtree(known).query(walls, predicate="intersects").T.tolist():
        crossed.setdefault(j, []).append(walls[i])
    out: list[Shape] = []
    for j, those in crossed.items():
        edge = known[j].exterior
        if edge.intersection(unary_union(those)).length > WALLED * edge.length:
            out.append({"d": outline_of(known[j])})
    return out


def outline_of(shape: BaseGeometry) -> str:
    return "".join(
        path_data(np.array(ring.coords)[:-1, :2], close=True)
        for part in get_parts(shape)
        if isinstance(part, Polygon)
        for ring in (part.exterior, *part.interiors)
    )


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    sheet_map = load_sheet_map(inputs["sheet_map"])
    traced = sheet_map["shapes"]["buildings"]
    known = [
        Polygon(affine.to_pixels(each))
        for each in footprints(inputs["extract"] / "new-york.osm.pbf")
    ]
    known = [each for each in known if each.is_valid]
    shapes, used = real(traced, known, symbols(sheet_map))
    black = [shape for name in BLACK for shape in sheet_map["shapes"].get(name, [])]
    shapes += walled([each for j, each in enumerate(known) if j not in used], black)
    print(f"  {len(traced)} traced buildings became {len(shapes)}")
    (out / "buildings.json").write_text(json.dumps(shapes))

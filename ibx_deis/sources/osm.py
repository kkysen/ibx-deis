"""Rail tracks, platforms, stations, and streets near the IBX, from OpenStreetMap, in feet.

Coordinates are EPSG:2263, the New York State Plane.
"""

import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal, TypedDict

import osmium
import osmium.filter
import osmium.osm
from pyproj import Transformer

from ibx_deis.cache import Inputs

type WayKind = Literal["track", "platform", "platform_edge", "station", "street"]

WEST, SOUTH, EAST, NORTH = -74.05, 40.59, -73.84, 40.77
RAIL = {"subway", "rail", "light_rail"}
STREETS = {
    "primary",
    "secondary",
    "tertiary",
    "residential",
    "unclassified",
    "trunk",
    "motorway",
}
KEYS = ("railway", "public_transport", "building", "highway", "area:railway", "station")


class Way(TypedDict):
    kind: WayKind
    id: int
    tags: dict[str, str]
    xy: list[tuple[float, float]]


class LirrStation(TypedDict):
    name: str
    xy: tuple[float, float]


def kind_of(tags: dict[str, str]) -> WayKind | None:
    railway = tags.get("railway", "")
    transport = tags.get("public_transport")
    if railway in RAIL:
        return "track"
    on_foot = "bus" not in tags and "highway" not in tags
    if railway == "platform" or (transport == "platform" and on_foot):
        return "platform"
    if railway == "platform_edge":
        return "platform_edge"
    if railway == "station" or transport == "station" or tags.get("building") == "train_station":
        return "station"
    return "street" if tags.get("highway") in STREETS else None


def within(lon: float, lat: float) -> bool:
    return WEST < lon < EAST and SOUTH < lat < NORTH


def is_lirr(tags: dict[str, str]) -> bool:
    who = f"{tags.get('operator', '')} {tags.get('network', '')}"
    return "Long Island" in who or "LIRR" in who


def to_feet(spots: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    turn = Transformer.from_crs(4326, 2263, always_xy=True)
    return [turn.transform(lon, lat) for lon, lat in spots]


def ways_in(extract: Path) -> list[Way]:
    """Every way of a kind that's wanted, cut down to its points in the area."""
    found: list[tuple[WayKind, int, dict[str, str], list[int]]] = []
    ways = osmium.FileProcessor(str(extract), osmium.osm.WAY)
    for item in ways.with_filter(osmium.filter.KeyFilter(*KEYS)):
        if not isinstance(item, osmium.osm.Way):
            continue
        tags = {tag.k: tag.v for tag in item.tags}
        kind = kind_of(tags)
        if kind is not None:
            kept = {"name": tags.get("name", "")} if kind == "street" else tags
            found.append((kind, item.id, kept, [node.ref for node in item.nodes]))
    places = places_of(extract, {ref for *_, refs in found for ref in refs})
    out: list[Way] = []
    for kind, ident, tags, refs in found:
        spots = [places[ref] for ref in refs if ref in places]
        if len(spots) >= 2:
            feet = [(round(x, 2), round(y, 2)) for x, y in to_feet(spots)]
            out.append({"kind": kind, "id": ident, "tags": tags, "xy": feet})
    return out


def places_of(extract: Path, wanted: Iterable[int]) -> dict[int, tuple[float, float]]:
    nodes = osmium.FileProcessor(str(extract), osmium.osm.NODE)
    places: dict[int, tuple[float, float]] = {}
    for node in nodes.with_filter(osmium.filter.IdFilter(wanted)):
        if isinstance(node, osmium.osm.Node) and within(node.location.lon, node.location.lat):
            places[node.id] = (node.location.lon, node.location.lat)
    return places


def lirr_stations_in(extract: Path) -> list[LirrStation]:
    nodes = osmium.FileProcessor(str(extract), osmium.osm.NODE)
    out: list[LirrStation] = []
    for node in nodes.with_filter(osmium.filter.KeyFilter("railway")):
        if not isinstance(node, osmium.osm.Node):
            continue
        tags = {tag.k: tag.v for tag in node.tags}
        lon, lat = node.location.lon, node.location.lat
        if tags["railway"] in {"station", "halt"} and is_lirr(tags) and within(lon, lat):
            [spot] = to_feet([(lon, lat)])
            out.append({"name": tags.get("name", ""), "xy": spot})
    return out


def run(inputs: Inputs, out: Path) -> None:
    extract = inputs["extract"] / "new-york.osm.pbf"
    (out / "osm-rail.json").write_text(json.dumps({"ways": ways_in(extract)}))
    (out / "lirr-stations.json").write_text(json.dumps(lirr_stations_in(extract)))

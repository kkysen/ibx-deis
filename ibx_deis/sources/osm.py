"""Rail tracks, platforms, stations, streets, and buildings near the IBX, from OpenStreetMap.

Coordinates are in feet, in EPSG:2263, the New York State Plane.
The extract is of the whole state, so what's far away is dropped as early as it can be.
"""

import json
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Literal, NamedTuple, TypedDict

import numpy as np
from pyproj import Transformer

from ibx_deis.geometry import Floats
from ibx_deis.sources.pbf import (
    Nodes,
    Ways,
    Which,
    Whole,
    blocks,
    numbers_in,
    running_totals,
    runs_in,
    ways_of,
)
from ibx_deis.step import Inputs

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
KINDS = (b"railway", b"public_transport", b"highway")  # the keys that say what a way is
IDS, LATS, LONS, TAGS = 1, 8, 9, 10  # the fields of a group of nodes
PLACES = 7  # digits of a degree that OpenStreetMap keeps
BUILDINGS = "buildings.npz"
FAR = 0.05  # degrees: farther than any one way reaches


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


def within(lons: Floats, lats: Floats, margin: float = 0) -> Which:
    east = (lons > WEST - margin) & (lons < EAST + margin)
    return east & (lats > SOUTH - margin) & (lats < NORTH + margin)


def is_lirr(tags: dict[str, str]) -> bool:
    who = f"{tags.get('operator', '')} {tags.get('network', '')}"
    return "Long Island" in who or "LIRR" in who


@cache
def transformer() -> Transformer:
    """Kept, as making one takes milliseconds."""
    return Transformer.from_crs(4326, 2263, always_xy=True)


class Places:
    """Where the nodes nearby are, by their ids."""

    def __init__(self, nodes: Sequence[Nodes]) -> None:
        self.nodes = Nodes(*(np.concatenate(column) for column in zip(*nodes, strict=True)))

    def known(self, ids: Whole) -> tuple[Which, Whole]:
        """Which of some nodes are nearby, and where those are in the arrays."""
        at = np.searchsorted(self.nodes.ids, ids)
        at[at == len(self.nodes.ids)] = 0
        found = self.nodes.ids[at] == ids
        return found, at[found]


class Buildings(NamedTuple):
    points: Floats  # in feet, those of each building after the last one's
    whose: Whole  # the number of the building that each point is of


def load_buildings(folder: Path) -> Buildings:
    with np.load(folder / BUILDINGS) as saved:
        sizes = saved["sizes"]
        return Buildings(saved["points"], np.repeat(np.arange(len(sizes)), sizes))


class Found(NamedTuple):
    """A way that isn't only a building."""

    number: int  # among all that were kept
    id: int
    kind: WayKind
    tags: dict[str, str]


@dataclass
class Kept:
    """The ways that are wanted, whose nodes are all looked up together at the end."""

    refs: list[Whole] = field(default_factory=list)
    sizes: list[Whole] = field(default_factory=list)
    building: list[Which] = field(default_factory=list)  # whether each way is one
    found: list[Found] = field(default_factory=list)
    count: int = 0

    def add(self, ways: Ways, strings: Sequence[bytes]) -> None:
        """Keep those of some ways that are of a kind that's wanted, or are buildings."""
        keys, tagged = runs_in(ways.raw, ways.keys)
        values, _ = runs_in(ways.raw, ways.values)
        whose = np.repeat(np.arange(len(ways.ids)), tagged)
        # A string is only once in a block's list, so a key is one number.
        number = {string: i for i, string in enumerate(strings)}
        built = np.zeros(len(ways.ids), np.bool_)
        building = keys == number.get(b"building", -1)
        built[whose[building]] = True
        # Nearly all are buildings and nothing else, whose other tags don't matter.
        other = np.isin(keys, [number.get(key, -1) for key in KINDS])
        other |= building & (values == number.get(b"train_station", -1))
        first = np.cumsum(tagged) - tagged
        kinds: dict[int, tuple[WayKind, dict[str, str]]] = {}
        for i in np.unique(whose[other]).tolist():
            part = slice(int(first[i]), int(first[i] + tagged[i]))
            pairs = zip(keys[part].tolist(), values[part].tolist(), strict=True)
            tags = {strings[k].decode(): strings[v].decode() for k, v in pairs}
            kind = kind_of(tags)
            if kind is not None:
                kinds[i] = kind, tags
        wanted = built.copy()
        wanted[list(kinds)] = True
        numbers = self.count + np.cumsum(wanted) - 1
        self.found += [Found(int(numbers[i]), int(ways.ids[i]), *kinds[i]) for i in sorted(kinds)]
        refs, sizes = ways.where(wanted).nodes()
        self.refs.append(refs)
        self.sizes.append(sizes)
        self.building.append(built[wanted])
        self.count += len(sizes)

    def placed(self, places: Places) -> tuple[list[Way], Buildings]:
        """The ways, cut down to their points in the area, and the buildings that start in it."""
        known, at = places.known(np.concatenate(self.refs))
        lons, lats = places.nodes.lons[at], places.nodes.lats[at]
        feet = np.full((len(known), 2), np.nan)
        feet[known] = np.column_stack(transformer().transform(lons, lats))
        inside = np.zeros(len(known), np.bool_)
        inside[known] = within(lons, lats)

        sizes = np.concatenate(self.sizes)
        starts = np.concatenate(([0], np.cumsum(sizes)))
        out: list[Way] = []
        for i, id_, kind, tags in self.found:
            part = slice(int(starts[i]), int(starts[i + 1]))
            here = feet[part][inside[part]].tolist()
            if len(here) >= 2:
                kept = {"name": tags.get("name", "")} if kind == "street" else tags
                xy = [(round(x, 2), round(y, 2)) for x, y in here]
                out.append({"kind": kind, "id": id_, "tags": kept, "xy": xy})
        whole = np.logical_and.reduceat(known, starts[:-1])
        building = np.concatenate(self.building) & whole & (sizes >= 4) & inside[starts[:-1]]
        count = np.count_nonzero(building)
        whose = np.repeat(np.arange(count), sizes[building])
        return out, Buildings(feet[np.repeat(building, sizes)], whose)


def lirr_stations(
    data: bytes, strings: Sequence[bytes], lons: Floats, lats: Floats, inside: Which
) -> Iterator[LirrStation]:
    """The LIRR's stations among some nodes, from all of the nodes' tags.

    Each node's tags are the numbers of a key and a value after another, and then a zero.
    """
    railway = strings.index(b"railway") if b"railway" in strings else None
    if railway is None:
        return
    numbers, _ = numbers_in(np.frombuffer(data, np.uint8))
    stops = [i for i, string in enumerate(strings) if string in (b"station", b"halt")]
    ends = np.flatnonzero(numbers == 0)
    tagged = np.flatnonzero((numbers[:-1] == railway) & np.isin(numbers[1:], stops))
    for i in np.unique(np.searchsorted(ends, tagged)).tolist():
        pairs = numbers[ends[i - 1] + 1 if i else 0 : ends[i]].tolist()
        tags = {
            strings[k].decode(): strings[v].decode()
            for k, v in zip(pairs[::2], pairs[1::2], strict=True)
        }
        if (
            tags.get("railway") in {"station", "halt"}
            and is_lirr(tags)
            and within(lons[i], lats[i])
        ):
            x, y = transformer().transform(round(lons[i], PLACES), round(lats[i], PLACES))
            yield {"name": tags.get("name", ""), "xy": (x, y)}


def run(inputs: Inputs, out: Path) -> None:
    stations: list[LirrStation] = []
    nodes: list[Nodes] = []
    places: Places | None = None
    kept = Kept()
    for block in blocks(inputs["extract"] / "new-york.osm.pbf"):
        for group in block.nodes:
            if places is not None:
                raise ValueError("a node after the ways")
            lons = running_totals(group[LONS]).astype(np.float64) * block.size
            lats = running_totals(group[LATS]).astype(np.float64) * block.size
            near = within(lons, lats, FAR)
            if near.any():
                ids = running_totals(group[IDS])
                nodes.append(Nodes(ids[near], lons[near], lats[near]))
                inside = within(lons, lats)
                tags = group.get(TAGS, b"")
                stations += lirr_stations(tags, block.strings, lons, lats, inside)
        for data in block.ways:
            if places is None:
                places = Places(nodes)
                nodes.clear()  # there are millions
            ways = ways_of(data)
            # A way that reaches the area has its first node nearby.
            near = places.known(ways.first_nodes())[0]
            if near.any():
                kept.add(ways.where(near), block.strings)
    if places is None:
        raise ValueError("no ways in the extract")
    ways, buildings = kept.placed(places)
    (out / "osm-rail.json").write_text(json.dumps({"ways": ways}))
    (out / "lirr-stations.json").write_text(json.dumps(stations))
    np.savez(out / BUILDINGS, points=buildings.points, sizes=np.bincount(buildings.whose))

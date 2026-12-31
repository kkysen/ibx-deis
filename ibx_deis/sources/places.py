"""Points of interest from OpenStreetMap, such as hospitals and ferry landings, in EPSG:2263 feet.

It's apart from `osm.py`, so that a new kind of place doesn't make everything else run again.
"""

import json
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import TypedDict

import numpy as np

from ibx_deis.files import load_json
from ibx_deis.geometry import Floats
from ibx_deis.mapdata import PlaceKind, Point
from ibx_deis.sources.osm import FAR, IDS, LATS, LONS, TAGS, Places, transformer, within
from ibx_deis.sources.pbf import Nodes, Which, blocks, numbers_in, running_totals, runs_in, ways_of
from ibx_deis.step import Inputs

type Tags = dict[str, str]

KINDS: Mapping[tuple[str, str], PlaceKind] = {
    ("amenity", "ferry_terminal"): "ferry",
    ("amenity", "hospital"): "hospital",
    ("amenity", "college"): "college",
    ("amenity", "university"): "college",
    ("amenity", "library"): "library",
    ("shop", "mall"): "shopping",
    ("tourism", "museum"): "museum",
}
# Tagged as a ferry landing, but the boats carry rail cars.
FREIGHT = ("65th Street Transfer Bridge",)


class Place(TypedDict):
    kind: PlaceKind
    name: str
    xy: Point


def kind_of(tags: Tags) -> PlaceKind | None:
    """What a place is, if it's wanted: one without a name says too little."""
    if tags.get("name") in (None, *FREIGHT):
        return None
    return next((KINDS[pair] for pair in tags.items() if pair in KINDS), None)


def place(tags: Tags, lon: float, lat: float) -> Iterator[Place]:
    kind = kind_of(tags)
    if kind is not None and within(np.array([lon]), np.array([lat]))[0]:
        x, y = transformer().transform(lon, lat)
        yield {"kind": kind, "name": tags["name"], "xy": (round(x, 1), round(y, 1))}


def of_nodes(
    data: bytes, strings: Sequence[bytes], lons: Floats, lats: Floats, near: Which
) -> Iterator[Place]:
    """The places among some nodes. Each one's tags are keys and values in turn, and then a zero."""
    numbers, _ = numbers_in(np.frombuffer(data, np.uint8))
    ends = np.flatnonzero(numbers == 0)
    values = [i for i, string in enumerate(strings) if string.decode() in WANTED]
    for i in np.unique(np.searchsorted(ends, np.flatnonzero(np.isin(numbers, values)))).tolist():
        if near[i]:
            pairs = numbers[ends[i - 1] + 1 if i else 0 : ends[i]].tolist()
            tags = {
                strings[k].decode(): strings[v].decode()
                for k, v in zip(pairs[::2], pairs[1::2], strict=True)
            }
            yield from place(tags, float(lons[i]), float(lats[i]))


def of_ways(group: bytes, strings: Sequence[bytes], places: Places) -> Iterator[Place]:
    """The places that are drawn as an outline, each at the middle of it."""
    ways = ways_of(group)
    ways = ways.where(places.known(ways.first_nodes())[0])
    if not len(ways.ids):
        return
    keys, counts = runs_in(ways.raw, ways.keys)
    values, _ = runs_in(ways.raw, ways.values)
    refs, sizes = ways.nodes()
    tag_ends, ref_ends = np.cumsum(counts), np.cumsum(sizes)
    wanted = [i for i, string in enumerate(strings) if string.decode() in WANTED]
    whose = np.repeat(np.arange(len(counts)), counts)
    for i in np.unique(whose[np.isin(values, wanted)]).tolist():
        part = slice(int(tag_ends[i] - counts[i]), int(tag_ends[i]))
        pairs = zip(keys[part].tolist(), values[part].tolist(), strict=True)
        tags = {strings[k].decode(): strings[v].decode() for k, v in pairs}
        _, at = places.known(refs[int(ref_ends[i] - sizes[i]) : int(ref_ends[i])])
        lons, lats = places.nodes.lons[at], places.nodes.lats[at]
        middle = [float((side.min() + side.max()) / 2) for side in (lons, lats)]
        yield from place(tags, middle[0], middle[1])


WANTED = {value for _, value in KINDS}


def load(folder: Path) -> list[Place]:
    return load_json(folder / "places.json", list[Place])


def run(inputs: Inputs, out: Path) -> None:
    found: list[Place] = []
    nodes: list[Nodes] = []
    places: Places | None = None
    for block in blocks(inputs["extract"] / "new-york.osm.pbf"):
        wanted = any(string.decode() in WANTED for string in block.strings)
        for group in block.nodes:
            lons = running_totals(group[LONS]).astype(np.float64) * block.size
            lats = running_totals(group[LATS]).astype(np.float64) * block.size
            near = within(lons, lats, FAR)
            if near.any():
                nodes.append(Nodes(running_totals(group[IDS])[near], lons[near], lats[near]))
                if wanted:
                    found += of_nodes(group.get(TAGS, b""), block.strings, lons, lats, near)
        if block.ways and places is None:
            places = Places(nodes)
            nodes.clear()
        if places is not None and wanted:
            for data in block.ways:
                found += of_ways(data, block.strings, places)
    (out / "places.json").write_text(json.dumps(found, ensure_ascii=False))

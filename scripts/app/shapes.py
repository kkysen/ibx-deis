"""Turn the MTA app's station tiles into whole shapes in EPSG:2263 feet.

Then check that every station has a station area near it.
"""

import argparse
import gzip
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from typing import TypedDict

import mapbox_vector_tile
import numpy as np
from pydantic import TypeAdapter
from pyproj import Transformer
from shapely import Point, get_coordinates, make_valid, set_coordinates
from shapely.geometry import box, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from scripts.app.mapbox import WORK
from scripts.app.tiles import WANTED, read_stations

STATION_AREAS = "nyct-station-area-arcgis-08_05_2024"
NAME = re.compile(r".+-(\d+)-(\d+)-(\d+)\.mvt")  # a tileset, then the zoom, column, and row
HALF = math.pi * 6378137  # half the width of Web Mercator (EPSG:3857), in meters


class TileFeature(TypedDict):
    geometry: dict[str, object]
    properties: dict[str, object]


class TileLayer(TypedDict):
    extent: int
    features: list[TileFeature]


class Feature(TypedDict):
    about: dict[str, object]
    shape: dict[str, object]  # GeoJSON, in EPSG:2263 feet


Shapes = dict[str, list[Feature]]  # by the tiles' layer


def to_mercator(
    spots: np.ndarray, extent: int, zoom: int, x: int, y: int
) -> tuple[np.ndarray, np.ndarray]:
    """Points within a tile, with y pointing down, as Web Mercator meters."""
    side = 2 * HALF / 2**zoom
    east = -HALF + (x + spots[:, 0] / extent) * side
    north = HALF - (y + spots[:, 1] / extent) * side
    return east, north


def read_tiles(folder: Path) -> Shapes:
    """Every wanted feature, joined again from the pieces that the tiles cut it into."""
    to_feet = Transformer.from_crs(3857, 2263, always_xy=True)
    decoded = TypeAdapter(dict[str, TileLayer])
    groups: dict[str, dict[str, list[BaseGeometry]]] = defaultdict(lambda: defaultdict(list))
    facts: dict[tuple[str, str], dict[str, object]] = {}
    for file in sorted(folder.glob("*.mvt")):
        data = file.read_bytes()
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        match = NAME.fullmatch(file.name)
        if not data or match is None:
            continue
        zoom, x, y = (int(v) for v in match.groups())
        raw: object = mapbox_vector_tile.decode(data, default_options={"y_coord_down": True})
        for layer, content in decoded.validate_python(raw).items():
            if layer not in WANTED:
                continue
            extent = content["extent"]
            for feature in content["features"]:
                geometry = make_valid(shape(feature["geometry"]))
                geometry = geometry.intersection(box(0, 0, extent, extent))
                if geometry.is_empty:
                    continue
                east, north = to_mercator(get_coordinates(geometry), extent, zoom, x, y)
                feet = np.column_stack(to_feet.transform(east, north))
                geometry = set_coordinates(geometry, feet)
                key = json.dumps(feature["properties"], sort_keys=True)
                groups[layer][key].append(geometry)
                facts[layer, key] = feature["properties"]
    out: Shapes = {}
    for layer, items in groups.items():
        out[layer] = []
        for key, parts in items.items():
            if all(p.geom_type.endswith("Polygon") for p in parts):
                # The slight buffer closes the seams between tiles.
                whole = unary_union([p.buffer(0.15) for p in parts]).buffer(-0.15)
            else:
                whole = unary_union(parts)
            out[layer].append({"about": facts[layer, key], "shape": mapping(whole)})
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stations", type=Path, help="the MTA's `stations.csv`")
    parser.add_argument("--work", type=Path, default=WORK, help="folder holding `tiles/`")
    parser.add_argument("--out", type=Path, help="default: `station-shapes.json` in `--work`")
    args = parser.parse_args()
    stations = read_stations(args.stations)
    out = read_tiles(args.work / "tiles")
    for layer, features in out.items():
        sample = {k: v for k, v in features[0]["about"].items() if v not in ("", None)}
        print(layer, len(features), "features; e.g.", str(sample)[:700])
    saved: Path = args.out or args.work / "station-shapes.json"
    saved.parent.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps(out))
    areas = unary_union([shape(f["shape"]) for f in out.get(STATION_AREAS, [])])
    feet = Transformer.from_crs(4326, 2263, always_xy=True)
    far = [
        (round(distance), station.name, station.line, station.borough)
        for station in stations
        if (distance := areas.distance(Point(*feet.transform(station.longitude, station.latitude))))
        > 100
    ]
    print(len(stations), "stations,", len(far), "with no station area within 100 ft:", end=" ")
    print(sorted(far, reverse=True)[:40])


if __name__ == "__main__":
    main()

"""Save the MTA app's station layers as raw vector tiles around every subway station.

`--count` only says how many tiles a zoom needs, without any request.
Tiles already saved are skipped, so a stopped run can go on.
The styles that `scripts.app.mapbox` saves say which tilesets there are.
The key is never printed or saved.
"""

import argparse
import csv
import json
import math
import re
import time
from pathlib import Path
from typing import NamedTuple, NotRequired, TypedDict

from pydantic import TypeAdapter

from ibx_deis.files import load_json
from scripts.app.mapbox import STYLE_IDS, WORK, Style, fetch, read_key, style_file

WANTED = {
    "nyct-station-area-arcgis-08_05_2024",
    "nyct-platform-area-arcgis-16_05_2024",
    "NYCT_Subway_Entrances_and_Exits",
    "entrances-exits-8wp4cp",
    "nyct-station-point-revised-arcgis-08_05_2024",
    "track-centerline-arcgis-20_05_2024",
}
AROUND = 300  # meters from a station's point: half of a long platform, and its passages
MOST_ZOOM = 16


class Station(NamedTuple):
    name: str
    line: str
    borough: str
    latitude: float
    longitude: float


class VectorLayer(TypedDict):
    id: str


class Tileset(TypedDict):
    """What is kept of a tileset's description. The rest can hold URLs with the key."""

    minzoom: NotRequired[int]
    maxzoom: int
    bounds: NotRequired[list[float]]
    vector_layers: NotRequired[list[VectorLayer]]


def read_stations(path: Path) -> list[Station]:
    """The MTA's list of subway stations, `stations.csv`."""
    with path.open(newline="") as lines:
        return [
            Station(
                row["stop_name"],
                row["line"],
                row["borough"],
                float(row["gtfs_latitude"]),
                float(row["gtfs_longitude"]),
            )
            for row in csv.DictReader(lines)
        ]


def cell(latitude: float, longitude: float, zoom: int) -> tuple[int, int]:
    """The column and row of the Web Mercator tile holding a point."""
    size = 2**zoom
    y = (1 - math.asinh(math.tan(math.radians(latitude))) / math.pi) / 2
    return int((longitude + 180) / 360 * size), int(y * size)


def tiles(stations: list[Station], zoom: int) -> list[tuple[int, int]]:
    found: set[tuple[int, int]] = set()
    for station in stations:
        up = AROUND / 111_200
        side = up / math.cos(math.radians(station.latitude))
        left, top = cell(station.latitude + up, station.longitude - side, zoom)
        right, bottom = cell(station.latitude - up, station.longitude + side, zoom)
        found |= {(x, y) for x in range(left, right + 1) for y in range(top, bottom + 1)}
    return sorted(found)


def tileset_names(work: Path) -> list[str]:
    """The app's own tilesets, in the order that the styles name them."""
    found: dict[str, None] = {}
    for style_id in STYLE_IDS:
        url = load_json(style_file(work, style_id), Style)["sources"]["composite"].get("url", "")
        found |= dict.fromkeys(re.findall(r"wfisher\.[\w-]+", url))
    return list(found)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stations", type=Path, help="the MTA's `stations.csv`")
    parser.add_argument("--work", type=Path, default=WORK, help="folder for working files")
    parser.add_argument("--count", action="store_true", help="only count the tiles")
    args = parser.parse_args()
    stations = read_stations(args.stations)
    if args.count:
        print({zoom: len(tiles(stations, zoom)) for zoom in range(13, MOST_ZOOM + 1)})
        return
    key = read_key()
    out: Path = args.work / "tiles"
    out.mkdir(parents=True, exist_ok=True)
    for tileset in tileset_names(args.work):
        about = TypeAdapter(Tileset).validate_json(fetch(f"/v4/{tileset}.json?secure", key))
        layers = {layer["id"] for layer in about.get("vector_layers", [])}
        zooms = f"zoom {about.get('minzoom')} to {about['maxzoom']}"
        print(tileset, zooms, sorted(layers), flush=True)
        if not layers & WANTED:
            continue
        (out / f"{tileset}.json").write_text(json.dumps(about))
        zoom = min(about["maxzoom"], MOST_ZOOM)
        wanted = tiles(stations, zoom)
        for number, (x, y) in enumerate(wanted, 1):
            saved = out / f"{tileset}-{zoom}-{x}-{y}.mvt"
            if not saved.exists():
                saved.write_bytes(fetch(f"/v4/{tileset}/{zoom}/{x}/{y}.mvt", key, missing_ok=True))
                time.sleep(0.05)
            if number % 200 == 0 or number == len(wanted):
                print(f"  {number} of {len(wanted)} tiles", flush=True)


if __name__ == "__main__":
    main()

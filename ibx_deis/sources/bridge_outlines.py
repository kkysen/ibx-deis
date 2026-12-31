"""The outlines of bridges: `python -m ibx_deis.sources.bridge_outlines`.

It writes `data/bridge-outlines.json`.
They come from NYC's planimetric database, which was drawn from aerial photos.
"""

import json
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlencode
from urllib.request import urlopen

from pydantic import TypeAdapter
from shapely import MultiPolygon, Polygon, set_precision
from shapely.geometry import shape

URL = "https://data.cityofnewyork.us/resource/r9cu-9r7b.geojson"  # Transportation Structures
OUT = Path(__file__).resolve().parent.parent.parent / "data" / "bridge-outlines.json"
# Boxes along the line: south, west, north, and east.
ALONG = (
    (40.615, -74.035, 40.650, -73.965),
    (40.615, -73.965, 40.655, -73.900),
    (40.645, -73.910, 40.700, -73.880),
    (40.690, -73.905, 40.755, -73.870),
)
SMOOTH = 0.000003  # degrees: about 1 foot
PLACES = 1e-6  # degrees
MOST = 5_000  # how many the dataset gives at once

type Ring = list[tuple[float, float]]
type Rings = list[Ring]
"""One bridge, as longitudes and latitudes: its edge, and any holes."""


class Outline(TypedDict):
    type: str
    coordinates: list[list[Ring]]


class Feature(TypedDict):
    geometry: Outline


class Features(TypedDict):
    features: list[Feature]


def rings(outline: Outline) -> list[Rings]:
    whole = set_precision(shape({**outline}).simplify(SMOOTH), PLACES)
    parts = whole.geoms if isinstance(whole, MultiPolygon) else [whole]
    return [
        [
            [(round(x, 6), round(y, 6)) for x, y in ring.coords]
            for ring in (part.exterior, *part.interiors)
        ]
        for part in parts
        if isinstance(part, Polygon) and not part.is_empty
    ]


def main() -> None:
    boxes = (f"intersects(the_geom, 'POLYGON(({corners(box)}))')" for box in ALONG)
    query = {"$select": "the_geom", "$where": " or ".join(boxes), "$limit": str(MOST)}
    with urlopen(f"{URL}?{urlencode(query)}", timeout=60) as found:
        features = TypeAdapter(Features).validate_json(found.read())["features"]
    if len(features) == MOST:
        raise ValueError("there are more bridges than the dataset gives at once")
    bridges = sorted(part for each in features for part in rings(each["geometry"]))
    lines = ",\n".join(json.dumps(bridge, separators=(",", ":")) for bridge in bridges)
    OUT.write_text(f"[\n{lines}\n]\n")


def corners(box: tuple[float, float, float, float]) -> str:
    south, west, north, east = box
    around = ((west, south), (east, south), (east, north), (west, north), (west, south))
    return ", ".join(f"{x} {y}" for x, y in around)


if __name__ == "__main__":
    main()

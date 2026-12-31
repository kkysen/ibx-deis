"""The land around New York Harbor.

`python -m ibx_deis.sources.land` writes `data/land.json` and `data/shore.json`.

The boroughs are from New York City, and the counties across the Hudson from the Census Bureau.
Both end at the shore.
`land.json` is simplified, since it's only for a small picture.
`shore.json` has only what's near the line, but closely enough for the map.
"""

import json
from pathlib import Path
from typing import NotRequired, TypedDict
from urllib.parse import urlencode
from urllib.request import urlopen

from pydantic import TypeAdapter
from shapely import MultiPolygon, Polygon, box, set_precision
from shapely.geometry import shape

BOROUGHS = "https://data.cityofnewyork.us/resource/gthc-hcne.geojson"  # Borough Boundaries
COUNTIES = (
    "https://tigerweb.geo.census.gov/arcgis/rest/services/Generalized_ACS2023/State_County"
    "/MapServer/11/query"
)
ACROSS = {"34003": "Bergen", "34013": "Essex", "34017": "Hudson", "34039": "Union"}
DATA = Path(__file__).resolve().parent.parent.parent / "data"
AROUND = box(-74.35, 40.45, -73.65, 40.95)
NEAR = box(-74.09, 40.55, -73.80, 40.80)  # more than the map's page and its margin
SMOOTH = 0.0002  # degrees: about 60 feet
CLOSE = 0.00001  # degrees: about 3 feet
PLACES = 1e-5  # degrees
SMALLEST = 1e-6  # square degrees: smaller islands than this can't be seen


class Outline(TypedDict):
    type: str
    coordinates: list[list[list[tuple[float, float]]]] | list[list[tuple[float, float]]]


class Named(TypedDict):
    boroname: NotRequired[str]
    GEOID: NotRequired[str]


class Feature(TypedDict):
    geometry: Outline
    properties: Named


class Features(TypedDict):
    features: list[Feature]


Land = dict[str, list[list[tuple[float, float]]]]
"""The rings of each borough or county, as longitudes and latitudes."""


def ask(url: str) -> list[Feature]:
    with urlopen(url, timeout=60) as found:
        return TypeAdapter(Features).validate_json(found.read())["features"]


def rings(
    outline: Outline, around: Polygon = AROUND, smooth: float = SMOOTH
) -> list[list[tuple[float, float]]]:
    whole = set_precision(shape({**outline}).intersection(around).simplify(smooth), PLACES)
    parts = whole.geoms if isinstance(whole, MultiPolygon) else [whole]
    return [
        [(round(x, 5), round(y, 5)) for x, y in ring.coords]
        for part in parts
        if isinstance(part, Polygon) and part.area > SMALLEST
        for ring in (part.exterior, *part.interiors)
    ]


def save(land: Land, name: str) -> None:
    text = json.dumps(dict(sorted(land.items())), separators=(",", ":"))
    (DATA / name).write_text(text + "\n")


def main() -> None:
    chosen = ",".join(f"'{number}'" for number in ACROSS)
    query = {"where": f"GEOID in ({chosen})", "outFields": "GEOID", "outSR": 4326, "f": "geojson"}
    land: Land = {}
    shore: Land = {}
    for each in (*ask(BOROUGHS), *ask(f"{COUNTIES}?{urlencode(query)}")):
        about = each["properties"]
        name = about.get("boroname") or ACROSS[about.get("GEOID", "")]
        land[name] = rings(each["geometry"])
        shore[name] = rings(each["geometry"], NEAR, CLOSE)
    if len(land) != 5 + len(ACROSS):
        raise ValueError(f"only found {sorted(land)}")
    save(land, "land.json")
    save({name: parts for name, parts in shore.items() if parts}, "shore.json")


if __name__ == "__main__":
    main()

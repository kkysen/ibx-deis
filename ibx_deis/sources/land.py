"""The land around New York Harbor: `python -m ibx_deis.sources.land` writes `data/land.json`.

The boroughs are from New York City, and the counties across the Hudson from the Census Bureau.
Both end at the shore.
What's written is simplified, since it's only for a small picture.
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
OUT = Path(__file__).resolve().parent.parent.parent / "data" / "land.json"
AROUND = box(-74.35, 40.45, -73.65, 40.95)
SMOOTH = 0.0002  # degrees: about 60 feet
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


def rings(outline: Outline) -> list[list[tuple[float, float]]]:
    whole = set_precision(shape({**outline}).intersection(AROUND).simplify(SMOOTH), PLACES)
    parts = whole.geoms if isinstance(whole, MultiPolygon) else [whole]
    return [
        [(round(x, 5), round(y, 5)) for x, y in ring.coords]
        for part in parts
        if isinstance(part, Polygon) and part.area > SMALLEST
        for ring in (part.exterior, *part.interiors)
    ]


def main() -> None:
    chosen = ",".join(f"'{number}'" for number in ACROSS)
    query = {"where": f"GEOID in ({chosen})", "outFields": "GEOID", "outSR": 4326, "f": "geojson"}
    land: Land = {}
    for each in (*ask(BOROUGHS), *ask(f"{COUNTIES}?{urlencode(query)}")):
        about = each["properties"]
        name = about.get("boroname") or ACROSS[about.get("GEOID", "")]
        land[name] = rings(each["geometry"])
    if len(land) != 5 + len(ACROSS):
        raise ValueError(f"only found {sorted(land)}")
    OUT.write_text(json.dumps(dict(sorted(land.items())), separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()

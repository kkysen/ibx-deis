"""The paths of buses: `python -m ibx_deis.sources.bus_routes` writes `data/bus-routes.json`.

They come from the MTA's dataset of bus routes, which changes with every new schedule,
so the build reads what was written here instead.
Only the routes that the DEIS has forecasts for are kept, and only near the map.

Routes on the same street have the same points there,
so each stretch is only written once, with every route that takes it.
"""

import json
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlencode
from urllib.request import urlopen

from pydantic import TypeAdapter
from shapely import LineString, MultiLineString
from shapely.ops import linemerge

from ibx_deis.files import load_json
from ibx_deis.mapdata import MapData

URL = "https://data.ny.gov/resource/bzwk-3hb4.json"  # MTA Bus Routes
ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "data" / "bus-routes.json"
MAP = ROOT / "out" / "map.json"  # which has the DEIS's routes
WEST, SOUTH, EAST, NORTH = -74.09, 40.55, -73.80, 40.80  # more than the map's page and its margin
SMOOTH = 0.00001  # degrees: about 3 feet
PLACES = 5  # digits after the point: about 3 feet
MOST = 5_000  # how many the dataset gives at once

type Spot = tuple[float, float]


class Lines(TypedDict):
    type: str
    coordinates: list[list[Spot]]


class Pattern(TypedDict):
    """One way that a route goes. Most have several."""

    route_id: str
    geometry: Lines


class Stretch(TypedDict):
    routes: list[str]
    lines: list[list[Spot]]  # as longitudes and latitudes


def ask(routes: list[str]) -> list[Pattern]:
    names = ", ".join(f"'{route}'" for route in routes)
    kept = "in_effect = 'true' and is_shuttle = 'No' and not route_type like '%School%'"
    query = {
        "$select": "route_id, geometry",
        "$where": f"{kept} and route_id in ({names})",
        "$limit": str(MOST),
    }
    with urlopen(f"{URL}?{urlencode(query)}", timeout=100) as found:
        patterns = TypeAdapter(list[Pattern]).validate_json(found.read())
    if len(patterns) == MOST:
        raise ValueError("there are more patterns than the dataset gives at once")
    missing = {*routes} - {pattern["route_id"] for pattern in patterns}
    if missing:
        raise ValueError(f"the dataset doesn't have {sorted(missing)}")
    return patterns


def is_near(spot: Spot) -> bool:
    return WEST < spot[0] < EAST and SOUTH < spot[1] < NORTH


def rounded(spot: Spot) -> Spot:
    return round(spot[0], PLACES), round(spot[1], PLACES)


def stretches(patterns: list[Pattern]) -> list[Stretch]:
    """The streets that buses take, split wherever a route joins or leaves the others."""
    takes: defaultdict[tuple[Spot, Spot], set[str]] = defaultdict(set)
    for pattern in patterns:
        for line in pattern["geometry"]["coordinates"]:
            spots = [rounded(spot) for spot in line]
            for a, b in pairwise(spots):
                if a != b and (is_near(a) or is_near(b)):
                    takes[min(a, b), max(a, b)].add(pattern["route_id"])
    shared: defaultdict[tuple[str, ...], list[tuple[Spot, Spot]]] = defaultdict(list)
    for step, routes in sorted(takes.items()):
        shared[tuple(sorted(routes))].append(step)
    return [
        {"routes": list(routes), "lines": joined(steps)} for routes, steps in sorted(shared.items())
    ]


def joined(steps: list[tuple[Spot, Spot]]) -> list[list[Spot]]:
    merged = linemerge(MultiLineString(steps)) if len(steps) > 1 else LineString(steps[0])
    lines = merged.geoms if isinstance(merged, MultiLineString) else [merged]
    return [[(x, y) for x, y in line.simplify(SMOOTH).coords] for line in lines]


def main() -> None:
    loads = load_json(MAP, MapData)["forecasts"]["buses"]
    found = stretches(ask(sorted({load["route"] for load in loads})))
    lines = ",\n".join(json.dumps(each, separators=(",", ":")) for each in found)
    OUT.write_text(f"[\n{lines}\n]\n")


if __name__ == "__main__":
    main()

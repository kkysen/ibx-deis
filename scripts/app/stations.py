"""Make `data/app-stations.json` from the shapes that `scripts.app.shapes` saves.

Keeps only names, shapes, and street corners, inside the map's area.
The affine from map pixels to feet is `map-to-state-plane.json`,
which the build's `georeference` step saves under `.cache/steps/georeference/`.
"""

import argparse
import json
import re
from pathlib import Path

import numpy as np
from shapely import Polygon, get_coordinates, get_exterior_ring
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from ibx_deis.existing.app import AppMap, Entrance, Outline, Track
from ibx_deis.files import load_json
from ibx_deis.geometry import HEIGHT, SavedAffine
from ibx_deis.mapdata import Point
from scripts.app.mapbox import REPO, WORK
from scripts.app.shapes import STATION_AREAS, Feature, Shapes

PLATFORM_AREAS = "nyct-platform-area-arcgis-16_05_2024"
TRACK_LINES = "track-centerline-arcgis-20_05_2024"
ENTRANCES = "NYCT_Subway_Entrances_and_Exits"
WIDTH = 28736  # the map's width in pixels
MARGIN = 100  # feet kept around the map
ABOUT = (
    "Processed in December 2026 from the MTA app's map. "
    "Positions are in EPSG:2263 feet, rounded to 0.1."
)
CODED = re.compile(r"(?:STA|PLT): \S+? ?[-\u2013] ?(?=\S)(.+)")


def map_area(affine: SavedAffine) -> Polygon:
    """The map's rectangle, in feet."""
    matrix = np.array(affine["map_px_to_epsg2263_ft"])
    corners = np.array([(0, 0), (WIDTH, 0), (WIDTH, HEIGHT), (0, HEIGHT)])
    return Polygon(corners @ matrix[:, :2].T + matrix[:, 2])


def spots(geometry: BaseGeometry) -> list[Point]:
    return [(round(float(x), 1), round(float(y), 1)) for x, y in get_coordinates(geometry)]


def parts(geometry: BaseGeometry) -> list[BaseGeometry]:
    return list(getattr(geometry, "geoms", [geometry]))


def name_of(description: str) -> str | None:
    """`STA: 039 - Bay Ridge-95 St - Station` without the asset's code.

    A description that only says "Station" after the code keeps that word.
    `ComplexNam` is never a name, only another code, such as `CPX-615`.
    """
    match = CODED.fullmatch(description)
    if match is None:
        return None
    return match[1].replace(" \u2013 ", " - ").removesuffix(" - Station")


def outlines(features: list[Feature], page: Polygon, odd: list[str]) -> list[Outline]:
    """Each polygon on the map, without holes. Descriptions that name nothing go in `odd`."""
    out: list[Outline] = []
    for item in features:
        for part in parts(shape(item["shape"])):
            if not isinstance(part, Polygon):
                continue
            ring = Polygon(get_exterior_ring(part.simplify(0.4)))
            if ring.area > 1 and ring.intersects(page):
                description = str(item["about"]["OBG_DESC"])
                name = name_of(description)
                if name is None:
                    odd.append(description)
                out.append({"name": name or "", "outline": spots(ring)[:-1]})
    return out


def tracks(features: list[Feature], page: Polygon, area: BaseGeometry) -> list[Track]:
    out: list[Track] = []
    for item in features:
        for part in parts(shape(item["shape"])):
            if not part.intersects(page):
                continue
            for line in parts(part.intersection(area)):
                if line.geom_type == "LineString":
                    out.append({"route": str(item["about"]["RouteName"]), "line": spots(line)})
    return out


def entrances(features: list[Feature], area: BaseGeometry) -> list[Entrance]:
    """Those without a corner stay, since the nearest one to an entrance may be one of them."""
    out: list[Entrance] = []
    for item in features:
        at, about = shape(item["shape"]), item["about"]
        if not at.intersects(area):
            continue
        north_south = str(about.get("North South Street") or "")
        east_west = str(about.get("East West Street") or "")
        corner = str(about.get("Corner"))
        entrance: Entrance = {"at": spots(at)[0]}
        if north_south and east_west and corner in ("NE", "NW", "SE", "SW"):
            entrance["corner"] = corner
            entrance["streets"] = (north_south, east_west)
        out.append(entrance)
    return out


def app_map(raw: Shapes, affine: SavedAffine) -> tuple[AppMap, list[str]]:
    """The app's map within the DEIS map's area, and the descriptions that gave no name."""
    page = map_area(affine)
    area = page.buffer(MARGIN, join_style="mitre")
    odd: list[str] = []
    out: AppMap = {
        "about": ABOUT,
        "stations": outlines(raw[STATION_AREAS], page, odd),
        "platforms": outlines(raw[PLATFORM_AREAS], page, odd),
        "tracks": tracks(raw[TRACK_LINES], page, area),
        "entrances": entrances(raw[ENTRANCES], area),
    }
    return out, odd


def dump(out: AppMap) -> str:
    """JSON with one row per line, so that its diffs can be read."""
    lists: list[str] = []
    for name, rows in (
        ("stations", out["stations"]),
        ("platforms", out["platforms"]),
        ("tracks", out["tracks"]),
        ("entrances", out["entrances"]),
    ):
        lines = ",\n".join("  " + json.dumps(row, separators=(",", ":")) for row in rows)
        lists.append(f" {json.dumps(name)}: [\n{lines}\n ]")
    return "{\n" + ",\n".join([f' "about": {json.dumps(out["about"])}', *lists]) + "\n}\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("affine", type=Path, help="`map-to-state-plane.json`")
    parser.add_argument("--work", type=Path, default=WORK, help="folder for working files")
    parser.add_argument("--shapes", type=Path, help="default: `station-shapes.json` in `--work`")
    parser.add_argument("--out", type=Path, default=REPO / "data" / "app-stations.json")
    args = parser.parse_args()
    raw = load_json(args.shapes or args.work / "station-shapes.json", Shapes)
    out, odd = app_map(raw, load_json(args.affine, SavedAffine))
    args.out.write_text(dump(out))
    counts = {k: len(out[k]) for k in ("stations", "platforms", "tracks", "entrances")}
    print(counts, odd)


if __name__ == "__main__":
    main()

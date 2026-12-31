"""The map's data for other programs to use, in longitude and latitude.

This has only the shapes and values. `site/data.ts` adds the names, the sources, and the index.

There is one file for each subject, not one for everything,
so that each has one license, and nobody has to download the buildings to get the tracks.
What comes from OpenStreetMap is always in files of its own.
"""

import csv
import json
import re
from collections.abc import Callable, Iterable, Sequence
from functools import reduce
from pathlib import Path
from typing import Literal, NotRequired, TypedDict, get_args

import numpy as np
import shapely
from pyproj import Transformer
from shapely import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import orient

from ibx_deis.existing import app
from ibx_deis.files import load_json
from ibx_deis.geometry import Affine, Floats, load_affine, rings
from ibx_deis.mapdata import (
    Curve,
    Forecasts,
    Load,
    MapData,
    Mark,
    MarkLayer,
    Peak,
    Point,
    Shape,
    ShapeLayer,
    Use,
    Way,
    Year,
)
from ibx_deis.sources.bridge_outlines import Rings
from ibx_deis.sources.bus_routes import Stretch
from ibx_deis.sources.land import Land
from ibx_deis.step import Inputs, Step

PLACES = 7  # digits after the point of a degree: less than an inch
AROUND = (-74.36, 40.44, -73.64, 40.96)  # west, south, east, north: past anything there is
# Hatching is stripes up to about 14 pixels apart, which are joined to get the area it covers.
STRIPES = 8  # half of the widest gap to close, in map pixels

type Position = tuple[float, float]


class PointAt(TypedDict):
    type: Literal["Point"]
    coordinates: Position


class LineAt(TypedDict):
    type: Literal["LineString"]
    coordinates: list[Position]


class LinesAt(TypedDict):
    type: Literal["MultiLineString"]
    coordinates: list[list[Position]]


class AreaAt(TypedDict):
    type: Literal["Polygon"]
    coordinates: list[list[Position]]


class AreasAt(TypedDict):
    type: Literal["MultiPolygon"]
    coordinates: list[list[list[Position]]]


type Geometry = PointAt | LineAt | LinesAt | AreaAt | AreasAt
type Value = str | int | float | bool | list[str]
type Properties = dict[str, Value]


class Feature(TypedDict):
    type: Literal["Feature"]
    geometry: Geometry
    properties: Properties


class Geo(TypedDict):
    """`geo.json`."""

    fit_error_ft: float  # the median distance between the DEIS's streets and OpenStreetMap's
    files: dict[str, list[Feature]]


class SavedFit(TypedDict):
    median_ft: float


# The file that each layer of shapes goes in. The names of layers are those of the map data.
SHAPES: dict[str, tuple[ShapeLayer, ...]] = {
    "ibx-tracks": (
        "ibx-tracks", "ibx-tracks-under", "freight-tracks", "freight-tracks-under",
        "study-tracks", "study-freight", "eny-tracks", "eny-freight",
    ),
    "ibx-platforms": ("platforms", "platforms-estimated", "eny-platform"),
    "ibx-facilities": ("yard", "ventilation", "substations"),
    "speed-limit": ("speed-limit",),
    "tunnels": (
        "eny-tunnel", "eny-tunnel-walls", "tunnel-works", "tunnel-buildings", "tunnel-tracks",
    ),
    "noise-impacts": (
        "no-impact", "moderate", "severe", "indoor", "vibration-impacts", "noise-impacts",
    ),
    "noise-walls": (
        "option-1-deck", "option-1-reflective", "option-1-absorptive", "option-1-cantilever",
        "option-2-deck", "option-2-reflective", "option-2-absorptive", "option-2-cantilever",
    ),
    "property": ("property-full", "property-partial", "property-easement", "property-air"),
    "study-2022": ("pel-tracks", "pel-platforms"),
    "base-map": ("ground", "streets", "parks", "park-dots", "study-area"),
    "bridge-outlines": ("bridges-replace", "bridges-parallel", "bridges-modify"),
    "industrial-zones": ("industrial-zones",),
    "water": ("water",),
    "osm-streets": ("other-streets",),
    "osm-buildings": ("buildings",),
    "osm-freight": ("freight-sidings",),
}  # fmt: skip
MARKS: dict[str, tuple[MarkLayer, ...]] = {
    "noise-impacts": ("moderate", "severe"),
    "noise-walls": ("option-1-names", "option-2-names"),
    "staging": ("staging",),
    "subway-entrances": ("existing-entrances", "existing-elevators"),
    "bridges": ("bridges-new", "bridges-replace", "bridges-parallel", "bridges-modify"),
    "osm-freight": ("freight-customers",),
    "osm-places": (
        "places-ferry", "places-hospital", "places-college",
        "places-library", "places-museum", "places-shopping",
    ),
}  # fmt: skip
# Layers that `run` takes from elsewhere, so that the app's shapes and OpenStreetMap's stay apart,
# or that the map only draws from other parts of its data.
APART: tuple[ShapeLayer, ...] = (
    "existing-boxes", "existing-platforms", "existing-subway", "existing-subway-under",
    "existing-lirr", "existing-lirr-under", "bus-routes", "curve-radii", "pel-curve-radii",
)  # fmt: skip
# Layers that aren't data: the map's background, a pattern on the platforms, and where words go.
DRAWING: tuple[ShapeLayer | MarkLayer, ...] = ("land", "platform-dots")
WORDS: tuple[MarkLayer, ...] = ("speed-limit",)

TRACKS: dict[ShapeLayer, str] = {
    "ibx-tracks": "ibx",
    "ibx-tracks-under": "ibx",
    "study-tracks": "ibx",
    "eny-tracks": "ibx",
    "tunnel-tracks": "ibx",
    "pel-tracks": "ibx",
    "freight-tracks": "freight",
    "freight-tracks-under": "freight",
    "study-freight": "freight",
    "eny-freight": "freight",
}
# Squares, circles, and diamonds on the DEIS's maps, which each mark a point.
SYMBOLS: tuple[ShapeLayer, ...] = ("no-impact", "moderate", "severe", "indoor")
HATCHED: tuple[ShapeLayer, ...] = ("vibration-impacts", "noise-impacts")
LINES: tuple[ShapeLayer, ...] = ("study-area",)  # dashes of one line

BRIDGE = re.compile(r"(?P<number>\d+)\. (?P<name>.+): (?P<work>[^:]+?)(?: \(approximate spot\))?")
LOT = re.compile(
    r"(?P<address>.+), (?P<borough>Brooklyn|Queens) \(block (?P<block>\d+), lot (?P<lot>\d+)\): "
    r"(?P<acquisition>.+)"
)
ENTRANCE = re.compile(r"(?P<station>.+?): (?P<kind>[^,]+)(?:, (?P<corner>.+))?")
ZONE = re.compile(r"(?P<name>.+) Industrial Business Zone \(IBZ\), designated by NYC")
# What the hover text of these layers says, taken apart.
PARSED: dict[ShapeLayer | MarkLayer, re.Pattern[str]] = {
    **dict.fromkeys(MARKS["bridges"], BRIDGE),
    **dict.fromkeys(SHAPES["property"], LOT),
    **dict.fromkeys(MARKS["subway-entrances"], ENTRANCE),
    "industrial-zones": ZONE,
}
RADIUS = re.compile(r"([\d,]+) ft")


def unplaced() -> set[str]:
    """Layers of the map that nothing here says what to do with."""
    placed = {name for names in (*SHAPES.values(), APART, DRAWING) for name in names}
    marked = {name for names in (*MARKS.values(), WORDS) for name in names}
    shapes: tuple[ShapeLayer, ...] = get_args(ShapeLayer.__value__)
    marks: tuple[MarkLayer, ...] = get_args(MarkLayer.__value__)
    left: set[str] = {name for name in shapes if name not in placed}
    return left | {name for name in marks if name not in marked}


def positions(points: Iterable[Sequence[float]]) -> list[Position]:
    return [(round(x, PLACES), round(y, PLACES)) for x, y, *_ in points]


def polygon_rings(area: Polygon) -> list[list[Position]]:
    """Outer edges go counterclockwise, and holes clockwise, as RFC 7946 has it."""
    turned = orient(area)
    return [positions(ring.coords) for ring in (turned.exterior, *turned.interiors)]


def filled(edges: Sequence[Floats]) -> BaseGeometry:
    """The area in some rings, where a ring in another is a hole."""
    areas = [shapely.make_valid(Polygon(edge)) for edge in edges if len(edge) > 2]
    return reduce(lambda a, b: a.symmetric_difference(b), areas, Polygon())


def polygons_in(geometry: BaseGeometry) -> list[Polygon]:
    if isinstance(geometry, Polygon):
        return [] if geometry.is_empty else [geometry]
    return [each for part in getattr(geometry, "geoms", []) for each in polygons_in(part)]


def area_at(geometry: BaseGeometry) -> AreaAt | AreasAt | None:
    """An area in degrees, valid after its corners are rounded, or nothing if it's too thin."""
    parts = polygons_in(shapely.set_precision(geometry, 10**-PLACES))
    if not parts:
        return None
    if len(parts) == 1:
        return {"type": "Polygon", "coordinates": polygon_rings(parts[0])}
    return {"type": "MultiPolygon", "coordinates": [polygon_rings(part) for part in parts]}


def lines_at(lines: Sequence[Floats]) -> LineAt | LinesAt:
    parts = [positions(line) for line in lines]
    if len(parts) == 1:
        return {"type": "LineString", "coordinates": parts[0]}
    return {"type": "MultiLineString", "coordinates": parts}


def point_at(place: Sequence[float]) -> PointAt:
    [at] = positions([place])
    return {"type": "Point", "coordinates": at}


def feature(geometry: Geometry, layer: str, properties: Properties) -> Feature:
    return {"type": "Feature", "geometry": geometry, "properties": {"layer": layer, **properties}}


class Ground:
    """Turns map pixels and feet into longitudes and latitudes."""

    def __init__(self, affine: Affine) -> None:
        self.affine = affine
        self.turn = Transformer.from_crs(2263, 4326, always_xy=True)

    def feet(self, points: Floats | Sequence[Point]) -> Floats:
        return np.column_stack(self.turn.transform(*np.asarray(points, float).T))

    def pixels(self, points: Floats | Sequence[Point]) -> Floats:
        return self.feet(self.affine.to_feet(points))

    def spot(self, point: Point) -> PointAt:
        return point_at(self.pixels([point])[0].tolist())

    def area(self, geometry: BaseGeometry) -> BaseGeometry:
        """An area in map pixels."""
        return shapely.transform(geometry, self.pixels)


def parsed(layer: ShapeLayer | MarkLayer, title: str) -> Properties:
    pattern = PARSED.get(layer)
    if pattern is None:
        return {}
    found = pattern.fullmatch(title)
    if not found:
        raise ValueError(f"can't read {title!r} in {layer}")
    out: Properties = {key: value for key, value in found.groupdict().items() if value is not None}
    for key in ("number", "block", "lot"):
        if key in out:
            out[key] = int(found[key])
    return out


def about(layer: ShapeLayer | MarkLayer, item: Shape | Mark) -> Properties:
    title = item.get("title", "")
    out: Properties = {**parsed(layer, title), "approximate": item.get("approximate", False)}
    if title:
        out["title"] = title
    if "routes" in item:
        out["routes"] = item["routes"]
    return out


def shape_features(layer: ShapeLayer, shapes: list[Shape], ground: Ground) -> list[Feature]:
    if layer in LINES:
        dashes = [ground.pixels(line) for shape in shapes for line in rings(shape["d"])]
        return [feature(lines_at(dashes), layer, {"approximate": False})] if dashes else []
    out: list[Feature] = []
    for shape in shapes:
        properties = about(layer, shape)
        if layer in TRACKS:
            properties["track"] = TRACKS[layer]
        edges = rings(shape["d"])
        geometry: Geometry | None
        if layer in SYMBOLS:
            [edge] = edges
            x, y = ((edge.min(axis=0) + edge.max(axis=0)) / 2).tolist()
            geometry = ground.spot((x, y))
        elif not shape["d"].endswith("z"):
            geometry = lines_at([ground.pixels(edge) for edge in edges])
        else:
            area = filled(edges)
            if layer in HATCHED:
                area = area.buffer(STRIPES, join_style="mitre").buffer(-STRIPES, join_style="mitre")
                properties["approximate"] = True
            elif layer == "ventilation":  # drawn as thick outlines
                area = MultiPolygon([Polygon(part.exterior) for part in polygons_in(area)])
            geometry = area_at(ground.area(area))
        if geometry:
            out.append(feature(geometry, layer, properties))
    return out


def mark_features(layer: MarkLayer, marks: list[Mark], ground: Ground) -> list[Feature]:
    out: list[Feature] = []
    for mark in marks:
        properties = about(layer, mark)
        if "label" in mark and layer not in PARSED:
            properties["name"] = mark["label"]
        out.append(feature(ground.spot(mark["at"]), layer, properties))
    return out


def curve_features(
    layer: ShapeLayer, curves: list[Curve], ground: Ground, *, approximate: bool
) -> list[Feature]:
    out: list[Feature] = []
    for curve in curves:
        radii = [int(each.replace(",", "")) for each in RADIUS.findall(curve["text"])]
        for radius, line in zip(radii, curve["lines"], strict=True):
            geometry = lines_at([ground.pixels(edge) for edge in rings(line)])
            properties: Properties = {
                "radius_ft": radius,
                "label": curve["text"],
                "approximate": approximate,
            }
            out.append(feature(geometry, layer, properties))
    return out


def rail_features(data: MapData, known: app.AppMap, ground: Ground) -> list[Feature]:
    """What's from OpenStreetMap in the layers that also have the app's tracks and platforms."""
    out: list[Feature] = []
    layers: tuple[ShapeLayer, ...] = (
        "existing-subway", "existing-subway-under", "existing-lirr", "existing-lirr-under",
    )  # fmt: skip
    for layer in layers:
        system = "subway" if "subway" in layer else "lirr"
        # The app's tracks are the subway's that have names.
        shapes = [
            shape
            for shape in data["shapes"][layer]
            if system == "lirr" or not shape.get("title", "").startswith("Track ")
        ]
        for shape in shapes:
            # Not a `shape_features`, as a loop of track is closed but isn't an area.
            edges = [
                np.vstack((edge, edge[:1])) if shape["d"].endswith("z") else edge
                for edge in rings(shape["d"])
            ]
            properties: Properties = {"system": system, "underground": layer.endswith("-under")}
            geometry = lines_at([ground.pixels(edge) for edge in edges])
            out.append(feature(geometry, layer, {**properties, **about(layer, shape)}))
    platforms = data["shapes"]["existing-platforms"]
    theirs = len(platforms) - len(known["platforms"])  # the app's are last
    names = [shape.get("title", "") for shape in platforms[theirs:]]
    if theirs < 0 or names != [each["name"] for each in known["platforms"]]:
        raise ValueError("can't tell the app's platforms from OpenStreetMap's")
    out += shape_features("existing-platforms", platforms[:theirs], ground)
    for stop in data["stops"]:
        if stop["system"] == "lirr":
            out.append(feature(ground.spot(stop["at"]), "lirr-stations", {"name": stop["name"]}))
    return out


def app_features(known: app.AppMap, ground: Ground) -> dict[str, list[Feature]]:
    """The MTA app's map, all of it, and before it's smoothed for this one."""

    def outlines(layer: ShapeLayer, found: list[app.Outline]) -> list[Feature]:
        shapes = [(each["name"], area_at(filled([ground.feet(each["outline"])]))) for each in found]
        return [feature(area, layer, {"name": name}) for name, area in shapes if area]

    entrances: list[Feature] = []
    for each in known["entrances"]:
        properties: Properties = {}
        if "corner" in each:
            properties["corner"] = each["corner"]
        if "streets" in each:
            properties["streets"] = list(each["streets"])
        at = point_at(ground.feet([each["at"]])[0].tolist())
        entrances.append(feature(at, "app-entrances", properties))
    return {
        "app-station-outlines": outlines("existing-boxes", known["stations"]),
        "app-platforms": outlines("existing-platforms", known["platforms"]),
        "app-tracks": [
            feature(lines_at([ground.feet(each["line"])]), "app-tracks", {"name": each["route"]})
            for each in known["tracks"]
        ],
        "app-entrances": entrances,
    }


def land_features(layer: str, land: Land) -> list[Feature]:
    shapes = [(name, area_at(filled([np.array(e) for e in edges]))) for name, edges in land.items()]
    return [feature(area, layer, {"name": name}) for name, area in shapes if area]


def bus_stops(path: Path) -> list[Feature]:
    with path.open(newline="") as lines:
        return [
            feature(
                point_at((float(row["longitude"]), float(row["latitude"]))),
                "bus-stops",
                {"route": row["route"]},
            )
            for row in csv.DictReader(lines)
        ]


def features(data: MapData, inputs: Inputs, ground: Ground) -> dict[str, list[Feature]]:
    if left := unplaced():
        raise ValueError(f"no file for the layers {sorted(left)}")
    known = app.load(inputs["app"])
    files: dict[str, list[Feature]] = {}

    def add(file: str, found: list[Feature]) -> None:
        files.setdefault(file, []).extend(found)

    for file, shape_layers in SHAPES.items():
        for name in shape_layers:
            add(file, shape_features(name, data["shapes"][name], ground))
    for file, mark_layers in MARKS.items():
        for mark_name in mark_layers:
            add(file, mark_features(mark_name, data["marks"][mark_name], ground))
    for station in data["stations"]:
        properties: Properties = {"name": station["name"], "optional": station["optional"]}
        add("ibx-stations", [feature(ground.spot(station["at"]), "ibx-stations", properties)])
    for stop in data["stops"]:
        if stop["system"] == "subway":
            named: Properties = {"name": stop["name"], "routes": stop["routes"]}
            add("subway-stations", [feature(ground.spot(stop["at"]), "subway-stations", named)])
    add("curves", curve_features("curve-radii", data["curves"], ground, approximate=True))
    stated = curve_features("pel-curve-radii", data["study_curves"], ground, approximate=False)
    add("study-2022", stated)
    stretch = data["temporal_separation"]
    ends: Properties = {"starts": stretch["starts"], "ends": stretch["ends"]}
    along = lines_at([ground.pixels(stretch["line"])])
    add("temporal-separation", [feature(along, "temporal-separation", ends)])
    for left, top, right, bottom in data["sheets"]:
        frame = np.array([(left, top), (right, top), (right, bottom), (left, bottom)])
        if area := area_at(Polygon(ground.pixels(frame))):
            add("base-map", [feature(area, "sheets", {"approximate": False})])
    for label in data["labels"]:
        lettering: Properties = {
            "text": label["text"],
            "angle": label["angle"],
            "bold": label["bold"],
        }
        add("labels", [feature(ground.spot(label["at"]), "labels", lettering)])
    add("osm-rail", rail_features(data, known, ground))
    files |= app_features(known, ground)
    for each in load_json(inputs["bus_routes"], list[Stretch]):
        lines = lines_at([np.array(line) for line in each["lines"]])
        add("bus-routes", [feature(lines, "bus-routes", {"routes": each["routes"]})])
    add("bus-stops", bus_stops(inputs["bus_stops"]))
    for outline in load_json(inputs["bridge_outlines"], list[Rings]):
        if area := area_at(filled([np.array(ring) for ring in outline])):
            add("nyc-bridges", [feature(area, "nyc-bridges", {})])
    add("shore", land_features("shore", load_json(inputs["shore"], Land)))
    add("land", land_features("land", load_json(inputs["land"], Land)))
    return files


class Riders(TypedDict):
    without_ibx: int
    with_ibx: int


class Loaded(TypedDict):
    route: str
    direction: str
    riders: dict[Year, dict[Peak, Riders]]
    pdf_pages: dict[Year, int]


class Changing(TypedDict):
    station: str
    routes: list[str]
    direction: str
    riders_with_ibx: dict[Year, dict[Peak, int]]
    pdf_pages: dict[Year, int]


class Crowding(TypedDict):
    entries: int
    exits: int
    volume_to_capacity: float
    level_of_service: str


class Element(TypedDict):
    code: str
    kind: str
    leads_to: NotRequired[str]
    today: NotRequired[dict[Peak, Crowding]]
    without_ibx: dict[Year, dict[Peak, Crowding]]
    with_ibx: dict[Year, dict[Peak, Crowding]]
    pdf_pages: dict[Year, int]


class Entrance(TypedDict):
    """An entrance matched to one of the DEIS's stairs."""

    coordinates: Position
    code: str
    certain: bool


class ExistingStation(TypedDict):
    name: str
    coordinates: list[Position]
    routes: list[str]
    ibx_station: str
    weekday_riders_2024: int
    transfers: list[Changing]
    elements: list[Element]
    entrances: list[Entrance]


class PublishedForecasts(TypedDict):
    stations: list[ExistingStation]
    subway_loads: list[Loaded]
    bus_loads: list[Loaded]
    bus_routes_near_ibx_stations: dict[str, list[str]]


def loaded(load: Load) -> Loaded:
    return {
        "route": load["route"],
        "direction": load["direction"],
        "riders": {
            year: {
                peak: {"without_ibx": without, "with_ibx": built}
                for peak, (without, built) in peaks.items()
            }
            for year, peaks in load["riders"].items()
        },
        "pdf_pages": load["pages"],
    }


def crowding(use: Use) -> Crowding:
    return {
        "entries": use["ins"],
        "exits": use["outs"],
        "volume_to_capacity": use["ratio"],
        "level_of_service": use["grade"],
    }


def by_peak(uses: dict[Peak, Use]) -> dict[Peak, Crowding]:
    return {peak: crowding(use) for peak, use in uses.items()}


def element(way: Way) -> Element:
    out: Element = {
        "code": way["code"],
        "kind": way["kind"],
        "without_ibx": {year: by_peak(uses) for year, uses in way["without"].items()},
        "with_ibx": {year: by_peak(uses) for year, uses in way["built"].items()},
        "pdf_pages": way["pages"],
    }
    if "leads" in way:
        out["leads_to"] = way["leads"]
    if "today" in way:
        out["today"] = by_peak(way["today"])
    return out


def forecasts_of(data: Forecasts, place: Callable[[Point], Position]) -> PublishedForecasts:
    return {
        "stations": [
            {
                "name": each["name"],
                "coordinates": [place(at) for at in each["at"]],
                "routes": each["routes"],
                "ibx_station": each["ibx"],
                "weekday_riders_2024": each["weekday"],
                "transfers": [
                    {
                        "station": row["station"],
                        "routes": row["routes"],
                        "direction": row["direction"],
                        "riders_with_ibx": row["riders"],
                        "pdf_pages": row["pages"],
                    }
                    for row in each["transfers"]
                ],
                "elements": [element(way) for way in each["ways"]],
                "entrances": [
                    {
                        "coordinates": place(door["at"]),
                        "code": door["code"],
                        "certain": door["certain"],
                    }
                    for door in each["doorways"]
                ],
            }
            for each in data["stations"]
        ],
        "subway_loads": [loaded(load) for load in data["subway"]],
        "bus_loads": [loaded(load) for load in data["buses"]],
        "bus_routes_near_ibx_stations": data["near"],
    }


type Cell = str | int | float
type Row = dict[str, Cell]

COLUMNS = (
    "forecast", "station", "ibx_station", "routes", "direction",
    "element", "element_kind", "leads_to",
    "scenario", "year", "peak", "measure", "value", "level_of_service", "pdf_page",
)  # fmt: skip


def load_rows(kind: str, loads: list[Loaded]) -> Iterable[Row]:
    for load in loads:
        for year, peaks in load["riders"].items():
            for peak, riders in peaks.items():
                shared: Row = {
                    "forecast": kind,
                    "routes": load["route"],
                    "direction": load["direction"],
                    "year": year,
                    "peak": peak,
                    "measure": "riders",
                    "pdf_page": load["pdf_pages"][year],
                }
                yield {**shared, "scenario": "without_ibx", "value": riders["without_ibx"]}
                yield {**shared, "scenario": "with_ibx", "value": riders["with_ibx"]}


def crowding_rows(shared: Row, peaks: dict[Peak, Crowding]) -> Iterable[Row]:
    for peak, use in peaks.items():
        here: Row = {**shared, "peak": peak}
        yield {**here, "measure": "entries", "value": use["entries"]}
        yield {**here, "measure": "exits", "value": use["exits"]}
        yield {
            **here,
            "measure": "volume_to_capacity",
            "value": use["volume_to_capacity"],
            "level_of_service": use["level_of_service"],
        }


def element_rows(shared: Row, each: Element) -> Iterable[Row]:
    here: Row = {
        **shared,
        "forecast": "crowding",
        "element": each["code"],
        "element_kind": each["kind"],
        "leads_to": each.get("leads_to", ""),
    }
    if "today" in each:
        yield from crowding_rows({**here, "scenario": "today"}, each["today"])
    for year, page in each["pdf_pages"].items():
        dated: Row = {**here, "year": year, "pdf_page": page}
        without, built = each["without_ibx"][year], each["with_ibx"][year]
        yield from crowding_rows({**dated, "scenario": "without_ibx"}, without)
        yield from crowding_rows({**dated, "scenario": "with_ibx"}, built)


def forecast_rows(data: PublishedForecasts) -> Iterable[Row]:
    """Every number in the forecasts, one in each row. A grade is beside the ratio it's for."""
    yield from load_rows("bus_load", data["bus_loads"])
    yield from load_rows("subway_load", data["subway_loads"])
    for station in data["stations"]:
        shared: Row = {"station": station["name"], "ibx_station": station["ibx_station"]}
        yield {
            **shared,
            "forecast": "weekday_riders",
            "routes": " ".join(station["routes"]),
            "scenario": "today",
            "year": "2024",
            "measure": "riders",
            "value": station["weekday_riders_2024"],
        }
        for transfer in station["transfers"]:
            for year, peaks in transfer["riders_with_ibx"].items():
                for peak, riders in peaks.items():
                    yield {
                        **shared,
                        "forecast": "transfers",
                        "routes": " ".join(transfer["routes"]),
                        "direction": transfer["direction"],
                        "scenario": "with_ibx",
                        "year": year,
                        "peak": peak,
                        "measure": "riders",
                        "value": riders,
                        "pdf_page": transfer["pdf_pages"][year],
                    }
        for each in station["elements"]:
            yield from element_rows(shared, each)


def write_csv(path: Path, rows: Iterable[Row]) -> None:
    with path.open("w", newline="") as lines:
        writer = csv.DictWriter(lines, COLUMNS, restval="", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(inputs: Inputs, out: Path) -> None:
    data = load_json(inputs["map"] / "map.json", MapData)
    ground = Ground(load_affine(inputs["affine"]))
    fit = load_json(inputs["affine"] / "map-to-state-plane.json", SavedFit)
    geo: Geo = {
        "fit_error_ft": round(fit["median_ft"], 1),
        "files": features(data, inputs, ground),
    }
    text = json.dumps(geo, separators=(",", ":"), ensure_ascii=False)
    (out / "geo.json").write_text(text)
    forecasts = forecasts_of(data["forecasts"], lambda at: ground.spot(at)["coordinates"])
    (out / "forecasts.json").write_text(json.dumps(forecasts, indent=1, ensure_ascii=False))
    write_csv(out / "forecasts.csv", forecast_rows(forecasts))


def step(data: Path, whole: Step, affine: Step) -> Step:
    return Step(
        "published",
        run,
        {
            "map": whole,
            "affine": affine,
            "app": data / "app-stations.json",
            "bridge_outlines": data / "bridge-outlines.json",
            "bus_routes": data / "bus-routes.json",
            "bus_stops": data / "bus-stops.csv",
            "shore": data / "shore.json",
            "land": data / "land.json",
        },
    )

"""What the DEIS expects of buses and the subway, from the tables of its Appendix 5D."""

import csv
import json
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Literal, NamedTuple, NotRequired, TypedDict, get_args

import numpy as np
from pyproj import Transformer

from ibx_deis.files import load_json, load_toml
from ibx_deis.geometry import Affine, Floats, load_affine, load_sheet_map, spot
from ibx_deis.mapdata import (
    Doorway,
    Forecasts,
    LirrRiders,
    Load,
    Peak,
    Point,
    Stop,
    Studied,
    Transfers,
    Use,
    Way,
    Year,
)
from ibx_deis.step import Inputs

NEAR = 1320  # feet: how close a bus stop has to be to an IBX station, a quarter mile
YEARS: tuple[Year, ...] = get_args(Year.__value__)
PEAKS: tuple[Peak, ...] = get_args(Peak.__value__)

type State = Literal["today", "without", "built"]
STATES: dict[str, State] = {
    "Existing Conditions": "today",
    "No Action": "without",
    "Action Alternative": "built",
}
BUSES: dict[str, Year] = {"5D-1": "2035", "5D-3": "2050"}
SUBWAY: dict[str, Year] = {"5D-2": "2035", "5D-4": "2050"}
TRANSFERS: dict[str, Year] = {"5D-5": "2035", "5D-6": "2050"}
SBS = re.compile(r"_?SBS$")  # which the MTA writes as a plus

NUMBER = r"-?[\d,]+"
TABLE = re.compile(r"^\s*Table (5D-\d+)\. (.*)")
PAGE = re.compile(r"=== PDF PAGE (\d+) ===")
BUS = re.compile(rf"^\s*(\S+) ([NSEW])-Bound ({NUMBER}) ({NUMBER}) {NUMBER} ({NUMBER}) ({NUMBER}) ")
TRAIN = re.compile(rf"^\s*([NS])-Bound ({NUMBER}) ({NUMBER}) {NUMBER} ({NUMBER}) ({NUMBER}) ")
CHANGE = re.compile(rf"^\s*(?:(.+?) \(([\w,]+)\) )?([NS])-Bound ({NUMBER}) ({NUMBER})$")
MEASURED = re.compile(
    r"^\s*(?P<name>.*?) ?[\d.]+ [\d.]+ (?P<ins>[\d,]+) (?P<outs>[\d,]+) [\d.]+ [\d.]+"
    r" (?P<ratio>\d+\.\d+) (?P<grade>[A-F])$"
)
UNBUILT = re.compile(r"^\s*(?P<name>.*?)(?: -){6,}$")
GATES = re.compile(
    r"(?P<code>CB-\w+) \d+ \d+ \d+ [\d,]+ [\d,]+ (?P<ins>[\d,]+) (?P<outs>[\d,]+) [\d.]+ [\d.]+"
    r" (?P<ratio>\d+\.\d+) (?P<grade>[A-F])$"
)
# What the columns on the left put in the middle of a stair's name: the peak, and the control area.
BESIDE = re.compile(r"^\s*(?:AM|PM) (?:CB[ -]?[A-Z]?-?\d+|R524) ?")
STAIR = re.compile(r"^(?P<code>(?:[A-Z]*\d+[AB]?)(?:/[A-Z]*\d+[AB]?)*) ?(?P<leads>.*)$")
# Between the rows of a table that goes on to another page.
FURNITURE = re.compile(
    r"^\s*(?:5D-\d+$|IBX Draft|Appendix 5D|(?:PEAK|HOUR|AREA|SURGE|EFFECTIVE|15-|MIN)\b"
    r"|(?:and |AM and |PM )*(?:PM )?(?:Peak )?Hours\)$)"
)
END = re.compile(r"^\s*(?:Key|Note|Source):")


TITLE = re.compile(
    rf"^(?P<station>.+?)(?: Station)? (?P<state>{'|'.join(STATES)}) Level of Service"
    r" \((?P<year>\d+) "
)
GATES_TITLE = "Transit Fare Array"
SAME_STATION = {"Bay Ridge Ave": "Bay Ridge Avenue"}  # written two ways
DIRECTIONS: dict[str, Literal["N", "S", "E", "W"]] = {"N": "N", "S": "S", "E": "E", "W": "W"}


class Line(NamedTuple):
    text: str
    page: int


class Table(NamedTuple):
    number: str
    title: str
    lines: list[Line]


class DoorwayFacts(TypedDict):
    place: tuple[float, float]  # its latitude and longitude in the MTA's data
    code: str
    certain: bool


class StationFacts(TypedDict):
    name: str
    names: list[str]
    routes: list[str]
    ibx: str
    weekday: int
    transfers: list[str]
    stairs: list[str]
    turnstiles: list[str]
    doorway: NotRequired[list[DoorwayFacts]]


class Facts(TypedDict):
    station: list[StationFacts]
    lirr: list[LirrRiders]


class Counted(NamedTuple):
    """One row of a table of stairs or turnstiles."""

    name: str
    peak: Peak
    use: Use | None  # `None` if it isn't built yet
    page: int


def tables(text: str) -> dict[str, Table]:
    """The tables by number, from a document's text with its pages marked."""
    found: dict[str, Table] = {}
    page = 0
    now: Table | None = None
    for line in text.splitlines():
        if marked := PAGE.match(line):
            page = int(marked[1])
        elif (titled := TABLE.match(line)) and "...." not in line:
            now = Table(titled[1], titled[2], [])
            found[now.number] = now
        elif now:
            now.lines.append(Line(line, page))
    return found


def number(text: str) -> int:
    return int(text.replace(",", ""))


def loads(found: Mapping[str, Table], which: Mapping[str, Year]) -> list[Load]:
    """The rows of the tables of bus or subway lines, with both years together."""
    rows: dict[tuple[str, str], Load] = {}
    for table, year in which.items():
        train = ""
        for i, (line, page) in enumerate(found[table].lines):
            if END.match(line):
                break
            if bus := BUS.match(line):
                route, direction, *counts = bus.groups()
                route = SBS.sub("+", route)
            elif row := TRAIN.match(line):
                direction, *counts = row.groups()
                # A line's name is between its two rows.
                if direction == "N":
                    train = found[table].lines[i + 1].text.strip()
                route = train
            else:
                continue
            am, am_built, pm, pm_built = map(number, counts)
            load = rows.setdefault(
                (route, direction),
                {"route": route, "direction": DIRECTIONS[direction], "riders": {}, "pages": {}},
            )
            if year in load["pages"]:
                raise ValueError(f"Table {table} has {route} {direction} twice")
            load["riders"][year] = {"am": (am, am_built), "pm": (pm, pm_built)}
            load["pages"][year] = page
    return [every_year(row["route"], row) for row in rows.values()]


def every_year[T: Load | Transfers | Way](name: str, row: T) -> T:
    if row["pages"].keys() != {*YEARS}:
        raise ValueError(f"{name} isn't in the tables for every year")
    return row


def transfers(found: Mapping[str, Table]) -> list[Transfers]:
    """People changing between the IBX and each subway station."""
    rows: dict[tuple[str, str], Transfers] = {}
    for table, year in TRANSFERS.items():
        station = ""
        routes: list[str] = []
        for line, page in found[table].lines:
            if END.match(line):
                break
            if not (row := CHANGE.match(line)):
                continue
            named, lines, direction, am, pm = row.groups()
            if named:
                station, routes = named, lines.split(",")
            change = rows.setdefault(
                (station + ",".join(routes), direction),
                {
                    "station": station,
                    "routes": routes,
                    "direction": "N" if direction == "N" else "S",
                    "riders": {},
                    "pages": {},
                },
            )
            change["riders"][year] = {"am": number(am), "pm": number(pm)}
            change["pages"][year] = page
    return [every_year(row["station"], row) for row in rows.values()]


def use(row: re.Match[str]) -> Use:
    ins, outs = number(row["ins"]), number(row["outs"])
    return {"ins": ins, "outs": outs, "ratio": float(row["ratio"]), "grade": row["grade"]}


def by_peak(table: str, rows: Sequence[tuple[str, Use | None, int]]) -> list[Counted]:
    """A table's rows, whose first half is the morning and the second the evening."""
    half = len(rows) // 2
    if not rows or [name for name, *_ in rows[:half]] != [name for name, *_ in rows[half:]]:
        raise ValueError(f"Table {table} doesn't have the same rows for both peaks")
    return [
        Counted(name, PEAKS[i >= half], used, page) for i, (name, used, page) in enumerate(rows)
    ]


def stairs(table: Table) -> list[Counted]:
    rows: list[tuple[str, Use | None, int]] = []
    for line, page in table.lines:
        if END.match(line):
            break
        if FURNITURE.match(line):
            continue
        text = BESIDE.sub("", line).strip()
        if row := MEASURED.match(text):
            rows.append((row["name"], use(row), page))
        elif row := UNBUILT.match(text):
            rows.append((row["name"], None, page))
        elif rows and text:
            name, used, before = rows[-1]
            rows[-1] = (f"{name} {text}", used, before)
    tidy = [(re.sub(r" ?- ?", "-", name), used, page) for name, used, page in rows]
    return by_peak(table.number, tidy)


def turnstiles(table: Table) -> list[Counted]:
    rows = [
        (row["code"], use(row), page)
        for line, page in table.lines
        if (row := GATES.search(line)) is not None
    ]
    return by_peak(table.number, rows)


def ways(found: Mapping[str, Table]) -> dict[str, list[Way]]:
    """The stairs by their station's name in the tables' titles, and the turnstiles by their own."""
    rows: dict[tuple[str, str], Way] = {}
    for table in found.values():
        if not (titled := TITLE.match(table.title)):
            continue
        gates = titled["station"] == GATES_TITLE
        state = STATES[titled["state"]]
        year: Year = "2035" if titled["year"] == "2035" else "2050"
        rows_of = turnstiles if gates else stairs
        for name, peak, used, page in rows_of(table):
            station = name if gates else SAME_STATION.get(titled["station"], titled["station"])
            coded = STAIR.match(name)
            code, leads = (coded["code"], coded["leads"]) if coded and not gates else (name, "")
            if new := re.match(r"New .*Stair", name):
                code, leads = new[0], name[new.end() :]
            kind = "turnstiles" if gates else "escalator" if code.startswith("E") else "stairs"
            way: Way = rows.setdefault(
                (station, name),
                {"code": code, "kind": kind, "without": {}, "built": {}, "pages": {}},
            )
            if leads := leads.strip(" ()"):
                way["leads"] = leads
            if used is None:
                continue
            if state == "today":
                # The tables for 2050 repeat the ones for 2035.
                if way.setdefault("today", {}).setdefault(peak, used) != used:
                    raise ValueError(f"{station} {name} is different today in Table {table.number}")
                continue
            way[state].setdefault(year, {})[peak] = used
            if state == "built":
                way["pages"][year] = page
    out: dict[str, list[Way]] = defaultdict(list)
    for (station, name), way in rows.items():
        out[station].append(every_year(name, way))
    return out


def doorway(facts: DoorwayFacts, doors: Path, affine: Affine, ways: list[Way]) -> Doorway:
    """Where an entrance is, refusing one that the MTA's data or the tables don't have."""
    with doors.open(newline="") as lines:
        known = {
            (float(row["entrance_latitude"]), float(row["entrance_longitude"]))
            for row in csv.DictReader(lines)
        }
    if facts["place"] not in known:
        raise ValueError(f"no entrance is at {facts['place']}")
    if all(way["code"] != facts["code"] for way in ways):
        raise ValueError(f"nothing is called {facts['code']}")
    [at] = affine.to_pixels(feet([facts["place"]]))
    return {"at": spot(at), "code": facts["code"], "certain": facts["certain"]}


def feet(places: list[tuple[float, float]]) -> Floats:
    """Latitudes and longitudes in the feet of the State Plane."""
    lat, lon = np.array(places, float).T
    turn = Transformer.from_crs(4326, 2263, always_xy=True)
    return np.column_stack(turn.transform(lon, lat))


def near(stops: Path, stations: Mapping[str, Floats], routes: set[str]) -> dict[str, list[str]]:
    """The routes that stop near each station, whose places are in feet."""
    with stops.open(newline="") as lines:
        rows = [row for row in csv.DictReader(lines) if row["route"] in routes]
    places = feet([(float(row["latitude"]), float(row["longitude"])) for row in rows])
    out: dict[str, list[str]] = {}
    for name, at in stations.items():
        close = np.hypot(*(places - at).T) < NEAR
        out[name] = sorted({row["route"] for row, is_in in zip(rows, close, strict=True) if is_in})
    return out


def studied(
    facts: StationFacts,
    stops: list[Stop],
    doors: Path,
    affine: Affine,
    changes: list[Transfers],
    known: Mapping[str, list[Way]],
) -> Studied:
    at: list[Point] = [
        stop["at"]
        for stop in stops
        if stop["system"] == "subway"
        and stop["name"] in facts["names"]
        and {*stop["routes"]} & {*facts["routes"]}
    ]
    ways = [way for name in (*facts["stairs"], *facts["turnstiles"]) for way in known[name]]
    return {
        "name": facts["name"],
        "names": facts["names"],
        "at": at,
        "routes": facts["routes"],
        "ibx": facts["ibx"],
        "weekday": facts["weekday"],
        "transfers": [row for row in changes if row["station"] in facts["transfers"]],
        "ways": ways,
        "doorways": [doorway(each, doors, affine, ways) for each in facts.get("doorway", [])],
    }


def run(inputs: Inputs, out: Path) -> None:
    found = tables((inputs["appendix"] / "document.txt").read_text())
    ibx = load_sheet_map(inputs["sheet_map"])["stations"]
    stops = load_json(inputs["stops"] / "stops.json", list[Stop])
    doors = inputs["entrances"] / "entrances.csv"
    facts = load_toml(inputs["stations"], Facts)
    listed, lirr = facts["station"], facts["lirr"]
    on_map = {stop["name"] for stop in stops if stop["system"] == "lirr"}
    if lost := {each["name"] for each in lirr} - on_map:
        raise ValueError(f"no LIRR station on the map is called {sorted(lost)}")
    changes, known = transfers(found), ways(found)
    buses = loads(found, BUSES)
    if lost := {row["station"] for row in changes} - {n for s in listed for n in s["transfers"]}:
        raise ValueError(f"no station has the transfers of {sorted(lost)}")
    named = {name for each in listed for name in (*each["stairs"], *each["turnstiles"])}
    if lost := known.keys() ^ named:
        raise ValueError(f"the stairs or turnstiles of {sorted(lost)} have no match")
    affine = load_affine(inputs["affine"])
    places = {each["name"]: affine.to_feet([each["at"]])[0] for each in ibx}
    close = near(inputs["bus_stops"], places, {row["route"] for row in buses})
    routes = {route for each in close.values() for route in each}
    lines = {route for each in listed for route in each["routes"]}
    data: Forecasts = {
        "stations": [studied(each, stops, doors, affine, changes, known) for each in listed],
        "lirr": lirr,
        "subway": [row for row in loads(found, SUBWAY) if row["route"] in lines],
        "buses": [row for row in buses if row["route"] in routes],
        "near": close,
    }
    (out / "forecasts.json").write_text(json.dumps(data, ensure_ascii=False))

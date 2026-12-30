"""The proposed stations, as `data/stations.toml` lists them."""

import math
from collections.abc import Sequence
from pathlib import Path
from typing import NotRequired, TypedDict

from ibx_deis.files import load_toml
from ibx_deis.mapdata import Point, Shape, Station
from ibx_deis.trace.forms import Form


class Proposed(TypedDict):
    name: str
    at: Point
    optional: NotRequired[bool]


class Listed(TypedDict):
    station: list[Proposed]


def load_stations(path: Path) -> list[Proposed]:
    return load_toml(path, Listed)["station"]


def titled(data: str, form: Form, stations: Sequence[Proposed]) -> Shape:
    """Part of a station's marker, with the name of the station it is nearest to."""
    nearest = min(stations, key=lambda station: math.dist(station["at"], form.middle))
    note = " (optional station)" if nearest.get("optional") else ""
    return {"d": data, "title": f"{nearest['name']}{note}: IBX station"}


def station_of(proposed: Proposed) -> Station:
    optional = proposed.get("optional", False)
    return {"name": proposed["name"], "at": proposed["at"], "optional": optional}

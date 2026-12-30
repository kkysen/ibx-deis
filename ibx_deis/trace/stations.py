"""The proposed stations, as `data/stations.toml` lists them."""

from pathlib import Path
from typing import NotRequired, TypedDict

from ibx_deis.files import load_toml
from ibx_deis.mapdata import Point, Station


class Proposed(TypedDict):
    name: str
    at: Point
    optional: NotRequired[bool]


class Listed(TypedDict):
    station: list[Proposed]


def load_stations(path: Path) -> list[Proposed]:
    return load_toml(path, Listed)["station"]


def station_of(proposed: Proposed) -> Station:
    optional = proposed.get("optional", False)
    return {"name": proposed["name"], "at": proposed["at"], "optional": optional}

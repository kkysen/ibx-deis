"""The proposed stations, as `data/stations.toml` lists them."""

from pathlib import Path
from typing import NotRequired, TypedDict

from ibx_deis.files import load_toml
from ibx_deis.mapdata import Point, Station
from ibx_deis.step import Setting


class Proposed(TypedDict):
    name: str
    at: Point
    optional: NotRequired[bool]
    platform_between: NotRequired[tuple[Point, Point]]  # where it is, if the DEIS draws none


class Listed(TypedDict):
    station: list[Proposed]


def load_stations(path: Path) -> list[Proposed]:
    return load_toml(path, Listed)["station"]


def station_of(proposed: Proposed) -> Station:
    optional = proposed.get("optional", False)
    return {"name": proposed["name"], "at": proposed["at"], "optional": optional}


def unprinted(path: Path) -> list[Setting]:
    """Where the platforms that the DEIS doesn't draw are, as a step's setting."""
    return [
        [list(end) for end in between]
        for proposed in load_stations(path)
        if (between := proposed.get("platform_between"))
    ]

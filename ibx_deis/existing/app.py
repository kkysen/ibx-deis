"""The MTA app's map of the subway, from `data/app-stations.json`, in feet."""

from pathlib import Path
from typing import NotRequired, TypedDict

from ibx_deis.files import load_json
from ibx_deis.mapdata import Point


class Outline(TypedDict):
    name: str
    outline: list[Point]


class Track(TypedDict):
    route: str
    line: list[Point]


class Entrance(TypedDict):
    at: Point
    corner: NotRequired[str]  # like "NE"
    streets: NotRequired[tuple[str, str]]


class AppMap(TypedDict):
    about: str
    stations: list[Outline]
    platforms: list[Outline]
    tracks: list[Track]
    entrances: list[Entrance]


def load(path: Path) -> AppMap:
    return load_json(path, AppMap)

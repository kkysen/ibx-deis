"""A name read off the map: what `read` makes, `merge` cleans up, and `place` uses."""

from pathlib import Path
from typing import TypedDict

from ibx_deis.files import load_json

READINGS = "map-labels.json"


class Reading(TypedDict):
    """The lettering's middle, size, and angle, in map pixels and degrees clockwise."""

    text: str
    score: float  # how sure the reading is, up to 1
    x: float
    y: float
    width: float
    height: float
    angle: float


def load_readings(folder: Path) -> list[Reading]:
    return load_json(folder / READINGS, list[Reading])

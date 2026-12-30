"""What tracing makes: shapes grouped by the color they are drawn in, and round impact markers."""

from pathlib import Path
from typing import Literal, TypedDict

from ibx_deis.files import load_json
from ibx_deis.mapdata import Point

type Group = Literal[
    # Ground cover
    "ground", "streets", "parks", "yard", "buildings", "platforms",
    # Symbols, by color: most colors are used for more than one thing
    "orange", "blue", "purple", "green", "pink", "red", "black",
]  # fmt: skip
type Impact = Literal["moderate", "severe"]

TRACED = "traced.json"


class Dot(TypedDict):
    at: Point
    radius: float
    impact: Impact


class Traced(TypedDict):
    shapes: dict[Group, list[str]]  # SVG path data
    dots: list[Dot]


def nothing() -> Traced:
    return {"shapes": {}, "dots": []}


def load_traced(folder: Path) -> Traced:
    return load_json(folder / TRACED, Traced)

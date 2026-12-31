"""New York City's Industrial Business Zones, from its Economic Development Corporation.

They are in EPSG:2263 feet.
"""

import json
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlencode

from pydantic import TypeAdapter

from ibx_deis.files import load_json
from ibx_deis.sources.arcgis import Geometry, Ring, ask
from ibx_deis.step import Inputs

SERVICE = (
    "https://services5.arcgis.com/OKgEWPlJhc3vFb8C/arcgis/rest/services"
    "/Industrial_Business_Zones_IBZ/FeatureServer/0/query"
)


class Attributes(TypedDict):
    name: str


class Feature(TypedDict):
    attributes: Attributes
    geometry: Geometry


class Answer(TypedDict):
    features: list[Feature]


class Zone(TypedDict):
    name: str
    rings: list[Ring]


def load(folder: Path) -> list[Zone]:
    return load_json(folder / "zones.json", list[Zone])


def run(_: Inputs, out: Path) -> None:
    query = {"where": "1=1", "outFields": "name", "outSR": "2263", "f": "json"}
    answer = TypeAdapter(Answer).validate_json(ask(f"{SERVICE}?{urlencode(query)}"))
    zones: list[Zone] = [
        {"name": f["attributes"]["name"], "rings": f["geometry"]["rings"]}
        for f in answer["features"]
    ]
    if not zones:
        raise RuntimeError("the city has no industrial zones")
    (out / "zones.json").write_text(json.dumps(zones))

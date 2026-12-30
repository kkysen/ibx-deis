"""Shapes of tax lots from the city's public MapPLUTO service, in EPSG:2263 feet."""

import json
import time
from pathlib import Path
from typing import NotRequired, TypedDict
from urllib.parse import urlencode
from urllib.request import urlopen

from pydantic import TypeAdapter

from ibx_deis.files import load_json
from ibx_deis.mapdata import Point
from ibx_deis.step import Inputs

SERVICE = (
    "https://services5.arcgis.com/GfwWNkhOj9bNBqoJ/arcgis/rest/services/MAPPLUTO"
    "/FeatureServer/0/query"
)

TRIES = 5
WAIT = 2  # seconds before trying again, doubling each time

type Ring = list[Point]


class Geometry(TypedDict):
    rings: list[Ring]


class Attributes(TypedDict):
    BBL: float


class Feature(TypedDict):
    attributes: Attributes
    geometry: Geometry


class Answer(TypedDict):
    features: NotRequired[list[Feature]]  # missing if the service failed
    exceededTransferLimit: NotRequired[bool]


class Lot(TypedDict):
    bbl: str  # borough, block, and lot, as one number
    rings: list[Ring]


class Area(TypedDict):
    lots: tuple[float, float, float, float]  # west, south, east, north


def ask(link: str) -> tuple[list[Feature], bool]:
    """What the service sends, and whether there is more. It fails now and then, so try again."""
    text = b""
    for attempt in range(TRIES):
        with urlopen(link, timeout=60) as reply:
            text = reply.read()
        answer = TypeAdapter(Answer).validate_json(text)
        if "features" in answer:
            return answer["features"], answer.get("exceededTransferLimit", False)
        time.sleep(WAIT * 2**attempt)
    raise RuntimeError(f"{link}: {text.decode()}")


def download(where: dict[str, str]) -> list[Lot]:
    """Every lot that a query matches. The service sends at most 2,000 at a time."""
    query = {"outFields": "BBL", "outSR": "2263", "orderByFields": "BBL", "f": "json", **where}
    out: list[Lot] = []
    more = True
    while more:
        found, more = ask(f"{SERVICE}?{urlencode({**query, 'resultOffset': str(len(out))})}")
        out += [
            {"bbl": str(int(f["attributes"]["BBL"])), "rings": f["geometry"]["rings"]}
            for f in found
        ]
        more = more and bool(found)
    if not out:
        raise RuntimeError(f"no lots for {where}")
    return out


def download_ids(ids: list[str]) -> dict[str, Lot]:
    found = {lot["bbl"]: lot for lot in download({"where": f"BBL IN ({','.join(ids)})"})}
    if missing := set(ids) - set(found):
        raise RuntimeError(f"the city has no lots {sorted(missing)}")
    return found


def load(folder: Path) -> list[Lot]:
    return load_json(folder / "lots.json", list[Lot])


def run_area(inputs: Inputs, out: Path) -> None:
    """The lots around one drawing."""
    box = load_json(inputs["settings"], Area)["lots"]
    lots = download(
        {
            "where": "1=1",
            "geometry": ",".join(f"{side:.0f}" for side in box),
            "geometryType": "esriGeometryEnvelope",
            "inSR": "2263",
        }
    )
    (out / "lots.json").write_text(json.dumps(lots))


class One(TypedDict):
    bbl: str


def run_one(inputs: Inputs, out: Path) -> None:
    bbl = load_json(inputs["settings"], One)["bbl"]
    (out / "lots.json").write_text(json.dumps(list(download_ids([bbl]).values())))

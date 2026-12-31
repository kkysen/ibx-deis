"""The data in the built website, if it's been built."""

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Literal, TypedDict
from zipfile import ZipFile

import pytest
from shapely.geometry import shape

from ibx_deis.files import load_json
from ibx_deis.publish import AROUND, Feature, PublishedForecasts, polygons_in

DATA = Path(__file__).resolve().parent.parent / "site" / "dist" / "data"

pytestmark = pytest.mark.skipif(not DATA.exists(), reason="the website isn't built")


class License(TypedDict):
    name: str


class About(TypedDict):
    path: str
    format: Literal["GeoJSON", "JSON", "CSV"]
    credit: str
    license: License | None


class Listed(About):
    bytes: int  # which a file can't say about itself


class Index(TypedDict):
    commit: str
    files: list[Listed]


class Collection(TypedDict):
    type: Literal["FeatureCollection"]
    metadata: About
    features: list[Feature]


def index() -> Index:
    return load_json(DATA / "index.json", Index)


def test_index() -> None:
    """Every file is listed, with its size, and is the same in the ZIP."""
    listed = {each["path"]: each for each in index()["files"]}
    archive = "ibx-deis-data.zip"
    assert {path.name for path in DATA.iterdir()} == {*listed, "index.json", archive}
    with ZipFile(DATA / archive) as whole:
        assert sorted(whole.namelist()) == sorted([*listed, "index.json"])
        for name, each in listed.items():
            assert (DATA / name).stat().st_size == each["bytes"]
            assert whole.read(name) == (DATA / name).read_bytes()


def test_geojson() -> None:
    west, south, east, north = AROUND
    for each in index()["files"]:
        if each["format"] != "GeoJSON":
            continue
        found = load_json(DATA / each["path"], Collection)
        assert found["metadata"]["path"] == each["path"]
        assert found["features"]
        for feature in found["features"]:
            what = f"{each['path']}: {feature['properties']}"
            geometry = shape({**feature["geometry"]})
            assert geometry.is_valid, what
            assert not geometry.is_empty, what
            left, bottom, right, top = geometry.bounds
            assert west < left <= right < east, what
            assert south < bottom <= top < north, what
            assert all(part.exterior.is_ccw for part in polygons_in(geometry)), what


def test_openstreetmap_has_its_license() -> None:
    for each in index()["files"]:
        theirs = "OpenStreetMap" in each["credit"]
        named = each["license"]["name"] if each["license"] else ""
        assert theirs == ("ODbL" in named), each["path"]
        assert theirs or not each["path"].startswith("osm-")


type Tree = dict[str, Tree] | list[Tree] | str | int | float | bool

NOT_FORECASTS = {"pdf_pages", "coordinates", "entrances", "bus_routes_near_ibx_stations"}


def numbers(tree: Tree) -> list[float]:
    if isinstance(tree, dict):
        return [n for key, part in tree.items() if key not in NOT_FORECASTS for n in numbers(part)]
    if isinstance(tree, list):
        return [n for part in tree for n in numbers(part)]
    return [float(tree)] if isinstance(tree, int | float) else []


def test_same_forecasts() -> None:
    load_json(DATA / "forecasts.json", PublishedForecasts)
    tree: Tree = json.loads((DATA / "forecasts.json").read_text())
    with (DATA / "forecasts.csv").open(newline="") as lines:
        values = [float(row["value"]) for row in csv.DictReader(lines)]
    assert len(values) > 1000
    assert Counter(values) == Counter(numbers(tree))

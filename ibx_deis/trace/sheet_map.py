"""Put together everything that the DEIS maps themselves show."""

import json
from pathlib import Path

import numpy as np

from ibx_deis.cache import Inputs
from ibx_deis.files import load_json
from ibx_deis.geometry import SheetMap
from ibx_deis.labels.placed import load_texts
from ibx_deis.mapdata import Point
from ibx_deis.raster import open_raster
from ibx_deis.sheets.catalog import load_catalog
from ibx_deis.trace.sort import Oddities, sort
from ibx_deis.trace.stations import load_stations, station_of
from ibx_deis.trace.traced import load_traced


def run(inputs: Inputs, out: Path) -> None:
    raster = open_raster(inputs["map"])
    catalog = load_catalog(inputs["catalog"])
    stations = load_stations(inputs["stations"])
    corridor = np.array(load_json(inputs["corridor"] / "corridor.json", list[Point]))
    oddities = Oddities(
        dotted_tracks=[each["box"] for each in catalog["dotted_tracks"]],
        leftover_lettering=[each["box"] for each in catalog["leftover_lettering"]],
    )
    found = sort(load_traced(inputs["traced"]), corridor, stations, oddities)
    result: SheetMap = {
        "width": raster.width,
        "height": raster.height,
        "shapes": found.shapes,
        "marks": found.marks,
        "labels": [text["label"] for text in load_texts(inputs["text"])],
        "stations": [station_of(station) for station in stations],
    }
    (out / "sheet-map.json").write_text(json.dumps(result, separators=(",", ":")))

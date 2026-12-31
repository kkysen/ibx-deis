"""Put every layer together into `map.json`, as `mapdata.MapData`."""

import json
from pathlib import Path
from typing import get_args

from ibx_deis.files import load_json
from ibx_deis.geometry import (
    HEIGHT,
    Layers,
    Registration,
    from_sheet,
    load_affine,
    load_registration,
    load_sheet_map,
    spot,
)
from ibx_deis.mapdata import (
    Curve,
    Forecasts,
    MapData,
    Mark,
    MarkLayer,
    Point,
    Shape,
    ShapeLayer,
    Stop,
    Stretch,
)
from ibx_deis.sheets.catalog import Catalog, load_catalog
from ibx_deis.step import Inputs, Step
from ibx_deis.trace.smooth import REDRAWN

# Drawn from other parts of the map's data, not from shapes.
OTHERWISE: set[ShapeLayer] = {"curve-radii", "pel-curve-radii"}
WHOLE_LINE = "11C"  # the appendix whose maps cover all of it
LAYERS = "layers-"  # how the names of inputs that hold layers start


def together(parts: list[Layers]) -> Layers:
    """All the parts' layers, refusing any that is missing or made twice."""
    shapes: dict[ShapeLayer, list[Shape]] = {}
    marks: dict[MarkLayer, list[Mark]] = {}
    for part in parts:
        if twice := (shapes.keys() & part["shapes"].keys()) | (marks.keys() & part["marks"].keys()):
            raise ValueError(f"made twice: {sorted(twice)}")
        shapes |= part["shapes"]
        marks |= part["marks"]
    missing = {*get_args(ShapeLayer.__value__)} - shapes.keys() - OTHERWISE
    missing |= {*get_args(MarkLayer.__value__)} - marks.keys()
    if missing:
        raise ValueError(f"nothing makes {sorted(missing)}")
    return {"shapes": shapes, "marks": marks}


def frames(catalog: Catalog, registration: Registration) -> list[tuple[float, float, float, float]]:
    """Where the maps that cover the whole line are, from south to north."""
    left, top, right, bottom = catalog["appendix"][WHOLE_LINE]["frame"]
    out: list[tuple[float, float, float, float]] = []
    for sheet in catalog["sheet"]:
        if sheet["appendix"] == WHOLE_LINE:
            corners = [(left, top), (right, bottom)]
            low, high = from_sheet(registration, WHOLE_LINE, sheet["page"], corners)
            out.append((*spot(low), *spot(high)))
    return out


def run(inputs: Inputs, out: Path) -> None:
    sheet_map = load_sheet_map(inputs["sheet_map"])
    if sheet_map["height"] != HEIGHT:
        raise ValueError(f"the map is {sheet_map['height']} pixels tall, not {HEIGHT}")
    redrawn = load_json(inputs["redrawn"] / REDRAWN, dict[ShapeLayer, list[Shape]])
    known: tuple[ShapeLayer, ...] = get_args(ShapeLayer.__value__)
    traced = sheet_map["shapes"]
    drawn = {name: traced[name] for name in known if name in traced} | redrawn
    layers = together(
        [
            {"shapes": drawn, "marks": sheet_map["marks"]},
            *(
                load_json(path / "layers.json", Layers)
                for name, path in inputs.items()
                if name.startswith(LAYERS)
            ),
        ]
    )
    stretch = inputs["temporal_separation"] / "temporal-separation.json"
    data: MapData = {
        "width": sheet_map["width"],
        "height": sheet_map["height"],
        "feet_per_pixel": round(load_affine(inputs["affine"]).feet_per_pixel, 4),
        "shapes": layers["shapes"],
        "marks": layers["marks"],
        "labels": sheet_map["labels"],
        "stations": sheet_map["stations"],
        "sheets": frames(
            load_catalog(inputs["catalog"]), load_registration(inputs["registration"])
        ),
        "stops": load_json(inputs["stops"] / "stops.json", list[Stop]),
        "curves": load_json(inputs["curves"] / "curves.json", list[Curve]),
        "study_curves": load_json(inputs["study_curves"] / "curves.json", list[Curve]),
        "temporal_separation": load_json(stretch, Stretch),
        "forecasts": load_json(inputs["forecasts"] / "forecasts.json", Forecasts),
        "corridor": load_json(inputs["corridor"] / "corridor.json", list[Point]),
    }
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    (out / "map.json").write_text(text)


def step(
    catalog: Path,
    sheet_map: Step,
    affine: Step,
    parts: dict[str, Step],
    layers: dict[str, Step],
) -> Step:
    """`parts` are all the inputs that `run` names, besides these."""
    named = {f"{LAYERS}{name}": made for name, made in layers.items()}
    return Step(
        "map", run, {"catalog": catalog, "sheet_map": sheet_map, "affine": affine, **parts, **named}
    )

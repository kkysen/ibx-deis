"""The steps that trace the joined map and sort what's found."""

from pathlib import Path

from ibx_deis.sheets.catalog import dotted_boxes
from ibx_deis.step import Step
from ibx_deis.trace import footprints, join, smooth, windows
from ibx_deis.trace.outlines import CORE
from ibx_deis.trace.sheet_map import run as put_together
from ibx_deis.trace.stations import unprinted


def traced(joined_map: Step, height: int, text: Step) -> Step:
    """The shapes on a map at most `height` pixels tall."""
    inputs = {"map": joined_map, "text": text}
    rows = {
        f"row-{top:05d}": Step(f"traced-{top:05d}", windows.run, inputs, {"top": top})
        for top in range(0, height, CORE)
    }
    return Step("traced", join.run, rows)


def sheet_map(data: Path, joined_map: Step, height: int, text: Step, corridor: Step) -> Step:
    """`sheet-map.json`: a `geometry.SheetMap`. `corridor` makes `corridor.json`."""
    return Step(
        "sheet-map",
        put_together,
        {
            "catalog": data / "sheets.toml",
            "stations": data / "stations.toml",
            "map": joined_map,
            "traced": traced(joined_map, height, text),
            "text": text,
            "corridor": corridor,
        },
    )


def redrawn(data: Path, sheet_map: Step, text: Step, osm: Step, affine: Step) -> Step:
    """The layers that take the place of what's traced."""
    inputs = {"osm": osm, "affine": affine, "sheet_map": sheet_map}
    buildings = Step("footprints", footprints.run, inputs)
    return Step(
        "redrawn",
        smooth.run,
        {
            "sheet_map": sheet_map,
            "text": text,
            "buildings": buildings,
            "details": data / "track_details.toml",
        },
        {"dotted": dotted_boxes(data), "unprinted": unprinted(data / "stations.toml")},
    )

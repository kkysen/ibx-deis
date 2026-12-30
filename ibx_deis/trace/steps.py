"""The steps that trace the joined map and sort what's found."""

from pathlib import Path

from ibx_deis.cache import Step
from ibx_deis.trace import join, windows
from ibx_deis.trace.outlines import CORE
from ibx_deis.trace.sheet_map import run as put_together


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

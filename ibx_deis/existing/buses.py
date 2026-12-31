"""The bus routes that the DEIS has forecasts for, from the MTA's data.

Routes that share a street are one line there, with all of their names.
"""

import json
from pathlib import Path

import numpy as np
from pyproj import Transformer
from shapely import LineString

from ibx_deis.files import load_json
from ibx_deis.geometry import (
    MARGIN,
    Floats,
    Layers,
    load_affine,
    load_registration,
    page_size,
    path_data,
    touches_page,
)
from ibx_deis.mapdata import Shape
from ibx_deis.sources.bus_routes import Stretch
from ibx_deis.step import Inputs


def title(routes: list[str]) -> str:
    """Hover text, which `site/forecasts.ts` reads the routes from."""
    *rest, last = sorted(routes, key=order)
    if not rest:
        return f"{last} bus"
    return f"{', '.join(rest)}{',' if len(rest) > 1 else ''} and {last} buses"


def order(route: str) -> tuple[str, int, str]:
    """Puts B6 before B11, and B44 before B44+."""
    letters = route.rstrip("+0123456789")
    return letters, int(route[len(letters) :].rstrip("+")), route


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    size = page_size(load_registration(inputs["registration"]))
    turn = Transformer.from_crs(4326, 2263, always_xy=True)
    stretches: list[tuple[list[str], list[Floats]]] = []
    for each in load_json(inputs["routes"], list[Stretch]):
        lines = [
            affine.to_pixels(np.column_stack(turn.transform(*np.transpose(line))))
            for line in each["lines"]
        ]
        near = [line for line in lines if touches_page(line, size, MARGIN)]
        if near:
            stretches.append((each["routes"], near))
    shapes: list[Shape] = [
        {
            "d": "".join(
                path_data(np.array(LineString(line).simplify(1).coords)) for line in lines
            ),
            "title": title(routes),
        }
        for routes, lines in stretches
    ]
    layers: Layers = {"shapes": {"bus-routes": shapes}, "marks": {}}
    (out / "layers.json").write_text(json.dumps(layers))

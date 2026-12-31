"""The Industrial Business Zones near the line."""

import json
from pathlib import Path

import numpy as np
from shapely import MultiPoint, Polygon, box

from ibx_deis.files import load_json
from ibx_deis.geometry import (
    Affine,
    Floats,
    Layers,
    load_affine,
    load_registration,
    page_size,
    path_data,
)
from ibx_deis.mapdata import Point, Shape
from ibx_deis.sources import zones
from ibx_deis.step import Inputs

NEAR = 5280  # feet from the freight line
TITLE = "{name} Industrial Business Zone (IBZ), designated by New York City"


def near(
    found: list[zones.Zone], line: Floats, affine: Affine, size: tuple[int, int]
) -> list[Shape]:
    """Each zone that comes close to the line, given in map pixels, cut off at the page's edge."""
    corridor, page = MultiPoint(line), box(0, 0, *size)
    shapes: list[Shape] = []
    for zone in found:
        rings = [Polygon(affine.to_pixels(np.array(ring))).buffer(0) for ring in zone["rings"]]
        # The service lists a zone's holes among its outlines.
        whole = rings[0]
        for ring in rings[1:]:
            whole = whole.symmetric_difference(ring)
        if whole.distance(corridor) * affine.feet_per_pixel > NEAR:
            continue
        shown = whole.intersection(page)
        parts = [part for part in getattr(shown, "geoms", [shown]) if isinstance(part, Polygon)]
        edges = [edge for part in parts for edge in (part.exterior, *part.interiors)]
        data = "".join(
            path_data(np.array(e.coords)[:-1], close=True) for e in edges if len(e.coords)
        )
        if data:
            shapes.append({"d": data, "title": TITLE.format(name=zone["name"])})
    return shapes


def run(inputs: Inputs, out: Path) -> None:
    line = np.array(load_json(inputs["corridor"] / "corridor.json", list[Point]))
    size = page_size(load_registration(inputs["registration"]))
    shapes = near(zones.load(inputs["zones"]), line, load_affine(inputs["affine"]), size)
    layers: Layers = {"shapes": {"industrial-zones": shapes}, "marks": {}}
    (out / "layers.json").write_text(json.dumps(layers, ensure_ascii=False))

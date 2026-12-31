"""The streets, land, and water around the DEIS's maps.

On the map itself they're shapes, which stay sharp.
Past the edges of the map's page, where nothing else is, they're a picture: `context.webp`.
"""

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageColor
from pyproj import Transformer
from shapely import LineString, Polygon, box, line_merge, unary_union
from shapely.geometry.base import BaseGeometry

from ibx_deis.existing.rail import load
from ibx_deis.files import load_json
from ibx_deis.geometry import (
    Affine,
    Floats,
    Layers,
    lines_in,
    load_affine,
    load_registration,
    load_sheet_map,
    page_size,
    path_data,
    rings,
    shape_of,
)
from ibx_deis.mapdata import Shape
from ibx_deis.sources.land import Land
from ibx_deis.step import Inputs

# The page's `site/overview.ts` has the margin too, and `map/layers.ts` the colors and the width.
MARGIN = 5000  # map pixels on every side
SCALE = 25  # map pixels per pixel of the picture
PAPER = "#e9eef3"
WATER = "#c3d7e8"
WIDTH = 25  # map pixels: how wide a street is
SEAM = 10  # map pixels: gaps between the DEIS's maps that are only from tracing them
CLOSE = 2  # map pixels that a line can be off by, to have fewer points
SMALLEST = 200  # square map pixels


def areas(geometry: BaseGeometry) -> list[Polygon]:
    parts = getattr(geometry, "geoms", [geometry])
    return [part for part in parts if isinstance(part, Polygon) and part.area > SMALLEST]


def land_of(shore: Land, affine: Affine) -> BaseGeometry:
    """The land, in map pixels."""
    turn = Transformer.from_crs(4326, 2263, always_xy=True)
    whole: BaseGeometry = Polygon()
    for ring in (ring for parts in shore.values() for ring in parts):
        lon, lat = np.array(ring, float).T
        points = affine.to_pixels(np.column_stack(turn.transform(lon, lat)))
        # A hole comes after what it's in.
        whole = whole.symmetric_difference(Polygon(points).buffer(0))
    return whole


def covered(ground: list[Shape]) -> BaseGeometry:
    """What the DEIS's maps cover, without the gaps in their ground."""
    parts = [
        Polygon(ring).buffer(0) for each in ground for ring in rings(each["d"]) if len(ring) > 2
    ]
    whole = unary_union(parts).buffer(SEAM).buffer(-SEAM)
    return unary_union([Polygon(part.exterior) for part in areas(whole)])


def streets_in(streets: list[Floats], area: BaseGeometry) -> list[LineString]:
    lines = [line for line in map(LineString, streets) if line.intersects(area)]
    joined = line_merge(unary_union(lines)).intersection(area).simplify(CLOSE)
    return [line for line in lines_in(joined) if line.length > CLOSE]


def area_shape(area: Polygon) -> Shape:
    edges = (area.exterior, *area.interiors)
    return {"d": "".join(path_data(np.array(e.coords)[:-1], close=True) for e in edges)}


def picture(streets: list[Floats], water: BaseGeometry, size: tuple[int, int]) -> Image.Image:
    """The streets on the land, and the water, with the margin on every side."""
    whole = np.array(size) + 2 * MARGIN
    w, h = np.rint(whole / SCALE).astype(int)

    def placed(points: Floats) -> np.ndarray[tuple[int, ...], np.dtype[np.int32]]:
        # Keep four fractional bits so that the diagonals stay smooth.
        return np.rint((points + MARGIN) * (w, h) / whole * 16).astype(np.int32)

    image = np.full((h, w, 3), ImageColor.getrgb(PAPER), dtype=np.uint8)
    edges = [
        placed(np.array(edge.coords))
        for part in areas(water)
        for edge in (part.exterior, *part.interiors)
    ]
    if edges:
        cv2.fillPoly(image, edges, ImageColor.getrgb(WATER), cv2.LINE_AA, 4)
    lines = [placed(street) for street in streets]
    cv2.polylines(image, lines, False, (255, 255, 255), 1, cv2.LINE_AA, 4)
    return Image.fromarray(image)


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    width, height = size = page_size(load_registration(inputs["registration"]))
    page = box(0, 0, width, height)
    streets = [
        affine.to_pixels(np.array(way["xy"]))
        for way in load(inputs["osm"])
        if way["kind"] == "street" and len(way["xy"]) > 1
    ]
    around = box(-MARGIN, -MARGIN, width + MARGIN, height + MARGIN)
    water = around.difference(land_of(load_json(inputs["shore"], Land), affine)).simplify(CLOSE)
    ground = covered(load_sheet_map(inputs["sheet_map"])["shapes"]["ground"])
    corners = np.array(page.exterior.coords)[:-1]
    layers: Layers = {
        "shapes": {
            "land": [shape_of(corners, close=True)],
            "other-streets": [
                shape_of(np.array(line.coords))
                for line in streets_in(streets, page.difference(ground))
            ],
            "water": [area_shape(part) for part in areas(water.intersection(page))],
        },
        "marks": {},
    }
    (out / "layers.json").write_text(json.dumps(layers))
    picture(streets, water, size).save(out / "context.webp", lossless=True)

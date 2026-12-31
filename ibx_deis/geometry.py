"""The map's two coordinate systems, and the SVG paths its shapes are kept as.

Feet are EPSG:2263, the New York State Plane, with y pointing north.
Map pixels have y pointing down.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict

import numpy as np
from numpy.typing import NDArray
from shapely import LineString, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import linemerge

from ibx_deis.files import load_json
from ibx_deis.mapdata import Label, Mark, MarkLayer, Point, Shape, ShapeLayer, Station

type Floats = NDArray[np.float64]
type Bools = NDArray[np.bool_]
type Spots = Floats | Sequence[Point]

HEIGHT = 30000  # the map's height in pixels, which the joined sheets are shrunk to
# Map pixels past every side of the page that the web page shows too, as `site/overview.ts` has it.
MARGIN = 5000


class Layers(TypedDict):
    """Some of the map's layers, as the step that makes them writes them."""

    shapes: dict[ShapeLayer, list[Shape]]
    marks: dict[MarkLayer, list[Mark]]


# The black outlines of symbols, traced by themselves, which the map draws as their own edges,
# and everything else that is black, such as lettering, which it leaves out.
type EdgeLayer = Literal[
    "other-lines",
    "substations-edge", "moderate-edge", "severe-edge", "indoor-edge",
    "ibx-stations", "ibx-stations-edge",
]  # fmt: skip
type TracedLayer = ShapeLayer | EdgeLayer


class SheetMap(TypedDict):
    """What is traced from the DEIS maps themselves."""

    width: int
    height: int
    shapes: dict[TracedLayer, list[Shape]]
    marks: dict[MarkLayer, list[Mark]]
    labels: list[Label]
    stations: list[Station]


def load_sheet_map(folder: Path) -> SheetMap:
    return load_json(folder / "sheet-map.json", SheetMap)


class SavedAffine(TypedDict):
    map_px_to_epsg2263_ft: tuple[tuple[float, float, float], tuple[float, float, float]]


@dataclass(frozen=True)
class Affine:
    """From map pixels to feet, and back."""

    matrix: Floats

    def to_feet(self, pixels: Spots) -> Floats:
        return np.asarray(pixels, float) @ self.matrix[:, :2].T + self.matrix[:, 2]

    def to_pixels(self, feet: Spots) -> Floats:
        return (np.asarray(feet, float) - self.matrix[:, 2]) @ np.linalg.inv(self.matrix[:, :2]).T

    @property
    def feet_per_pixel(self) -> float:
        return float(np.sqrt(abs(np.linalg.det(self.matrix[:, :2]))))


def load_affine(folder: Path) -> Affine:
    saved = load_json(folder / "map-to-state-plane.json", SavedAffine)
    return Affine(np.array(saved["map_px_to_epsg2263_ft"], float))


class Sheet(TypedDict):
    appendix: str
    page: int
    ft_per_px: float
    offset_ft: tuple[float, float]


class Registration(TypedDict):
    """Where each sheet goes in the joined map before it is shrunk."""

    mosaic_ft_per_px: float
    mosaic_size_px: tuple[int, int]
    sheets: list[Sheet]


def load_registration(folder: Path) -> Registration:
    return load_json(folder / "map-registration.json", Registration)


def page_size(registration: Registration) -> tuple[int, int]:
    """The map's width and height in pixels."""
    width, height = registration["mosaic_size_px"]
    return int(width * HEIGHT / height), HEIGHT


def from_sheet(registration: Registration, appendix: str, page: int, pixels: Spots) -> Floats:
    """Map pixels of points in a sheet's image."""
    [sheet] = (s for s in registration["sheets"] if s["appendix"] == appendix and s["page"] == page)
    shrink = HEIGHT / registration["mosaic_size_px"][1] / registration["mosaic_ft_per_px"]
    return (np.asarray(pixels, float) * sheet["ft_per_px"] + sheet["offset_ft"]) * shrink


def dense(line: Spots, step: float) -> Floats:
    """Points no more than about `step` apart along a line."""
    points = np.asarray(line, float)
    parts = [
        np.linspace(a, b, max(2, int(np.linalg.norm(b - a) / step)))
        for a, b in zip(points, points[1:], strict=False)
    ]
    return np.concatenate(parts) if parts else points


def every(line: LineString, step: float, *, end: bool = False) -> Floats:
    """Points at each `step` along a line, perhaps with one at the end if it falls there."""
    stop = line.length + 1 if end else line.length
    return np.array([line.interpolate(d).coords[0] for d in np.arange(0, stop, step)])


def length(line: Floats) -> float:
    return float(np.linalg.norm(np.diff(line, axis=0), axis=1).sum())


def on_page(point: Point, size: tuple[int, int]) -> bool:
    return 0 < point[0] < size[0] and 0 < point[1] < size[1]


def touches_page(points: Floats, size: tuple[int, int], margin: float = 0) -> bool:
    """Whether the box around some points overlaps the page, or a margin around it."""
    low, high = points.min(axis=0), points.max(axis=0)
    return bool((high >= -margin).all() and (low <= np.add(size, margin)).all())


def path_data(points: Spots, *, close: bool = False) -> str:
    """An SVG path, to a tenth of a pixel. Steps from point to point are shorter than places."""
    tenths = np.round(np.asarray(points, float) * 10).astype(int)
    x, y = (tenths[0] / 10).tolist()
    steps = np.diff(tenths, axis=0)
    moves = " ".join(f"{step / 10:g}" for step in steps[steps.any(axis=1)].ravel().tolist())
    return f"M{x:g} {y:g}" + (f"l{moves}" if moves else "") + ("z" if close else "")


def shape_of(points: Spots, title: str = "", *, close: bool = False) -> Shape:
    data = path_data(points, close=close)
    return {"d": data, "title": title} if title else {"d": data}


def spot(point: Spots) -> Point:
    x, y = np.asarray(point, float).round(1).tolist()
    return x, y


def spots(points: Spots) -> list[Point]:
    return [spot(point) for point in np.asarray(points, float)]


def rings(data: str) -> list[Floats]:
    """The points of each part of a path, in either form the map has: `ML` or `Ml`."""
    out: list[Floats] = []
    for part in data.split("M")[1:]:
        text = part.rstrip("z")
        if "l" in text:
            head, steps = text.split("l")
            moves = np.array(steps.split(), float).reshape(-1, 2)
            out.append(np.vstack((np.array(head.split(), float), moves)).cumsum(axis=0))
        else:
            out.append(np.array(text.replace("L", " ").split(), float).reshape(-1, 2))
    return out


def outline(geometry: BaseGeometry) -> Floats:
    """The outer edge of a shape in one piece, without its first point again at the end."""
    if not isinstance(geometry, Polygon):
        raise TypeError(f"a {geometry.geom_type} isn't one shape")
    return np.array(geometry.exterior.coords)[:-1]


def lines_in(geometry: BaseGeometry) -> list[LineString]:
    parts = getattr(geometry, "geoms", [geometry])
    return [part for part in parts if isinstance(part, LineString) and not part.is_empty]


def joined_lines(geometry: BaseGeometry) -> list[LineString]:
    """The lines in a geometry, joined where they meet."""
    lines = lines_in(geometry)
    return lines_in(linemerge(lines)) if len(lines) > 1 else lines

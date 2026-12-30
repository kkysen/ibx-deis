"""The curves whose radii are labeled, traced from the red tracks on the DEIS noise maps."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

import cv2
import numpy as np
from scipy.ndimage import map_coordinates, median_filter, uniform_filter1d
from skimage.morphology import skeletonize

from ibx_deis.drawings import pictures
from ibx_deis.drawings.circle import arc, fit_circle, rounded, uncertainty
from ibx_deis.files import load_json, load_toml
from ibx_deis.geometry import Bools, Floats, from_sheet, load_registration, path_data, spot
from ibx_deis.mapdata import Curve, Point
from ibx_deis.raster import Bytes
from ibx_deis.step import Inputs

type Pixel = tuple[int, int]  # row and column
type Followed = Literal["track", "middle", "right"]

STEP = 4.0  # feet between points of a curve
SCALE_ERROR = 0.005  # of the maps' scale: the city's tax lots agree with it within 0.2%
SIDE = 4.5  # pixels to each side of a traced line to look for its ink
INK = 60  # how much redder than gray counts as a track's ink
BREAK = 160.0  # feet: the longest break in the tracks to carry on over
# The two appendices' pictures are at different resolutions.
# How far down each picture the map goes, the width of impact symbols, and pixels to App. 11C's one.
BOTTOM = {"11C": 0.838, "11E": 0.815}
SYMBOL = {"11C": 13, "11E": 21}
UNIT = {"11C": 1.0, "11E": 1.64}

Line = TypedDict("Line", {"track": Followed, "from": Point, "to": Point})


class Listed(TypedDict):
    appendix: str
    page: int
    text: str  # with {} where each line's radius goes
    size: float
    offset: Point
    lines: list[Line]
    longest_break: NotRequired[float]


class Arc(TypedDict):
    points: list[Point]
    radius: float  # pixels of the sheet's picture
    error: float  # its standard error, in pixels


class Catalog(TypedDict):
    curve: list[Listed]


class Settings(TypedDict):
    appendix: str
    page: int
    feet_per_pixel: float
    longest_break: float
    lines: list[Line]


def load_catalog(path: Path) -> list[Listed]:
    return load_toml(path, Catalog)["curve"]


def red_mask(image: Bytes, appendix: str) -> Bools:
    """Red ink inside the map's frame, without filled impact symbols."""
    b, g, r = (image[:, :, i].astype(np.int16) for i in range(3))
    red = (r > 165) & (r - g > 85) & (r - b > 85) & (np.abs(g - b) < 60)
    height, width = red.shape
    margin = round(width * 0.012)
    red[round(height * BOTTOM[appendix]) :] = False
    red[:margin] = False
    red[:, :margin] = False
    red[:, width - margin :] = False
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (SYMBOL[appendix],) * 2)
    blobs = cv2.morphologyEx(red.astype(np.uint8), cv2.MORPH_OPEN, kernel)
    grow = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    return red & (cv2.dilate(blobs, grow) == 0)


def solid_lines(mask: Bools, unit: float) -> Bools:
    """The mask without its dots and dashes."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    size = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT])
    long = size > 22 * unit
    long[0] = False
    return np.isin(labels, np.flatnonzero(long))


def neighbors(p: Pixel, on: set[Pixel]) -> list[Pixel]:
    y, x = p
    out = [q for q in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)) if q in on]
    for dy in (-1, 1):
        for dx in (-1, 1):
            q = (y + dy, x + dx)
            if q in on and (y + dy, x) not in on and (y, x + dx) not in on:
                out.append(q)
    return out


def trace(lines: Bools, unit: float) -> list[Floats]:
    """Thin lines to one pixel, split them at junctions, and rejoin those that run straight on."""
    ys, xs = np.nonzero(skeletonize(lines))
    on: set[Pixel] = {(int(y), int(x)) for y, x in zip(ys, xs, strict=True)}
    links = {p: neighbors(p, on) for p in on}
    nodes = {p for p, near in links.items() if len(near) != 2}
    used: set[tuple[Pixel, Pixel]] = set()
    branches: list[list[Pixel]] = []
    for node in nodes:
        for step in links[node]:
            if (node, step) in used:
                continue
            path = [node, step]
            while path[-1] not in nodes:
                path.append(next(q for q in links[path[-1]] if q != path[-2]))
            used |= {(path[-1], path[-2]), (node, step)}
            branches.append(path)

    def is_spur(branch: list[Pixel]) -> bool:
        loose = any(len(links[end]) <= 1 for end in (branch[0], branch[-1]))
        return loose and len(branch) <= 9 * unit

    paths = [
        np.array([(x, y) for y, x in branch], dtype=float)
        for branch in branches
        if len(branch) >= 6 and not is_spur(branch)
    ]
    return [p for p in join(paths, round(22 * unit), 14 * unit) if len(p) > 40 * unit]


def join(paths: list[Floats], look: int, near: float) -> list[Floats]:
    """Join path ends that meet nearly in line, straightest pairs first."""
    if not paths:
        return []
    # End 2i is the start of path i, and end 2i+1 is its finish; headings point outward.
    tips: list[Floats] = []
    out: list[Floats] = []
    for path in paths:
        for way in (path[::-1], path):
            ahead = way[-1] - way[max(0, len(way) - look)]
            tips.append(way[-1])
            out.append(ahead / (float(np.hypot(*ahead)) + 1e-9))
    tip, head = np.array(tips), np.array(out)
    pairs: list[tuple[float, int, int]] = []
    for i in range(len(tip)):
        gap = np.linalg.norm(tip - tip[i], axis=1)
        cos = -(head @ head[i])
        for j in np.flatnonzero((gap <= near) & (cos > 0.95)).tolist():
            if j > i and j // 2 != i // 2:
                pairs.append((float(gap[j] / near * 0.03 + 1 - cos[j]), i, j))
    mate: dict[int, int] = {}
    for _, i, j in sorted(pairs):
        if i not in mate and j not in mate:
            mate[i], mate[j] = j, i
    joined: list[Floats] = []
    seen: set[int] = set()
    # Start from ends with nothing to join, and then do what is left, which goes in circles.
    for end in [e for e in range(len(tip)) if e not in mate] + list(range(len(tip))):
        parts: list[Floats] = []
        here: int | None = end
        while here is not None and here // 2 not in seen:
            seen.add(here // 2)
            path = paths[here // 2]
            parts.append(path if here % 2 == 0 else path[::-1])
            here = mate.get(here ^ 1)
        if parts:
            joined.append(np.vstack(parts))
    return joined


def resample(path: Floats, step: float) -> Floats:
    moved = np.linalg.norm(np.diff(path, axis=0), axis=1) > 0
    path = path[np.concatenate(([True], moved))]
    along = np.concatenate(([0.0], np.linalg.norm(np.diff(path, axis=0), axis=1).cumsum()))
    at = np.arange(0.0, along[-1], step)
    return np.column_stack([np.interp(at, along, path[:, i]) for i in (0, 1)])


def pair_lines(mask: Bools, feet_per_pixel: float, longest_break: float) -> dict[str, list[Floats]]:
    """Follow both tracks across the sheet, by slices across the line's main axis.

    `middle` is halfway between the two tracks where they run at their usual spacing,
    and `right` is the outer edge of the pair, which follows a track through a platform split.
    Unlike `trace`, these carry on across the short breaks the maps leave at streets.
    """
    scale = feet_per_pixel
    ys, xs = np.nonzero(mask)
    points = np.column_stack((xs, ys)).astype(float)
    mean = np.median(points, axis=0)
    axis = np.linalg.svd(points - mean, full_matrices=False)[2]
    along, across = ((points - mean) @ axis.T).T
    step = STEP / scale
    index = np.floor((along - along.min()) / step).astype(int)
    order = np.argsort(index, kind="stable")
    index, along, across = index[order], along[order], across[order]
    cuts = np.flatnonzero(np.diff(index)) + 1
    slices = np.split(across, cuts)
    at = np.array([part.mean() for part in np.split(along, cuts)])
    center = np.array([np.median(part) for part in slices])
    rows: list[tuple[float, float, float]] = []
    for here, part in zip(at.tolist(), slices, strict=True):
        near = np.abs(at - here) < 120 / scale
        guess = float(np.median(center[near]))
        slope = float(np.polyfit(at[near], center[near], 1)[0]) if near.sum() > 5 else 0.0
        keep = part[np.abs(part - guess) < 45 / scale + abs(slope) * step]
        if len(keep) > 1:
            rows.append((here, float(keep.min()), float(keep.max())))
    data = np.array(rows)
    width = data[:, 2] - data[:, 1]
    usual = float(np.median(width))
    paired = data[np.abs(width - usual) < 5 / scale]
    lines = {
        "middle": np.column_stack((paired[:, 0], paired[:, 1:].mean(axis=1))),
        "right": data[width > usual - 5 / scale][:, (0, 2)],
    }
    out: dict[str, list[Floats]] = {name: [] for name in lines}
    for name, line in lines.items():
        breaks = np.flatnonzero(np.diff(line[:, 0]) > longest_break / scale) + 1
        for part in np.split(line, breaks):
            if len(part) >= 40:
                offset = median_filter(part[:, 1], 9, mode="nearest")
                good = np.abs(part[:, 1] - offset) < 6 / scale
                out[name].append(part[good] @ axis + mean)
    return out


def between(paths: list[Floats], a: Floats, b: Floats, scale: float) -> Floats:
    """The part of a line between the points nearest to two others, on the line that passes both."""

    def off(path: Floats, end: Floats) -> float:
        return float(np.linalg.norm(path - end, axis=1).min())

    line = resample(min(paths, key=lambda path: off(path, a) + off(path, b)) * scale, STEP)
    if (far := max(off(line, end * scale) for end in (a, b))) > 5 * STEP:
        raise ValueError(f"the nearest track is {far:.0f} ft from the end of a curve")
    ends = [int(np.linalg.norm(line - end * scale, axis=1).argmin()) for end in (a, b)]
    return line[min(ends) : max(ends) + 1] / scale


def centered(line: Floats, image: Bytes) -> Floats:
    """A traced line moved to the middle of its ink, to less than a pixel."""
    blue, green, red = (image[:, :, i].astype(np.float64) for i in range(3))
    # Which way the line goes, evened out over a few points.
    way = uniform_filter1d(np.gradient(line, axis=0), 5, axis=0, mode="nearest")
    way /= np.linalg.norm(way, axis=1)[:, None]
    side = np.column_stack((-way[:, 1], way[:, 0]))
    at = np.arange(-SIDE, SIDE + 0.1, 0.25)
    x, y = np.moveaxis(line[:, None] + at[None, :, None] * side[:, None], 2, 0)
    ink = map_coordinates(red - (blue + green) / 2, [y, x], order=1)
    ink = np.where(ink > INK, ink, 0)
    return line + (ink @ at / np.maximum(ink.sum(axis=1), 1e-9))[:, None] * side


def run_sheet(inputs: Inputs, out: Path) -> None:
    """The curves on one sheet, in pixels of its picture."""
    settings = load_json(inputs["settings"], Settings)
    appendix, scale = settings["appendix"], settings["feet_per_pixel"]
    image = pictures.load(inputs["pictures"], settings["page"])
    mask = red_mask(image, appendix)
    wanted = {line["track"] for line in settings["lines"]}
    paths: dict[str, list[Floats]] = {}
    if "track" in wanted:
        paths["track"] = trace(solid_lines(mask, UNIT[appendix]), UNIT[appendix])
    if wanted - {"track"}:
        paths |= pair_lines(mask, scale, settings["longest_break"])
    found: list[Arc] = []
    for line in settings["lines"]:
        ends = np.array(line["from"]), np.array(line["to"])
        along = between(paths[line["track"]], *ends, scale)
        if line["track"] == "track":
            along = centered(along, image)
        circle = fit_circle(along)
        points = arc(circle, along).round(3).tolist()
        error = uncertainty(along, circle)
        found.append(
            {"points": points, "radius": round(circle.radius, 2), "error": round(error, 2)}
        )
    (out / "arcs.json").write_text(json.dumps(found))


def label(text: str, arcs: Sequence[Arc], feet_per_pixel: float) -> str:
    """A curve's text with its measured radii filled in, as exact as each can be known."""
    if text.count("{}") != len(arcs):
        raise ValueError(f'"{text}" needs a {{}} for each of its {len(arcs)} lines')
    radii: list[str] = []
    for each in arcs:
        radius = each["radius"] * feet_per_pixel
        error = float(np.hypot(each["error"] * feet_per_pixel, radius * SCALE_ERROR))
        radii.append(f"~{rounded(radius, error):,} ft")
        print(f"  {radii[-1]}: {radius:.1f} ft, give or take {error:.1f}")
    return text.format(*radii)


def sheet_name(curve: Listed) -> str:
    return f"{curve['appendix']}-{curve['page']:02d}"


def run_layers(inputs: Inputs, out: Path) -> None:
    registration = load_registration(inputs["registration"])
    listed = load_catalog(inputs["catalog"])
    arcs = {
        name: iter(load_json(inputs[f"arcs-{name}"] / "arcs.json", list[Arc]))
        for name in {sheet_name(curve) for curve in listed}
    }
    curves: list[Curve] = []
    for curve in listed:
        found = [next(arcs[sheet_name(curve)]) for _ in curve["lines"]]
        # The registration's scale is a little larger than `sheets.toml`'s scale bars give,
        # since those lengths include the bar's end mark.
        [feet_per_pixel] = (
            sheet["ft_per_px"]
            for sheet in registration["sheets"]
            if (sheet["appendix"], sheet["page"]) == (curve["appendix"], curve["page"])
        )
        lines = [
            from_sheet(registration, curve["appendix"], curve["page"], each["points"])
            for each in found
        ]
        middle = lines[-1][len(lines[-1]) // 2]
        curves.append(
            {
                "lines": [path_data(line) for line in lines],
                "middle": spot(middle),
                "text": label(curve["text"], found, feet_per_pixel),
                "offset": curve["offset"],
                "size": curve["size"],
            }
        )
    (out / "curves.json").write_text(json.dumps(curves))

"""Noise walls, decks, and 50 mph stretches, traced from the option sheets of App. 11E.

Each option sheet has the frame of the "No Mitigation" sheet of its area,
which the joined map placed.
"""

import json
import re
from pathlib import Path
from typing import Literal, TypedDict

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR
from shapely import Polygon
from shapely.ops import unary_union

from ibx_deis.cache import Inputs
from ibx_deis.drawings import pictures
from ibx_deis.files import load_json
from ibx_deis.geometry import (
    Affine,
    Bools,
    Floats,
    Layers,
    from_sheet,
    length,
    load_affine,
    load_registration,
    outline,
    shape_of,
    spot,
    spots,
)
from ibx_deis.mapdata import Mark, MarkLayer, Point, Shape, ShapeLayer
from ibx_deis.raster import Bytes

type Color = tuple[int, int, int]
type Wall = Literal["reflective", "absorptive", "cantilever"]
type Kind = Literal[Wall, "deck", "50mph"]

# In pixels of a sheet's image.
REACH = 33  # joins the dashes of a wall
GAP = 75  # a bigger hole in a wall, such as one a name covers
# In map pixels.
SAME = 9  # two sheets drawing one wall
SHORTEST = 22  # of the parts of a wall that another sheet doesn't draw
APART = 150  # one name's spots on different sheets
ASIDE = 60  # from the middle of a 50 mph stretch to its label, right and down

TITLES: dict[Wall, str] = {
    "reflective": "Standard reflective noise barrier",
    "absorptive": "Standard absorptive noise barrier",
    "cantilever": "Cantilever noise barrier",
}
WALLS: dict[int, dict[Wall, ShapeLayer]] = {
    1: {
        "reflective": "option-1-reflective",
        "absorptive": "option-1-absorptive",
        "cantilever": "option-1-cantilever",
    },
    2: {
        "reflective": "option-2-reflective",
        "absorptive": "option-2-absorptive",
        "cantilever": "option-2-cantilever",
    },
}
DECKS: dict[int, ShapeLayer] = {1: "option-1-deck", 2: "option-2-deck"}
NAMES: dict[int, MarkLayer] = {1: "option-1-names", 2: "option-2-names"}
NAME = re.compile(r"NW\d+|DS\d+(_NW\d+)?")


class Traced(TypedDict):
    """A shape on one sheet, in pixels of its image."""

    page: int
    option: int
    kind: Kind
    xy: list[Point]


class Named(TypedDict):
    page: int
    option: int
    text: str
    at: Point


class Area(TypedDict):
    """Everything traced on an area's sheets."""

    base: int  # the page of its "No Mitigation" sheet
    shapes: list[Traced]
    names: list[Named]


class AreaSettings(TypedDict):
    base: int
    frame: tuple[int, int, int, int]


def near(image: Bytes, rgb: Color, off: int) -> Bytes:
    far = np.abs(image.astype(np.int16) - np.array(rgb[::-1], np.int16)).max(axis=2)
    return (far <= off).astype(np.uint8)


def disk(size: int) -> Bytes:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)).astype(np.uint8)


def morph(mask: Bytes, how: int, size: int) -> Bytes:
    return cv2.morphologyEx(mask, how, disk(size)).astype(np.uint8)


def pieces(mask: Bytes, least: int) -> list[Floats]:
    """The pixels of each blob of at least so many."""
    count, ids, stats, _ = cv2.connectedComponentsWithStats(mask)
    found: list[Floats] = []
    for i in range(1, count):
        x, y, w, h, area = stats[i].tolist()
        if area >= least:
            ys, xs = np.nonzero(ids[y : y + h, x : x + w] == i)
            found.append(np.column_stack((xs + x, ys + y)).astype(float))
    return found


def middle(points: Floats, step: float = 40) -> Floats:
    """The center line of a long thin blob, from the median of slices across its long axis."""
    center = points.mean(axis=0)
    sample = points[:: max(1, len(points) // 4000)]
    _, _, axes = np.linalg.svd(sample - center, full_matrices=False)
    local = (points - center) @ axes.T
    low, high = float(local[:, 0].min()), float(local[:, 0].max())
    edges = np.linspace(low, high, max(2, round((high - low) / step) + 1)).tolist()
    line: list[Point] = []
    for a, b in zip(edges, edges[1:], strict=False):
        inside = (local[:, 0] >= a) & (local[:, 0] <= b)
        if inside.any():
            line.append(((a + b) / 2, float(np.median(local[inside, 1]))))
    return np.array([(low, line[0][1]), *line, (high, line[-1][1])]) @ axes + center


def straight(points: Floats) -> list[Floats]:
    """Split a blob where walls meet at an angle into its straight walls, longest first."""
    pick = np.random.default_rng(0)
    out: list[Floats] = []
    while len(points) > 60:
        best = np.zeros(len(points), bool)
        for _ in range(300):
            a, b = points[pick.integers(len(points), size=2)]
            size = np.linalg.norm(b - a)
            if size > 20:
                across = np.array([-(b - a)[1], (b - a)[0]]) / size
                on = np.abs((points - a) @ across) < 6
                if on.sum() > best.sum():
                    best = on
        if best.sum() < 60:
            break
        out.append(middle(points[best]))
        points = points[~best]
    return out


def heading(line: Floats) -> Floats:
    along = line[-1] - line[0]
    return along / max(float(np.linalg.norm(along)), 1e-9)


def walls_of(joined: Bytes, mask: Bytes) -> list[Floats]:
    out: list[Floats] = []
    for blob in pieces(joined, 12):
        inked = blob[mask[blob[:, 1].astype(int), blob[:, 0].astype(int)] > 0]
        line = middle(inked) if len(inked) > 10 else middle(blob)
        turns = np.diff(line, axis=0)
        turns /= np.maximum(np.linalg.norm(turns, axis=1, keepdims=True), 1e-9)
        sharp = len(turns) > 1 and (turns[:-1] * turns[1:]).sum(axis=1).min() < 0.9
        parts = straight(inked) if sharp and len(inked) > 60 else []
        ways = np.array([heading(part) for part in parts])
        # Pieces that all run about the same way are one curved wall, not walls meeting at an angle.
        angled = len(parts) > 1 and np.abs(ways @ ways.T).min() < 0.85
        out += parts if angled else [line]
    return out


def connected(a: Floats, b: Floats) -> Floats | None:
    """Two pieces as one, if one continues the other across a small gap."""
    for first, second in ((a, b), (a, b[::-1]), (a[::-1], b), (a[::-1], b[::-1])):
        step = second[0] - first[-1]
        gap = float(np.linalg.norm(step))
        ahead = heading(first[-3:])
        side = abs(ahead[0] * step[1] - ahead[1] * step[0])
        small = np.linalg.norm(second[-1] - second[0]) < 25
        in_line = small or ahead @ heading(second[:3]) > 0.93
        if gap < GAP and side < 7 + gap * 0.12 and step @ ahead > -8 and in_line:
            return np.vstack((first, second[-1:] if small else second))
    return None


def join(parts: list[Floats]) -> list[Floats]:
    parts = sorted(parts, key=lambda p: -float(np.linalg.norm(p[-1] - p[0])))
    i = 0
    while i < len(parts):
        for j in range(i + 1, len(parts)):
            both = connected(parts[i], parts[j])
            if both is not None:
                parts[i] = both
                del parts[j]
                # A longer piece may now meet one that was passed over.
                i = -1
                break
        i += 1
    return parts


def lines(mask: Bytes, least_length: float) -> list[Floats]:
    joined = morph(mask, cv2.MORPH_CLOSE, REACH)
    found = join(walls_of(joined, mask))
    return [p for p in found if np.linalg.norm(p[-1] - p[0]) >= least_length]


def read(engine: RapidOCR, image: Bytes) -> list[tuple[str, Point]]:
    """The NW and DS names: black on a pale yellow glow, turned along the wall."""
    glow = morph(near(image, (255, 255, 190), 22), cv2.MORPH_CLOSE, 15)
    out: list[tuple[str, Point]] = []
    for blob in pieces(glow, 700):
        (cx, cy), (w, h), angle = cv2.minAreaRect(blob.astype(np.float32))
        if w < h:
            w, h, angle = h, w, angle - 90
        if not (20 < h < 70 and 50 < w < 260):
            continue
        texts: list[tuple[float, str]] = []
        for turn in (angle, angle + 180):
            m = cv2.getRotationMatrix2D((cx, cy), turn, 2.5)
            m[0, 2] += w * 1.25 + 30 - cx
            m[1, 2] += h * 1.25 + 30 - cy
            size = (round(w * 2.5 + 60), round(h * 2.5 + 60))
            crop = cv2.warpAffine(image, m, size, borderValue=(204, 204, 204))
            result, _ = engine(crop, use_det=False, use_cls=False)
            for text, score in result or []:
                plain = re.sub(r"[^A-Z0-9_]", "", text.upper().replace("O", "0"))
                texts.append((float(score), plain))
        good = [found for found in texts if NAME.fullmatch(found[1])]
        out.append((max(good or texts)[1], (cx, cy)))
    return out


def distance(point: Floats, line: Floats) -> float:
    a, b = line[:-1], line[1:]
    whole = np.maximum(((b - a) ** 2).sum(axis=1), 1e-9)
    t = np.clip(((point - a) * (b - a)).sum(axis=1) / whole, 0, 1)
    return float(np.linalg.norm(a + t[:, None] * (b - a) - point, axis=1).min())


def trace(image: Bytes, plain: Bytes) -> list[tuple[Kind, Floats]]:
    """What an option sheet draws that the same area's plain sheet doesn't."""

    def only_here(rgb: Color, off: int) -> Bytes:
        there = cv2.dilate(near(plain, rgb, off + 15), disk(7))
        return near(image, rgb, off) & (1 - there).astype(np.uint8)

    out: list[tuple[Kind, Floats]] = []
    teal = only_here((0, 255, 197), 45) | only_here((115, 240, 222), 30)
    _, _, stats, centers = cv2.connectedComponentsWithStats(teal)
    dashes = [
        (max(w, h), center)
        for (_, _, w, h, area), center in zip(stats[1:].tolist(), centers[1:], strict=True)
        if area >= 6
    ]
    for line in lines(teal, 60):
        # Absorptive walls have long dashes, and reflective ones only dots.
        longest = max((size for size, at in dashes if distance(at, line) < 6), default=0)
        out.append(("absorptive" if longest >= 30 else "reflective", line))
    out += [("cantilever", line) for line in lines(only_here((85, 255, 0), 40), 60)]
    out += [("50mph", line) for line in lines(only_here((230, 230, 0), 28), 250)]
    deck = morph(only_here((255, 170, 0), 40), cv2.MORPH_CLOSE, 61)
    deck = morph(deck, cv2.MORPH_OPEN, 41)
    for contour in cv2.findContours(deck, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        if cv2.contourArea(contour) > 15000:
            out.append(("deck", cv2.approxPolyDP(contour, 5, True)[:, 0].astype(float)))
    return out


def run_area(inputs: Inputs, out: Path) -> None:
    settings = load_json(inputs["settings"], AreaSettings)
    base = settings["base"]
    left, top, right, bottom = settings["frame"]
    engine = RapidOCR(intra_op_num_threads=4)

    def load(page: int) -> Bytes:
        return pictures.load(inputs["pictures"], page)[top:bottom, left:right]

    def on_sheet(points: Floats) -> list[Point]:
        return [(round(x + left, 3), round(y + top, 3)) for x, y in points.tolist()]

    area: Area = {"base": base, "shapes": [], "names": []}
    plain = load(base)
    for option in (1, 2):
        page = base + option
        image = load(page)
        for text, at in read(engine, image):
            [place] = on_sheet(np.array([at]))
            area["names"].append({"page": page, "option": option, "text": text, "at": place})
        for kind, line in trace(image, plain):
            area["shapes"].append(
                {"page": page, "option": option, "kind": kind, "xy": on_sheet(line)}
            )
    (out / "area.json").write_text(json.dumps(area))


def merge(shapes: list[Traced]) -> list[Traced]:
    """Drop the parts of a wall another sheet already draws, keeping the longest."""
    kept: list[Traced] = []
    for shape in sorted(shapes, key=lambda s: -length(np.array(s["xy"]))):
        line = np.array(shape["xy"])
        steps = [
            np.linspace(a, b, max(2, int(np.linalg.norm(b - a) / 6)))
            for a, b in zip(line, line[1:], strict=False)
        ]
        points = np.vstack(steps)
        rivals = [
            np.array(other["xy"])
            for other in kept
            if other["option"] == shape["option"]
            and (other["kind"] == "50mph") == (shape["kind"] == "50mph")
        ]
        new: Bools = np.array([all(distance(p, r) > SAME for r in rivals) for p in points])
        runs = np.split(np.arange(len(points)), np.flatnonzero(np.diff(new)) + 1)
        for run in runs:
            if new[run[0]] and len(run) > 1 and length(points[run]) > SHORTEST:
                part = points[run].astype(np.float32)[:, None]
                simple = cv2.approxPolyDP(part, 0.7, False)[:, 0].astype(float)
                kept.append({**shape, "xy": spots(simple)})
    return kept


class PartlyAbsorptive(TypedDict):
    pages: list[int]
    south_of: float


class Settings(TypedDict):
    deck_pages: tuple[int, int]
    absorptive_pages: list[int]
    partly_absorptive: PartlyAbsorptive
    names: dict[str, str]


def kinds_of(
    kind: Wall, page: int, line: Floats, affine: Affine, settings: Settings
) -> list[tuple[Wall, Floats]]:
    """A wall's parts by kind, by the DEIS's tables where its sheets don't show it well."""
    if page in settings["absorptive_pages"]:
        return [("absorptive", line)]
    partly = settings["partly_absorptive"]
    if page in partly["pages"]:
        north = affine.to_feet(line)[:, 1] > partly["south_of"]
        return [("reflective", line[north]), ("absorptive", line[~north])]
    return [(kind, line)]


def decks(shapes: list[Traced], pages: tuple[int, int]) -> list[Shape]:
    """Decks, joined where two sheets draw parts of one."""
    first, last = pages
    found = [
        Polygon(shape["xy"]).buffer(4)
        for shape in shapes
        if shape["kind"] == "deck" and first <= shape["page"] <= last
    ]
    whole = unary_union(found)
    parts = getattr(whole, "geoms", [whole]) if found else []
    outlines = (outline(part.buffer(-4).simplify(2)) for part in parts)
    return [shape_of(points, "Deck structure", close=True) for points in outlines]


def name_marks(names: list[Named], corrections: dict[str, str]) -> list[Mark]:
    """The names, once for each wall. Every sheet that shows a wall repeats its name."""
    found: dict[str, list[Floats]] = {}
    for named in names:
        text = corrections.get(named["text"], named["text"])
        text = re.sub(r"^(DS\d+)(NW\d+)$", r"\1_\2", text)
        at = np.array(named["at"])
        if NAME.fullmatch(text):
            others = found.setdefault(text, [])
            if all(np.linalg.norm(at - other) > APART for other in others):
                others.append(at)
    return [{"at": spot(at), "label": text} for text, places in found.items() for at in places]


def run_layers(inputs: Inputs, out: Path) -> None:
    settings = load_json(inputs["settings"], Settings)
    affine = load_affine(inputs["affine"])
    registration = load_registration(inputs["registration"])
    traced: list[Traced] = []
    names: list[Named] = []
    areas = [
        load_json(path / "area.json", Area)
        for name, path in inputs.items()
        if name.startswith("area-")
    ]
    for area in sorted(areas, key=lambda area: area["base"]):

        def on_map(xy: list[Point], base: int = area["base"]) -> Floats:
            return from_sheet(registration, "11E", base, xy)

        traced += [{**shape, "xy": spots(on_map(shape["xy"]))} for shape in area["shapes"]]
        names += [{**name, "at": spot(on_map([name["at"]])[0])} for name in area["names"]]

    shapes: dict[ShapeLayer, list[Shape]] = {"speed-limit": []}
    marks: dict[MarkLayer, list[Mark]] = {"speed-limit": []}
    merged = merge([shape for shape in traced if shape["kind"] != "deck"])
    for option in (1, 2):
        shapes[DECKS[option]] = decks(
            [shape for shape in traced if shape["option"] == option], settings["deck_pages"]
        )
        walls: dict[Wall, list[Shape]] = {kind: [] for kind in TITLES}
        for shape in merged:
            kind = shape["kind"]
            if shape["option"] != option or kind == "deck" or kind == "50mph":
                continue
            line = np.array(shape["xy"])
            for each, part in kinds_of(kind, shape["page"], line, affine, settings):
                if len(part) > 1:
                    walls[each].append(shape_of(part, TITLES[each]))
        for kind, drawn in walls.items():
            shapes[WALLS[option][kind]] = drawn
        marks[NAMES[option]] = name_marks(
            [name for name in names if name["option"] == option], settings["names"]
        )
    for shape in merged:
        if shape["kind"] == "50mph" and shape["option"] == 1:
            line = np.array(shape["xy"])
            shapes["speed-limit"].append(shape_of(line, "50 mph speed limit"))
            marks["speed-limit"].append(
                {"at": spot(line[len(line) // 2] + ASIDE), "label": "50 MPH"}
            )
    layers: Layers = {"shapes": shapes, "marks": marks}
    (out / "layers.json").write_text(json.dumps(layers))

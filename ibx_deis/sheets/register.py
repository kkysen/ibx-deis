"""Work out each sheet's scale and position from the points it shares with its neighbors.

Positions are solved in pixels of an Appendix 11C sheet, whose scale is the same on every page.
"""

import json
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np
from numpy.typing import NDArray
from scipy.spatial import cKDTree

from ibx_deis.raster import Bytes
from ibx_deis.sheets.catalog import IMAGE, Sheet, load_catalog, read_color, sheets_of
from ibx_deis.sheets.features import Features, find, load_features
from ibx_deis.sheets.registration import Placement, Registration, Seam
from ibx_deis.step import Inputs

type Floats = NDArray[np.float64]
type Flags = NDArray[np.bool_]

MARGIN = 60  # white space around the joined map
ENOUGH = 15  # points that two 11C sheets have to share
NEAR = 2.5  # pixels between the same point on two sheets, once those are lined up
ALIKE = 0.7  # how different the descriptors of the same point can be: unrelated ones are about 1
WORKERS = 8  # OpenCV and NumPy release the GIL, so threads share the arrays and run in parallel


class IncompleteRegistration(ValueError):
    """The available matches cannot place every sheet."""


@dataclass(frozen=True)
class Detail:
    """A sheet with what is needed to match it."""

    sheet: Sheet
    gray: Bytes | None  # only of those that are compared pixel by pixel
    features: Features


class Pair(NamedTuple):
    """The points that sheets `i` and `j` share, as each of them has them."""

    i: int
    j: int
    a: Floats
    b: Floats


class Match(NamedTuple):
    candidates: Pair
    trusted: Pair | None


def ransac(a: Floats, b: Floats, scales: tuple[float, float], tolerance: float) -> Flags:
    """Which points agree with the best b = s * a + t, from two-point samples."""
    i, j = np.random.default_rng(1).integers(0, len(a), (2, 6000))
    da, db = a[i] - a[j], b[i] - b[j]
    length = (da**2).sum(axis=1)
    s = (da * db).sum(axis=1) / np.maximum(length, 1)
    ok = (length > 60**2) & (s > scales[0]) & (s < scales[1])
    ok &= np.abs(db - s[:, None] * da).max(axis=1) < 2 * tolerance
    best = np.zeros(len(a), np.bool_)
    for k in np.flatnonzero(ok):
        agree = np.abs(s[k] * (a - a[i[k]]) + b[i[k]] - b).max(axis=1) < tolerance
        if agree.sum() > best.sum():
            best = agree
    return best


def likeness(i: Detail, j: Detail, shift: Floats) -> float:
    """Correlation of the overlap of two 11C sheets, with sheet j moved by `shift`."""
    x0, y0, x1, y1 = i.sheet.frame
    tx, ty = (int(v) for v in np.round(shift))
    left, right = max(x0, x0 + tx), min(x1, x1 + tx)
    top, bottom = max(y0, y0 + ty), min(y1, y1 + ty)
    if right - left < 100 or bottom - top < 25:
        return -1.0
    if i.gray is None or j.gray is None:
        raise ValueError("only 11C sheets have the same scale")
    a = i.gray[top:bottom, left:right]
    b = j.gray[top - ty : bottom - ty, left - tx : right - tx]
    return float(np.corrcoef(a.ravel(), b.ravel())[0, 1])


def vote(i: Detail, j: Detail, a: Floats, b: Floats) -> tuple[Flags, float]:
    """Matches agreeing with the shift that best correlates the overlap, at equal scales."""
    shifts = a - b
    cells, counts = np.unique(np.round(shifts / 2), axis=0, return_counts=True)
    best, best_score = np.zeros(len(a), np.bool_), -1.0
    for cell in cells[np.argsort(-counts)[:15]]:
        near = np.abs(shifts - 2 * cell).max(axis=1) < 2.5
        score = likeness(i, j, np.median(shifts[near], axis=0))
        if score > best_score:
            best, best_score = near, score
    return best, best_score


def partners(i: Features, j: Features, shift: Floats) -> tuple[Floats, Floats]:
    """The points that two sheets of the same scale share, with sheet j moved by `shift`.

    Knowing the shift finds many that aren't among the most similar on the whole sheet.
    A thin overlap has few points, and which of those match varies between processors.
    """
    near = cKDTree(i.points).query_ball_point(j.points + shift, NEAR)
    a: list[int] = []
    b: list[int] = []
    for point, others in enumerate(near):
        if not others:
            continue
        gaps = np.linalg.norm(i.descriptors[others] - j.descriptors[point], axis=1)
        if gaps.min() < ALIKE:
            a.append(others[int(gaps.argmin())])
            b.append(point)
    return i.points[a], j.points[b]


def can_overlap(i: Sheet, j: Sheet) -> bool:
    if i.appendix != j.appendix:
        first, last = j.overlaps_11c
        return first <= i.page <= last
    return j.page - i.page <= (1 if i.appendix == "11C" else 6)


def match(details: Sequence[Detail], i: int, j: int) -> Match:
    """All candidate matches of two sheets, and the consistent ones if the pair is trusted."""
    one, two = details[i], details[j]
    # FLANN's trees are random, and OpenCV keeps a random state for each thread.
    cv2.setRNGSeed(0)
    matcher = cv2.FlannBasedMatcher({"algorithm": 1, "trees": 4}, {"checks": 64})
    found = matcher.knnMatch(two.features.descriptors, one.features.descriptors, k=4)
    loose = [m for row in found for m in row]
    a = one.features.points[[m.trainIdx for m in loose]]
    b = two.features.points[[m.queryIdx for m in loose]]
    candidates = Pair(i, j, a, b)
    if one.sheet.appendix == two.sheet.appendix == "11C":
        agree, score = vote(one, two, a, b)
        # Chance alignments score about 0.07; label placement lowers thin true overlaps to 0.28.
        accept = score > 0.2
        if accept and agree.sum() < ENOUGH:
            shift = np.median((a - b)[agree], axis=0)
            a, b = partners(one.features, two.features, shift)
            candidates = Pair(i, j, a, b)
            agree = np.ones(len(a), np.bool_)
            accept = len(a) >= ENOUGH
    elif one.sheet.appendix == two.sheet.appendix:
        # These join only in the second pass, once 11C has placed every 11E sheet.
        return Match(candidates, None)
    else:
        good = [m for m, other, *_ in found if m.distance < 0.8 * other.distance]
        a = one.features.points[[m.trainIdx for m in good]]
        b = two.features.points[[m.queryIdx for m in good]]
        ratio = two.sheet.feet_per_pixel / one.sheet.feet_per_pixel
        agree = ransac(b, a, (ratio * 0.985, ratio * 1.015), 2.0)
        extent = np.ptp(a[agree], axis=0) if agree.any() else np.zeros(2)
        # Repeated label text gives false matches in a small box.
        accept = agree.sum() >= 40 and extent.min() > 40 and extent.max() > 250
    return Match(candidates, Pair(i, j, a[agree], b[agree]) if accept else None)


def solve(pairs: Sequence[Pair], sheets: Sequence[Sheet]) -> Floats:
    """Least squares for the (scale, x, y) of each sheet, in 11C pixels; 11C's scale is 1."""
    n = len(sheets)
    free = [i for i, sheet in enumerate(sheets) if sheet.appendix != "11C"]
    scale_column = {i: 2 * n + k for k, i in enumerate(free)}
    width = 2 * n + len(free)
    rows: list[Floats] = []
    targets: list[Floats] = []
    for i, j, a, b in pairs:
        weight = 1 / np.sqrt(max(len(a), 100) / 100)
        for axis in (0, 1):
            row, target = np.zeros((len(a), width)), np.zeros(len(a))
            for sheet, points, sign in ((i, a, 1.0), (j, b, -1.0)):
                row[:, 2 * sheet + axis] += sign
                if sheet in scale_column:
                    row[:, scale_column[sheet]] += sign * points[:, axis]
                else:
                    target -= sign * points[:, axis]
            rows.append(row * weight)
            targets.append(target * weight)
    for axis in (0, 1):
        anchor = np.zeros((1, width))
        anchor[0, axis] = 1000
        rows.append(anchor)
        targets.append(np.zeros(1))
    x, _, rank, _ = np.linalg.lstsq(np.vstack(rows), np.concatenate(targets), rcond=None)
    if rank != width:
        raise IncompleteRegistration(f"some sheets aren't connected: rank {rank} of {width}")
    out = np.ones((n, 3))
    out[:, 1:] = x[: 2 * n].reshape(n, 2)
    for i, column in scale_column.items():
        out[i, 0] = x[column]
    return out


def residual(places: Floats, pair: Pair) -> Floats:
    """How far apart the two sheets of a pair put each point they share."""
    one, two = places[pair.i], places[pair.j]
    return (one[0] * pair.a + one[1:]) - (two[0] * pair.b + two[1:])


def first_pass(
    pairs: list[Pair],
    sheets: Sequence[Sheet],
    repair: Callable[[list[Pair]], list[Pair]] | None = None,
) -> Floats:
    """Place the sheets by the trusted pairs, dropping the worst until the rest agree."""
    while True:
        try:
            places = solve(pairs, sheets)
        except IncompleteRegistration:
            repaired = repair(pairs) if repair is not None else []
            if not repaired:
                raise
            pairs = [*pairs, *repaired]
            continue
        errors = [float(np.median(np.abs(residual(places, pair)))) for pair in pairs]
        worst = int(np.argmax(errors))
        if errors[worst] < 1.5:
            return places
        pairs = pairs[:worst] + pairs[worst + 1 :]


def agreeing(places: Floats, pair: Pair) -> Pair | None:
    """The matches of a pair that are near where the sheets' places put them."""
    near = np.abs(residual(places, pair)).max(axis=1) < 4
    if near.sum() < 12:
        return None
    pair = Pair(pair.i, pair.j, pair.a[near], pair.b[near])
    gaps = residual(places, pair)
    keep = np.abs(gaps - np.median(gaps, axis=0)).max(axis=1) < 1.5
    return Pair(pair.i, pair.j, pair.a[keep], pair.b[keep]) if keep.sum() >= 12 else None


def seam(sheets: Sequence[Sheet], places: Floats, pair: Pair, feet: float) -> Seam:
    gaps = residual(places, pair) * feet
    distance = np.hypot(gaps[:, 0], gaps[:, 1])
    return {
        "sheets": [sheets[pair.i].name, sheets[pair.j].name],
        "points": len(gaps),
        "median_ft": round(float(np.median(distance)), 2),
        "p95_ft": round(float(np.percentile(distance, 95)), 2),
        "mean_shift_ft": [round(float(v), 2) for v in gaps.mean(axis=0)],
    }


def registration(
    sheets: Sequence[Sheet], places: Floats, pairs: Sequence[Pair], map_feet: float
) -> Registration:
    """The places in pixels of a joined map that just holds every sheet."""
    feet = next(sheet.feet_per_pixel for sheet in sheets if sheet.appendix == "11C")
    frames = np.array([sheet.frame for sheet in sheets], np.float64)
    corners = frames * places[:, :1] + places[:, [1, 2, 1, 2]]
    box = corners * feet / map_feet
    low = np.floor(box[:, :2].min(axis=0)) - MARGIN
    width, height = (int(v) + MARGIN for v in np.ceil(box[:, 2:].max(axis=0) - low))
    placements: list[Placement] = []
    for sheet, (scale, x, y) in zip(sheets, places.tolist(), strict=True):
        offset = np.array([x, y]) * feet / map_feet - low
        placements.append(
            {
                "appendix": sheet.appendix,
                "page": sheet.page,
                "ft_per_px": round(float(scale * feet), 5),
                "offset_ft": [round(float(v * map_feet), 2) for v in offset],
                "offset_mosaic_px": [round(float(v), 3) for v in offset],
                "frame_px": sheet.frame,
                "note": sheet.note,
            }
        )
    return {
        "mosaic_ft_per_px": map_feet,
        "mosaic_size_px": (width, height),
        "formula": "mosaic_px = sheet_px * ft_per_px / mosaic_ft_per_px + offset_mosaic_px"
        " (pixel edges)",
        "sheets": placements,
        "seams": [seam(sheets, places, pair, feet) for pair in pairs],
    }


def read_detail(inputs: Inputs, sheet: Sheet) -> Detail:
    features = load_features(inputs[f"features-{sheet.name}"])
    if sheet.appendix != "11C":
        return Detail(sheet, None, features)
    path = inputs[f"sheet-{sheet.name}"] / IMAGE
    gray = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        raise ValueError(f"{path} isn't an image")
    return Detail(sheet, gray.astype(np.uint8, copy=False), features)


def repair_connections(
    inputs: Inputs, details: Sequence[Detail], matches: list[Match]
) -> Callable[[list[Pair]], list[Pair]]:
    """Prepare to recover only overlaps that join disconnected groups of sheets."""
    full_details = list(details)
    searched: set[int] = set()
    retried: set[int] = set()

    def repair(pairs: list[Pair]) -> list[Pair]:
        groups = list(range(len(details)))

        def join(i: int, j: int) -> None:
            old, new = groups[j], groups[i]
            groups[:] = [new if group == old else group for group in groups]

        for pair in pairs:
            join(pair.i, pair.j)
        recovered: list[Pair] = []
        for index, result in enumerate(matches):
            i, j = result.candidates.i, result.candidates.j
            if groups[i] == groups[j] or index in retried:
                continue
            one, two = details[i].sheet, details[j].sheet
            if one.appendix == two.appendix != "11C":
                continue  # These pairs can only contribute after the first placement.
            retried.add(index)
            for page in (i, j):
                if page not in searched:
                    detail = details[page]
                    sheet = detail.sheet
                    frame = sheet.frame
                    full = find(
                        read_color(inputs[f"sheet-{sheet.name}"], frame), *frame[:2], shrink=1
                    )
                    full_details[page] = Detail(sheet, detail.gray, full)
                    searched.add(page)
            repaired = match(full_details, i, j)
            if repaired.trusted is not None:
                matches[index] = repaired
                recovered.append(repaired.trusted)
                join(i, j)
                print(f"Recovered sheet overlap {one.name} to {two.name}", flush=True)
        return recovered

    return repair


def place(inputs: Inputs, sheets: Sequence[Sheet]) -> tuple[Floats, list[Pair]]:
    details = [read_detail(inputs, sheet) for sheet in sheets]
    n = len(sheets)
    todo = [(i, j) for i in range(n) for j in range(i + 1, n) if can_overlap(sheets[i], sheets[j])]
    with ThreadPoolExecutor(WORKERS) as pool:
        working = [pool.submit(match, details, i, j) for i, j in todo]
        matches = [work.result() for work in working]
    trusted = [m.trusted for m in matches if m.trusted]
    repair = repair_connections(inputs, details, matches)
    places = first_pass([*trusted, *repair(trusted)], sheets, repair)
    pairs: list[Pair] = []
    # Now every overlapping pair counts, by its matches near where the first pass puts them.
    for _ in range(3):
        pairs = [p for m in matches if (p := agreeing(places, m.candidates))]
        places = solve(pairs, sheets)
    return places, pairs


def run(inputs: Inputs, out: Path) -> None:
    catalog = load_catalog(inputs["catalog"])
    sheets = sheets_of(catalog)
    places, pairs = place(inputs, sheets)
    found = registration(sheets, places, pairs, catalog["feet_per_pixel"])
    (out / "map-registration.json").write_text(json.dumps(found, indent=1) + "\n")

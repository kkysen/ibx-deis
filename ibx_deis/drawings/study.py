"""The 2022 study's IBX tracks, where the DEIS maps draw none."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict

import numpy as np
from scipy.spatial import KDTree
from shapely import LineString

from ibx_deis.drawings import fit
from ibx_deis.files import load_json
from ibx_deis.geometry import Floats, Layers, load_affine, rings, shape_of
from ibx_deis.mapdata import Shape, ShapeLayer
from ibx_deis.step import Inputs
from ibx_deis.trace.smooth import REDRAWN

type Box = tuple[float, float, float, float]  # left, top, right, bottom

TITLE = (
    "The Draft EIS maps leave out IBX tracks here, "
    "so these come from the MTA's 2022 planning study. "
    "That study is older, so the Draft EIS design may differ. "
    "Position was lined up using property lines."
)
FREIGHT_TITLE = TITLE.replace("IBX tracks", "the freight track").replace("these come", "this comes")
DECK_TITLE = (
    "The Draft EIS's noise maps draw one dotted line for all the tracks here, "
    "so this position comes from the MTA's 2022 planning study, lined up using property lines. "
    "Figure 6-1 of the Draft EIS draws the IBX tracks in the same place, within about 8 feet. "
    "Approximate."
)
# Where Figure 6-1 in Chapter 6 shows tracks: its inset covers them east of here. In map pixels.
FIGURE_6_1: Box = (1480, 25400, 2400, 26140)
# For each layer: the study's tracks in it, their hover text, and the DEIS layers with the same.
TRACKS: dict[ShapeLayer, tuple[tuple[str, ...], str, tuple[ShapeLayer, ...]]] = {
    "study-tracks": (("ibx", "ibx2"), TITLE, ("ibx-tracks", "ibx-tracks-under")),
    "study-freight": (("freight",), FREIGHT_TITLE, ("freight-tracks", "freight-tracks-under")),
}
# In map pixels.
REACH = 22  # a DEIS track this close, about 34 feet, counts as the same one
SHORTEST = 45  # shorter breaks are only dashes, or marks over the line
APART = 30  # closer than this all along, the DEIS does draw a track there, only a little to a side
BREAK = 60  # a longer jump than this between points is a gap between sheets
STEP = 4
NEXT = 30  # how far apart the ends of tracks side by side can be
LINK = 75  # the farthest that the DEIS draws the tracks again
BEND = 112  # how much of the study's track a curve to the DEIS's replaces, so that it isn't sharp
TOGETHER = 2  # ends this close are of one track, which goes on
TANGENT = 4  # how many points at a line's end show its direction there
AIM = 15  # how many points at a line's end show where it's heading
ASTRAY = 5  # how far to a side a line may pass from the one it leads to


class Settings(TypedDict):
    dotted: list[Box]  # where the DEIS draws one dotted line for all the tracks


def joined(runs: list[Floats]) -> list[Floats]:
    """One line for each stretch, from west to east, since sheets overlap and draw dashes."""
    points = np.vstack([np.array(LineString(run).segmentize(3).coords) for run in runs])
    points = points[np.argsort(points[:, 0])]
    which = np.digitize(points[:, 0], np.arange(points[0, 0], points[-1, 0], STEP))
    line = np.array([np.median(points[which == i], axis=0) for i in np.unique(which)])
    cuts = np.flatnonzero(np.linalg.norm(np.diff(line, axis=0), axis=1) > BREAK) + 1
    return [part for part in np.split(line, cuts) if len(part) > 3]


def missing_from(drawn: Floats, line: Floats) -> list[Floats]:
    """The parts of a line that aren't near any of the points `drawn`."""
    far, _ = KDTree(drawn).query(line)
    edges = np.flatnonzero(np.diff([False, *(far > REACH), False]))
    out: list[Floats] = []
    for start, stop in edges.reshape(-1, 2).tolist():
        part = line[max(start - 1, 0) : stop + 1]
        if np.linalg.norm(part[-1] - part[0]) > SHORTEST and far[start:stop].max() > APART:
            out.append(part)
    return out


def middle(line: Floats) -> Floats:
    return (line.min(axis=0) + line.max(axis=0)) / 2


def within(line: Floats, boxes: Sequence[Box]) -> bool:
    x, y = middle(line)
    return any(left < x < right and top < y < bottom for left, top, right, bottom in boxes)


def heads_for(line: Floats, spot: Floats) -> bool:
    """Whether a line's end, carried on straight, passes a point."""
    ahead = line[-1] - line[max(len(line) - AIM, 0)]
    away = spot - line[-1]
    sideways = abs(ahead[0] * away[1] - ahead[1] * away[0]) / np.linalg.norm(ahead)
    return bool(ahead @ away > 0 and sideways < ASTRAY)


def across(parts: list[Floats], boxes: Sequence[Box]) -> list[Floats]:
    """Parts in the boxes joined with a straight line, where one of the two leads to the other."""
    out = parts[:1]
    for part in parts[1:]:
        last = out[-1]
        gap = np.vstack((last[-1], part[0]))
        straight = heads_for(last, part[0]) or heads_for(part[::-1], last[-1])
        if straight and within(gap, boxes):
            # A short part isn't exact enough to show the direction, so this takes out any kink.
            line = LineString(np.vstack((last, part[:1]))).simplify(ASTRAY)
            out[-1] = np.vstack((np.array(line.segmentize(STEP).coords)[:-1], part))
        else:
            out.append(part)
    return out


def direction(line: Floats, points: int) -> Floats:
    """Which way a line heads at its end, by its last few points."""
    ahead = line[-1] - line[max(len(line) - 1 - points, 0)]
    return ahead / np.linalg.norm(ahead)


def curve(line: Floats, other: Floats) -> Floats:
    """A smooth curve from the end of one line to the end of another."""
    start, end = line[-1], other[-1]
    apart = np.linalg.norm(end - start)
    out, back = direction(line, TANGENT) * apart, -direction(other, TANGENT) * apart
    t = np.linspace(0, 1, 40)[:, None]
    from_start = (2 * t**3 - 3 * t**2 + 1) * start + (t**3 - 2 * t**2 + t) * out
    return from_start + (3 * t**2 - 2 * t**3) * end + (t**3 - t**2) * back


def leads_to(end: Floats, other: Floats) -> bool:
    gap = other[-1] - end[-1]
    far = float(np.linalg.norm(gap))
    ahead = direction(end, TANGENT)
    onward = float(ahead @ -direction(other, TANGENT))
    return far < LINK and onward > 0.5 and float(ahead @ gap) > 0


def linked(ours: list[Floats], theirs: Sequence[Floats]) -> list[Floats]:
    """The study's tracks, with curves from their ends to the ends of the DEIS's that they lead to.

    Both are matched in order, from right to left when looking out from the study's tracks.
    Any more of the DEIS's tracks than the study's join the last of them,
    as the yard's single loop track does at 2nd Avenue.
    """
    ways = [way for line in theirs for way in (line, line[::-1])]
    spots = np.array([way[-1] for way in ways])
    crowds = KDTree(spots).query_ball_point(spots, TOGETHER, return_length=True)
    ways = [way for way, crowd in zip(ways, crowds.tolist(), strict=True) if crowd == 1]
    more: list[Floats] = []
    for _ in range(2):  # for each end of the lines
        for near in side_by_side(ours):
            ahead = direction(ours[near[0]], TANGENT)
            right = np.array([-ahead[1], ahead[0]])  # since y points down
            met = [way for way in ways if any(leads_to(ours[i], way) for i in near)]
            # The DEIS's tracks go on in pieces, and only the first ones are next.
            first = min((float(way[-1] @ ahead) for way in met), default=0)
            met = [way for way in met if way[-1] @ ahead < first + NEXT]
            met.sort(key=lambda way: -float(way[-1] @ right))
            near.sort(key=lambda i: -float(ours[i][-1] @ right))
            # The rest of the line, or half of one that's too short for that.
            short = {
                i: ours[i][: max(len(ours[i]) - BEND // STEP, len(ours[i]) // 2)] for i in near
            }
            for n, way in enumerate(met):
                i = near[min(n, len(near) - 1)]
                bend = curve(short[i], way)
                if n < len(near):
                    ours[i] = np.vstack((short[i], bend[1:]))
                else:
                    more.append(bend)
        ours = [line[::-1] for line in ours]
    return ours + more


def side_by_side(lines: Sequence[Floats]) -> list[list[int]]:
    """Groups of the lines that end at the same place."""
    out: list[list[int]] = []
    for i, line in enumerate(lines):
        for group in out:
            if np.linalg.norm(lines[group[0]][-1] - line[-1]) < NEXT:
                group.append(i)
                break
        else:
            out.append([i])
    return out


def run(inputs: Inputs, out: Path) -> None:
    affine = load_affine(inputs["affine"])
    dotted = load_json(inputs["settings"], Settings)["dotted"]
    redrawn = load_json(inputs["redrawn"] / REDRAWN, dict[ShapeLayer, list[Shape]])
    sheets = [fit.load(path) for name, path in sorted(inputs.items()) if name.startswith("study-")]
    layers: Layers = {"shapes": {}, "marks": {}}
    for layer, (tracks, title, sources) in TRACKS.items():
        deck_title = DECK_TITLE if layer == "study-tracks" else title
        drawn = [
            np.array(LineString(ring).segmentize(STEP).coords)
            for name in sources
            for shape in redrawn[name]
            for ring in rings(shape["d"])
        ]
        parts: list[Floats] = []
        for track in tracks:
            runs = [run for sheet in sheets for run in sheet["lines"].get(track, [])]
            for line in across(joined([affine.to_pixels(run) for run in runs]), dotted):
                parts += missing_from(np.vstack(drawn), line)
        under = [part for part in parts if within(part, dotted)]
        others = [part for part in parts if not within(part, dotted)]
        layers["shapes"][layer] = [
            {**shape_of(line, text), "approximate": True}
            for line in [*others, *linked(under, drawn)]
            for text in [deck_title if within(line, [FIGURE_6_1]) else title]
        ]
    (out / "layers.json").write_text(json.dumps(layers))

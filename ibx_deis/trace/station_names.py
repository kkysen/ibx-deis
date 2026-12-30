"""Take the DEIS's small station names off the map, since big ones replace them.

Most of them are read as text, which `map/place.ts` leaves out.
This is for the letters that couldn't be read, and were traced instead.
Unlike streets' names, a station's is always level.
"""

from collections.abc import Sequence

import numpy as np
from scipy.sparse.csgraph import connected_components
from scipy.stats import theilslopes

from ibx_deis.geometry import Bools, Floats, rings
from ibx_deis.mapdata import Label, Shape, Station

REACH = 260.0  # pixels: how far from its station a name can be
LETTERS = 75.0  # pixels: the most that letters which touch, or touch a line, are long
APART = 16.0  # pixels: the widest space in a line of a name
LEVEL = 0.06  # the most that a line can slope
SHORTEST = 60.0  # pixels: a shorter line could be something else
FEWEST = 4  # letters in one
AROUND = 8.0  # pixels: how far from a line its scraps are


def boxes_of(shapes: Sequence[Shape]) -> Floats:
    """The left, top, right, and bottom of each shape."""
    points = [np.vstack(rings(shape["d"])) for shape in shapes]
    return np.array([(*each.min(axis=0), *each.max(axis=0)) for each in points], np.float64)


def level_lines(boxes: Floats) -> list[Floats]:
    """The box around each level line of lettering among some small shapes."""
    low, high = boxes[:, None, :2], boxes[None, :, 2:]
    gaps = np.maximum(low - high, np.swapaxes(low - high, 0, 1))
    tall = boxes[:, 3] - boxes[:, 1]
    beside = (gaps[..., 0] < APART) & (np.minimum.outer(tall, tall) / 2 + gaps[..., 1] < 0)
    count, whose = connected_components(beside)
    out: list[Floats] = []
    for i in range(count):
        line = boxes[whose == i]
        x, bottom = (line[:, 0] + line[:, 2]) / 2, line[:, 3]
        if len(line) < FEWEST or np.ptp(x) < SHORTEST:
            continue
        if abs(theilslopes(bottom, x).slope) < LEVEL:
            out.append(np.concatenate((line[:, :2].min(axis=0), line[:, 2:].max(axis=0))))
    return out


def in_names(boxes: Floats, stations: Sequence[Station], labels: Sequence[Label]) -> Bools:
    """Which of some shapes are letters of a station's name."""
    out = np.zeros(len(boxes), np.bool_)
    middles = (boxes[:, :2] + boxes[:, 2:]) / 2
    small = (boxes[:, 2:] - boxes[:, :2]).max(axis=1) < LETTERS
    for station in stations:
        at = np.array(station["at"])
        near = np.flatnonzero(small & (np.abs(middles - at).max(axis=1) < REACH))
        if not len(near):
            continue
        lines = level_lines(boxes[near])
        for label in labels:
            x, y = label["at"]
            if label["bold"] and abs(label["angle"]) < 1 and max(abs(at - (x, y))) < REACH:
                lines.append(np.array([x, y - label["size"], x + label["length"], y]))
        for line in lines:
            low, high = boxes[near, :2], boxes[near, 2:]
            apart = np.maximum(line[:2] - high, low - line[2:]).max(axis=1)
            out[near[apart < AROUND]] = True
    return out


def without_station_names(
    shapes: Sequence[Shape], stations: Sequence[Station], labels: Sequence[Label]
) -> list[Shape]:
    if not shapes:
        return []
    named: list[bool] = in_names(boxes_of(shapes), stations, labels).tolist()
    return [shape for shape, is_name in zip(shapes, named, strict=True) if not is_name]

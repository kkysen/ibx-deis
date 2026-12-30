"""Join the rows of readings, without the repeats from where tiles overlap."""

import json
import math
from collections.abc import Iterable
from pathlib import Path

from ibx_deis.cache import Inputs
from ibx_deis.labels.readings import READINGS, Reading, load_readings


def same(one: Reading, other: Reading) -> bool:
    """Whether two readings are of the same lettering, or of parts of it."""
    dx, dy = one["x"] - other["x"], one["y"] - other["y"]
    if math.hypot(dx, dy) >= max(12, other["width"] / 2):
        return False
    along = math.radians(other["angle"])
    turned = abs(math.sin(math.radians(one["angle"] - other["angle"])))
    beside = abs(dy * math.cos(along) - dx * math.sin(along))
    return turned < 0.2 and beside < other["height"] * 0.6


def merge(readings: Iterable[Reading]) -> list[Reading]:
    """One reading of each piece of lettering: the longest that is sure of itself."""
    kept: list[Reading] = []
    for reading in sorted(readings, key=lambda r: -r["width"] * r["score"]):
        if not any(same(reading, other) for other in kept):
            kept.append(reading)
    return kept


def run(inputs: Inputs, out: Path) -> None:
    rows = sorted(name for name in inputs if name != "settings")
    found = [reading for name in rows for reading in load_readings(inputs[name])]
    (out / READINGS).write_text(json.dumps(merge(found), indent=0))

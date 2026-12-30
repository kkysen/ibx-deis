"""Join the traced rows of windows, from top to bottom."""

import json
from pathlib import Path

from ibx_deis.cache import Inputs
from ibx_deis.trace.traced import TRACED, load_traced, nothing


def run(inputs: Inputs, out: Path) -> None:
    found = nothing()
    for name in sorted(name for name in inputs if name != "settings"):
        row = load_traced(inputs[name])
        for group, paths in row["shapes"].items():
            found["shapes"].setdefault(group, []).extend(paths)
        found["dots"].extend(row["dots"])
    (out / TRACED).write_text(json.dumps(found))

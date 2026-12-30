"""The map as an SVG, drawn from its data by the TypeScript in `map/`."""

import subprocess
from pathlib import Path

from ibx_deis.cache import Inputs


def run(inputs: Inputs, out: Path) -> None:
    script = inputs["drawer"] / "cli.ts"
    data = inputs["map"] / "map.json"
    command = ["bun", str(script), str(data.resolve()), str((out / "ibx-map.svg").resolve())]
    subprocess.run(command, check=True)

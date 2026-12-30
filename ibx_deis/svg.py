"""The map as drawings, made from its data by the TypeScript in `map/`: see `map/cli.ts`."""

import subprocess
from pathlib import Path

from ibx_deis.step import Inputs


def run(inputs: Inputs, out: Path) -> None:
    data = inputs["map"] / "map.json"
    command = ["bun", str(inputs["drawer"] / "cli.ts"), str(data.resolve()), str(out.resolve())]
    subprocess.run(command, check=True)

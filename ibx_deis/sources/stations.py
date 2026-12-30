"""The MTA's stations and entrances, side by side."""

import shutil
from pathlib import Path

from ibx_deis.cache import Inputs


def run(inputs: Inputs, out: Path) -> None:
    for name in ("stations", "entrances"):
        shutil.copy(inputs[name] / f"{name}.csv", out)

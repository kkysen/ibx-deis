"""What a step of the build is. How steps are run and cached is in `cache.py`."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

type Setting = str | int | float | bool | None | Sequence[Setting] | Mapping[str, Setting]
type Inputs = Mapping[str, Path]
type Run = Callable[[Inputs, Path], None]


@dataclass(frozen=True, eq=False)
class Step:
    """One cached piece of the build.

    `run` gets the path of each input by name, and an empty folder to write its files to.
    A path input is a file or folder in the repo; a step input is that step's output folder.
    `run` must be a function in a module, and must read nothing it isn't given,
    since the cache can't see anything else. Its settings are passed as `settings.json`.
    `memory` only decides what can run at the same time, so it's no part of the cache's key.
    """

    name: str
    run: Run
    inputs: Mapping[str, "Step | Path"] = field(default_factory=dict)
    settings: Mapping[str, Setting] = field(default_factory=dict)
    memory: int = 350  # MB: the most that it takes

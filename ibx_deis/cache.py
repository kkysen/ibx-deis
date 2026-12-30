"""A build made of cached steps.

A step's key is a hash of everything that can change its result:
its settings, the code it uses (see `code.py`), the versions of the packages that code uses,
and the contents of its inputs.
Since inputs count by content, a step that reruns but makes the same files
doesn't cause the steps after it to rerun.

Steps that don't need each other run at once, as many as fit in memory: see `apart.py`.
"""

import hashlib
import json
import os
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock
from types import FunctionType, TracebackType
from typing import Self

from ibx_deis.apart import OURS, Room, run_apart
from ibx_deis.code import code_of
from ibx_deis.step import Step

KEY_LENGTH = 24
MEMORY = 1000  # MB: what a whole build may take, unless it's told otherwise


def function_of(step: Step) -> FunctionType:
    """A step's function, refusing any whose code the cache couldn't follow."""
    if not isinstance(step.run, FunctionType) or "<" in step.run.__qualname__:
        raise TypeError(f"{step.name}: a step has to run a function at the top of a module")
    return step.run


def digest(path: Path) -> str:
    """A hash of a file, or of the names and contents of everything in a folder."""
    if path.is_file():
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()
    if not path.is_dir():
        raise FileNotFoundError(path)
    files = sorted(p for p in path.rglob("*") if p.is_file())
    listing = [(p.relative_to(path).as_posix(), digest(p)) for p in files]
    return hashlib.sha256(json.dumps(listing).encode()).hexdigest()


@dataclass
class Build:
    """Runs steps, each at most once, keeping their outputs in `root`: `with Build(root) as run`.

    A thread waits on each step, which holds the step's lock, and the step itself runs in a process.
    A thread only takes the locks of its step's inputs, so threads can't wait in a circle.

    An output's hash is kept beside it as `<key>.sha256`, and that's all the steps after it need
    to know whether they're up to date. So a big output can be deleted while its hash stays,
    and it's only made again if a step that reads it has to run.
    """

    root: Path
    log: Callable[[str], None] = print
    outs: dict[Step, Path] = field(default_factory=dict)
    ran: list[str] = field(default_factory=list)
    locks: dict[Step, RLock] = field(default_factory=dict)
    memory: int = MEMORY
    room: Room = field(init=False)

    def __post_init__(self) -> None:
        self.room = Room(self.memory - OURS)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.room.close()

    def lock(self, step: Step) -> RLock:
        return self.locks.setdefault(step, RLock())

    def __call__(self, step: Step) -> Path:
        """The folder of a step's output, made now if it isn't in the cache."""
        with self.lock(step):
            out = self.out(step)
            if not (out.exists() and hash_file(out).exists()):
                self.make(step, out)
            return out

    def out(self, step: Step) -> Path:
        """Where a step's output is, or would be."""
        with self.lock(step):
            if step not in self.outs:
                self.outs[step] = self.root / step.name / self.key(step)
            return self.outs[step]

    def key(self, step: Step) -> str:
        run = function_of(step)
        parts = {
            "name": step.name,
            "code": code_of(run.__module__, run.__qualname__),
            "python": sys.version_info[:2],
            "settings": step.settings,
            "inputs": at_once(self.digest_of, step.inputs),
        }
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:KEY_LENGTH]

    def digest_of(self, source: Step | Path) -> str:
        """The hash of an input. A step's output is made only if it never has been."""
        if not isinstance(source, Step):
            return digest(source)
        with self.lock(source):
            kept = hash_file(self.out(source))
            if not kept.exists():
                self(source)
            return kept.read_text()

    def path_of(self, source: Step | Path) -> Path:
        return self(source) if isinstance(source, Step) else source.resolve()

    def make(self, step: Step, out: Path) -> None:
        paths = at_once(self.path_of, step.inputs)
        home = out.parent
        home.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(out, ignore_errors=True)
        # Made elsewhere and then renamed, so that a failed step leaves nothing behind.
        with tempfile.TemporaryDirectory(dir=home, prefix=".making-") as scratch:
            made = Path(scratch) / "out"
            made.mkdir()
            settings = Path(scratch) / "settings.json"
            settings.write_text(json.dumps(step.settings))
            with self.room.take(step.memory):
                try:
                    used = run_apart(step.run, {**paths, "settings": settings}, made)
                except BaseException:
                    self.room.close()
                    raise
            made.rename(out)
        # Written last, so an output without a hash is left over from a stopped build.
        partial = out.with_name(f"{out.name}.{os.getpid()}.partial")
        partial.write_text(digest(out))
        partial.rename(hash_file(out))
        self.ran.append(step.name)
        self.log(f"{step.name}: {used.seconds:.1f} s, {used.megabytes} MB")

    def prune(self, biggest: int | None = None) -> None:
        """Delete every output this build didn't use, and those of more than `biggest` bytes.

        The hashes of the big ones stay, so the steps after them are still up to date.
        """
        used = set(self.outs.values())
        for kept in self.root.rglob("*.sha256"):
            out = kept.with_suffix("")
            if len(out.name) != KEY_LENGTH:
                continue
            if out not in used:
                kept.unlink()
                shutil.rmtree(out, ignore_errors=True)
            elif biggest is not None and size_of(out) > biggest:
                shutil.rmtree(out)


def at_once[T](
    find: Callable[["Step | Path"], T], inputs: Mapping[str, "Step | Path"]
) -> dict[str, T]:
    """Something about each input, found at the same time."""
    if not inputs:
        return {}
    with ThreadPoolExecutor(len(inputs)) as threads:
        found: Iterable[T] = threads.map(find, inputs.values())
        return dict(zip(inputs, found, strict=True))


def hash_file(out: Path) -> Path:
    return out.with_name(out.name + ".sha256")


def size_of(folder: Path) -> int:
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())

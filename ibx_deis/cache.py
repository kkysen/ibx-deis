"""A build made of cached steps.

A step's key is a hash of everything that can change its result:
its settings, its code and the code in this package it imports,
the versions of the packages that code uses, and the contents of its inputs.
Since inputs count by content, a step that reruns but makes the same files
doesn't cause the steps after it to rerun.
"""

import ast
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from importlib.metadata import packages_distributions, version
from importlib.util import find_spec
from pathlib import Path
from types import FunctionType

KEY_LENGTH = 24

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
    """

    name: str
    run: Run
    inputs: Mapping[str, "Step | Path"] = field(default_factory=dict)
    settings: Mapping[str, Setting] = field(default_factory=dict)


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


def imported(source: str, module: str, is_package: bool) -> set[str]:
    """Every module a module's source imports, wherever in the file the import is."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                keep = module.split(".")[: len(module.split(".")) - node.level + is_package]
                base = ".".join([*keep, base] if base else keep)
            # The second kind may name a module or a value; `source_of` tells them apart.
            names |= {base, *(f"{base}.{alias.name}" for alias in node.names)}
    return names


@cache
def source_of(module: str) -> Path | None:
    """The file of a module in this package, or none if it isn't one."""
    try:
        spec = find_spec(module)
    except ModuleNotFoundError:
        return None
    return Path(spec.origin) if spec and spec.origin and spec.has_location else None


@cache
def code_of(module: str) -> dict[str, str]:
    """What a module's behavior depends on: hashes of our own source, and versions of packages."""
    package = module.partition(".")[0]
    own: dict[str, str] = {}
    others: set[str] = set()
    todo = [module]
    while todo:
        name = todo.pop()
        if name in own:
            continue
        path = source_of(name)
        if path is None:
            continue
        text = path.read_text()
        own[name] = hashlib.sha256(text.encode()).hexdigest()
        for used in imported(text, name, path.name == "__init__.py"):
            if used.partition(".")[0] == package:
                todo.append(used)
            else:
                others.add(used.partition(".")[0])
    installed = packages_distributions()
    versions = {
        dist: version(dist)
        for name in others - sys.stdlib_module_names
        for dist in installed.get(name, [])
    }
    return own | versions


@dataclass
class Build:
    """Runs steps, each at most once, keeping their outputs in `root`.

    An output's hash is kept beside it as `<key>.sha256`, and that's all the steps after it need
    to know whether they're up to date. So a big output can be deleted while its hash stays,
    and it's only made again if a step that reads it has to run.
    """

    root: Path
    log: Callable[[str], None] = print
    outs: dict[Step, Path] = field(default_factory=dict)
    ran: list[str] = field(default_factory=list)

    def __call__(self, step: Step) -> Path:
        """The folder of a step's output, made now if it isn't in the cache."""
        out = self.out(step)
        if not (out.exists() and hash_file(out).exists()):
            self.make(step, out)
        return out

    def out(self, step: Step) -> Path:
        """Where a step's output is, or would be."""
        if step not in self.outs:
            self.outs[step] = self.root / step.name / self.key(step)
        return self.outs[step]

    def key(self, step: Step) -> str:
        run = function_of(step)
        parts = {
            "name": step.name,
            "function": run.__qualname__,
            "code": code_of(run.__module__),
            "python": sys.version_info[:2],
            "settings": step.settings,
            "inputs": {
                name: self.digest(source) if isinstance(source, Step) else digest(source)
                for name, source in step.inputs.items()
            },
        }
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:KEY_LENGTH]

    def digest(self, step: Step) -> str:
        """The hash of a step's output, which is made only if it never has been."""
        kept = hash_file(self.out(step))
        if not kept.exists():
            self(step)
        return kept.read_text()

    def make(self, step: Step, out: Path) -> None:
        paths = {
            name: self(source) if isinstance(source, Step) else source.resolve()
            for name, source in step.inputs.items()
        }
        home = out.parent
        home.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(out, ignore_errors=True)
        started = time.perf_counter()
        # Made elsewhere and then renamed, so that a failed step leaves nothing behind.
        with tempfile.TemporaryDirectory(dir=home, prefix=".making-") as scratch:
            made = Path(scratch) / "out"
            made.mkdir()
            settings = Path(scratch) / "settings.json"
            settings.write_text(json.dumps(step.settings))
            step.run({**paths, "settings": settings}, made)
            made.rename(out)
        # Written last, so an output without a hash is left over from a stopped build.
        partial = out.with_name(f"{out.name}.{os.getpid()}.partial")
        partial.write_text(digest(out))
        partial.rename(hash_file(out))
        self.ran.append(step.name)
        self.log(f"{step.name}: {time.perf_counter() - started:.1f} s")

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


def hash_file(out: Path) -> Path:
    return out.with_name(out.name + ".sha256")


def size_of(folder: Path) -> int:
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
